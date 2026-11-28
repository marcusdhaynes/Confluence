//! iOS C ABI. Call synchronously on a worker queue; callback slices live only during calls.
use anyhow::{ensure,Context,Result};
use confluence_engine::packet::{Assembler,Packet};
use quinn::{ClientConfig,Connection,ConnectionError,Endpoint,TransportConfig,crypto::rustls::QuicClientConfig};
use rustls::{RootCertStore,pki_types::{CertificateDer,PrivateKeyDer,PrivatePkcs8KeyDer}};
use std::{ffi::{c_void,CStr,c_char},net::SocketAddr,sync::Arc,time::{Duration,Instant}};
use tokio::time::timeout;
fn config(host:&CertificateDer<'static>,cert:Vec<u8>,key:Vec<u8>,relay_safe:bool)->Result<ClientConfig>{
    ensure!(!host.is_empty()&&host.len()<=65536,"Invalid host certificate");
    let mut roots=RootCertStore::empty();roots.add(host.clone())?;
    ensure!(cert.is_empty()==key.is_empty(),"Viewer identity incomplete");
    let mut cfg=if cert.is_empty(){ClientConfig::with_root_certificates(Arc::new(roots))?}else{
        ensure!(cert.len()<=65536&&key.len()<=65536,"Invalid viewer identity");
        let mut tls=rustls::ClientConfig::builder().with_root_certificates(roots)
            .with_client_auth_cert(vec![CertificateDer::from(cert)],PrivateKeyDer::Pkcs8(PrivatePkcs8KeyDer::from(key)))?;
        tls.resumption=rustls::client::Resumption::disabled();
        ClientConfig::new(Arc::new(QuicClientConfig::try_from(tls)?))
    };
    let mut transport=TransportConfig::default();
    transport.max_idle_timeout(Some(Duration::from_secs(5).try_into()?));
    transport.keep_alive_interval(Some(Duration::from_secs(1)));
    if relay_safe{transport.initial_mtu(1200);transport.mtu_discovery_config(None);}
    cfg.transport_config(Arc::new(transport));Ok(cfg)
}
async fn connect(ep:&Endpoint,addr:SocketAddr,pin:&CertificateDer<'static>,token:&str)->Result<Connection>{
    timeout(Duration::from_secs(5),async{
        let c=ep.connect(addr,"confluence-host")?.await?;
        let identity=c.peer_identity().context("Missing host identity")?;
        let chain=identity.downcast::<Vec<CertificateDer<'static>>>().map_err(|_|anyhow::anyhow!("Invalid host identity"))?;
        ensure!(chain.len()==1&&chain[0].as_ref()==pin.as_ref(),"Host certificate mismatch");
        let (mut tx,mut rx)=c.open_bi().await?;
        let mut request=b"CONFLUENCE/1:".to_vec();request.extend_from_slice(token.as_bytes());
        tx.write_all(&request).await?;tx.finish()?;
        ensure!(rx.read_to_end(32).await?==b"OK/1","Pairing rejected");
        Ok(c)
    }).await.context("Connection timed out")?
}

#[repr(C)]
pub struct Callbacks{
    pub context:*mut c_void,
    pub status:extern "C" fn(*mut c_void,*const u8,usize),
    pub frame:extern "C" fn(*mut c_void,*const u8,usize),
    pub stopped:extern "C" fn(*mut c_void)->i32,
}
impl Callbacks{
    fn status(&self,s:&str){(self.status)(self.context,s.as_ptr(),s.len());}
    fn frame(&self,s:&[u8]){(self.frame)(self.context,s.as_ptr(),s.len());}
    fn stop(&self)->bool{(self.stopped)(self.context)!=0}
}
async fn receive(cb:&Callbacks,address:String,token:String,host:Vec<u8>,cert:Vec<u8>,key:Vec<u8>)->Result<()>{
    let addr:SocketAddr=address.parse().context("Expected numeric IPv4:port")?;
    ensure!(addr.is_ipv4()&&addr.port()!=0&&!addr.ip().is_unspecified()&&!addr.ip().is_multicast(),"Invalid endpoint");
    ensure!(token.len()==64&&token.bytes().all(|b|b.is_ascii_hexdigit()),"Invalid pairing token");
    let pin=CertificateDer::from(host);
    let mut endpoint=Endpoint::client("0.0.0.0:0".parse()?)?;
    endpoint.set_default_client_config(config(&pin,cert,key,false)?);
    cb.status("Connecting securely");
    let mut c=connect(&endpoint,addr,&pin,&token).await?;
    let mut recovery:Option<Instant>=None;
    loop{
        if cb.stop(){break;}
        cb.status("Connected — waiting for MJPEG");
        let mut assembler=Assembler::new(250);
        let started=Instant::now();let mut last=started;let mut feedback=started;let mut highest=0u64;let mut delivered=0u64;
        loop{
            if cb.stop(){c.close(0u32.into(),b"viewer stopped");return Ok(());}
            match timeout(Duration::from_millis(100),c.read_datagram()).await{
                Ok(Ok(d))=>if let Ok(p)=Packet::decode(&d){
                    let id=p.frame;
                    if let Ok(Some(body))=assembler.push(p,started.elapsed().as_millis() as u64){
                        ensure!(body.starts_with(&[255,216])&&body.ends_with(&[255,217]),"Select MJPEG and disable timestamped A/V on host");
                        cb.frame(&body);last=Instant::now();recovery=None;
                        if id>highest{highest=id;delivered=delivered.saturating_add(1);}
                        if feedback.elapsed()>=Duration::from_secs(2){
                            let mut report=b"CFR1".to_vec();report.extend_from_slice(&highest.to_be_bytes());report.extend_from_slice(&delivered.to_be_bytes());
                            let _=c.send_datagram(report.into());feedback=Instant::now();
                        }
                    }
                },
                Ok(Err(ConnectionError::ApplicationClosed(close))) if close.reason.as_ref()==b"host stopped"=>return Ok(()),
                Ok(Err(_))=>break,Err(_)=>{}
            }
            if last.elapsed()>=Duration::from_secs(4)||recovery.is_some_and(|d|Instant::now()>=d){break;}
        }
        c.close(0u32.into(),b"viewer stalled");cb.status("Reconnecting");
        let deadline=*recovery.get_or_insert_with(||Instant::now()+Duration::from_secs(30));
        let mut delay=250u64;
        loop{
            if cb.stop(){return Ok(());}
            ensure!(Instant::now()<deadline,"Recovery expired");
            tokio::time::sleep(Duration::from_millis(delay).min(deadline.saturating_duration_since(Instant::now()))).await;
            if cb.stop(){return Ok(());}
            let remaining=deadline.saturating_duration_since(Instant::now());
            if let Ok(Ok(next))=timeout(remaining,connect(&endpoint,addr,&pin,&token)).await{c=next;break;}
            delay=(delay*2).min(2000);
        }
    }
    c.close(0u32.into(),b"viewer stopped");Ok(())
}
unsafe fn string(p:*const c_char)->Result<String>{
    ensure!(!p.is_null(),"Missing string");Ok(CStr::from_ptr(p).to_str()?.to_owned())
}
unsafe fn bytes(p:*const u8,n:usize)->Result<Vec<u8>>{
    ensure!(n<=65536,"Identity too large");if n==0{return Ok(Vec::new());}
    ensure!(!p.is_null(),"Missing bytes");Ok(std::slice::from_raw_parts(p,n).to_vec())
}
#[no_mangle]
pub unsafe extern "C" fn cf_ios_view(address:*const c_char,token:*const c_char,host:*const u8,hn:usize,cert:*const u8,cn:usize,key:*const u8,kn:usize,callbacks:*const Callbacks)->i32{
    if callbacks.is_null(){return 1;}
    let cb=&*callbacks;
    let result=std::panic::catch_unwind(std::panic::AssertUnwindSafe(||->Result<()>{
        let address=string(address)?;let token=string(token)?;
        let host=bytes(host,hn)?;let cert=bytes(cert,cn)?;let key=bytes(key,kn)?;
        let rt=tokio::runtime::Builder::new_current_thread().enable_all().build()?;
        rt.block_on(receive(cb,address,token,host,cert,key))
    }));
    match result{Ok(Ok(()))=>{cb.status("Disconnected");0},Ok(Err(_))=>{cb.status("Connection ended. Check host identity, token, MJPEG and network.");1},Err(_)=>{cb.status("Native session failed");1}}
}
#[no_mangle]
pub unsafe extern "C" fn cf_ios_generate(cert:*const c_char,key:*const c_char)->i32{
    let result=std::panic::catch_unwind(||->Result<()>{
        use std::{fs::OpenOptions,io::Write,os::unix::fs::OpenOptionsExt};
        let cert=string(cert)?;let key=string(key)?;
        let identity=rcgen::generate_simple_self_signed(vec!["confluence-host".into()])?;
        OpenOptions::new().write(true).create_new(true).mode(0o600).open(&key)?.write_all(&identity.key_pair.serialize_der())?;
        if let Err(e)=OpenOptions::new().write(true).create_new(true).mode(0o600).open(&cert).and_then(|mut f|f.write_all(identity.cert.der().as_ref())){
            let _=std::fs::remove_file(&key);return Err(e.into());
        }Ok(())
    });if matches!(result,Ok(Ok(()))){0}else{1}
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]fn pinned_mutual_tls_and_token(){
        let rt=tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        rt.block_on(async{
            let h=rcgen::generate_simple_self_signed(vec!["confluence-host".into()]).unwrap();
            let v=rcgen::generate_simple_self_signed(vec!["confluence-host".into()]).unwrap();
            let pin=h.cert.der().clone();let vc=v.cert.der().to_vec();let vk=v.key_pair.serialize_der();
            let mut roots=RootCertStore::empty();roots.add(v.cert.der().clone()).unwrap();
            let verifier=rustls::server::WebPkiClientVerifier::builder(Arc::new(roots)).build().unwrap();
            let tls=rustls::ServerConfig::builder().with_client_cert_verifier(verifier)
                .with_single_cert(vec![pin.clone()],PrivateKeyDer::Pkcs8(PrivatePkcs8KeyDer::from(h.key_pair.serialize_der()))).unwrap();
            let host=Endpoint::server(quinn::ServerConfig::with_crypto(Arc::new(quinn::crypto::rustls::QuicServerConfig::try_from(tls).unwrap())),"127.0.0.1:0".parse().unwrap()).unwrap();
            let addr=host.local_addr().unwrap();let token="ab".repeat(32);let expected=token.clone();
            let worker=tokio::spawn(async move{
                for i in 0..2{
                    let c=host.accept().await.unwrap().await.unwrap();
                    let (mut tx,mut rx)=c.accept_bi().await.unwrap();let request=rx.read_to_end(128).await.unwrap();
                    if i==0{assert_ne!(request,format!("CONFLUENCE/1:{expected}").as_bytes());tx.write_all(b"NO!").await.unwrap();}
                    else{assert_eq!(request,format!("CONFLUENCE/1:{expected}").as_bytes());tx.write_all(b"OK/1").await.unwrap();}
                    tx.finish().unwrap();let _=tx.stopped().await;
                }
            });
            let mut ep=Endpoint::client("127.0.0.1:0".parse().unwrap()).unwrap();
            ep.set_default_client_config(config(&pin,vc,vk,false).unwrap());
            assert!(connect(&ep,addr,&pin,&"cd".repeat(32)).await.is_err());
            assert!(connect(&ep,addr,&pin,&token).await.is_ok());worker.await.unwrap();
        });
    }
}

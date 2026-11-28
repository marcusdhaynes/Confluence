//! Single-viewer ReplayKit host C ABI. No input or audio capture.
use anyhow::{ensure,Context,Result};
use std::ffi::{c_void,c_char};
use quinn::{Endpoint,ServerConfig,TransportConfig,Connection,crypto::rustls::QuicServerConfig};
use rustls::{RootCertStore,pki_types::{CertificateDer,PrivateKeyDer,PrivatePkcs8KeyDer}};
use ring::{rand::{SystemRandom,SecureRandom},constant_time};
use std::{net::SocketAddr,sync::Arc,time::{Duration,Instant}};
use tokio::time::{timeout,timeout_at,Instant as Clock};
use confluence_engine::packet::{fragment_resilient,MAX_FRAME};

fn server(cert:Vec<u8>,key:Vec<u8>,viewer:&CertificateDer<'static>)->Result<ServerConfig>{
    ensure!(!cert.is_empty()&&cert.len()<=65536&&!key.is_empty()&&key.len()<=65536&&!viewer.is_empty()&&viewer.len()<=65536,"Invalid identity");
    let mut roots=RootCertStore::empty();roots.add(viewer.clone())?;
    let verifier=rustls::server::WebPkiClientVerifier::builder(Arc::new(roots)).build()?;
    let mut tls=rustls::ServerConfig::builder().with_client_cert_verifier(verifier)
        .with_single_cert(vec![CertificateDer::from(cert)],PrivateKeyDer::Pkcs8(PrivatePkcs8KeyDer::from(key)))?;
    tls.send_tls13_tickets=0;tls.session_storage=Arc::new(rustls::server::NoServerSessionStorage{});
    let mut cfg=ServerConfig::with_crypto(Arc::new(QuicServerConfig::try_from(tls)?));
    let mut transport=TransportConfig::default();
    transport.datagram_send_buffer_size(128*1024);transport.max_idle_timeout(Some(Duration::from_secs(5).try_into()?));
    transport.keep_alive_interval(Some(Duration::from_secs(1)));
    cfg.transport_config(Arc::new(transport));Ok(cfg)
}
#[repr(C)]
pub struct HostCallbacks{
    pub context:*mut c_void,
    pub stopped:extern "C" fn(*mut c_void)->i32,
    pub poll_frame:extern "C" fn(*mut c_void,*mut u8,usize)->usize,
    pub ready:extern "C" fn(*mut c_void,*const u8,usize,*const u8,usize),
    pub status:extern "C" fn(*mut c_void,*const u8,usize),
}
impl HostCallbacks{
    fn stopped(&self)->bool{(self.stopped)(self.context)!=0}
    fn status(&self,s:&str){(self.status)(self.context,s.as_ptr(),s.len());}
    fn ready(&self,address:&str,token:&str){(self.ready)(self.context,address.as_ptr(),address.len(),token.as_ptr(),token.len());}
    fn poll(&self,buffer:&mut [u8])->Result<usize>{
        let n=(self.poll_frame)(self.context,buffer.as_mut_ptr(),buffer.len());
        if n==0{return Ok(0);}
        ensure!(n>4&&n<=buffer.len(),"Invalid captured frame size");
        let frame=&buffer[..n];
        ensure!(frame.starts_with(&[255,216])&&frame.ends_with(&[255,217]),"Invalid JPEG capture");
        Ok(n)
    }
}
async fn authenticate(c:&Connection,pin:&CertificateDer<'static>,token:&str)->Result<()>{
    let identity=c.peer_identity().context("Viewer identity missing")?;
    let chain=identity.downcast::<Vec<CertificateDer<'static>>>().map_err(|_|anyhow::anyhow!("Invalid viewer identity"))?;
    ensure!(chain.len()==1&&chain[0].as_ref()==pin.as_ref(),"Viewer identity mismatch");
    let (mut tx,mut rx)=c.accept_bi().await?;
    let request=rx.read_to_end(128).await?;
    let prefix=b"CONFLUENCE/1:";
    ensure!(request.starts_with(prefix)&&constant_time::verify_slices_are_equal(&request[prefix.len()..],token.as_bytes()).is_ok(),"Pairing rejected");
    tx.write_all(b"OK/1").await?;tx.finish()?;Ok(())
}
async fn deny_input(c:Connection){
    if let Ok(Ok((mut tx,mut rx)))=timeout(Duration::from_secs(10),c.accept_bi()).await{
        let mut hello=[0;4];
        if let Ok(Ok(()))=timeout(Duration::from_secs(2),rx.read_exact(&mut hello)).await{
            let _=tx.write_all(b"NO!").await;let _=tx.finish();
        }
    }
}
async fn serve(cb:&HostCallbacks,bind:String,cert:Vec<u8>,key:Vec<u8>,viewer:Vec<u8>,prepared:Option<String>)->Result<()>{
    let addr:SocketAddr=bind.parse()?;ensure!(addr.is_ipv4()&&!addr.ip().is_unspecified()&&!addr.ip().is_multicast(),"Explicit IPv4 required");
    let pin=CertificateDer::from(viewer);
    let endpoint=Endpoint::server(server(cert,key,&pin)?,addr)?;
    let token=if let Some(token)=prepared{
        ensure!(token.len()==64&&token.bytes().all(|b|b.is_ascii_digit()||(b'a'..=b'f').contains(&b)),"Invalid prepared token");token
    }else{
        let mut random=[0u8;32];SystemRandom::new().fill(&mut random).map_err(|_|anyhow::anyhow!("Random generation failed"))?;
        random.iter().map(|b|format!("{b:02x}")).collect::<String>()
    };
    cb.ready(&endpoint.local_addr()?.to_string(),&token);
    let mut frame=vec![0u8;MAX_FRAME];
    let started=Instant::now();let mut deadline=Instant::now()+Duration::from_secs(60);
    loop{
        if cb.stopped()||started.elapsed()>=Duration::from_secs(7200){break;}
        ensure!(Instant::now()<deadline,"Viewer connection window expired");
        let incoming=match timeout(Duration::from_millis(100),endpoint.accept()).await{Ok(Some(i))=>i,Ok(None)=>break,Err(_)=>continue};
        let c=match timeout(Duration::from_secs(4).min(deadline.saturating_duration_since(Instant::now())),incoming).await{Ok(Ok(c))=>c,_=>continue};
        if cb.stopped(){c.close(0u32.into(),b"host stopped");break;}
        if !matches!(timeout(Duration::from_secs(4).min(deadline.saturating_duration_since(Instant::now())),authenticate(&c,&pin,&token)).await,Ok(Ok(()))){
            c.close(1u32.into(),b"pairing rejected");continue;
        }
        if cb.stopped(){c.close(0u32.into(),b"host stopped");break;}
        cb.status("Approved viewer connected");
        // Discard any image captured before authentication.
        let _=cb.poll(&mut frame)?;
        let deny=tokio::spawn(deny_input(c.clone()));
        let mut id=1u64;
        let mut last_frame=Instant::now();
        loop{
            if cb.stopped()||started.elapsed()>=Duration::from_secs(7200){
                deny.abort();c.close(0u32.into(),b"host stopped");endpoint.close(0u32.into(),b"host stopped");
                let _=timeout(Duration::from_secs(1),endpoint.wait_idle()).await;return Ok(());
            }
            if c.close_reason().is_some(){break;}
            let size=cb.poll(&mut frame)?;
            if size>0{
                last_frame=Instant::now();
                let end=Clock::now()+Duration::from_millis(35);
                for p in fragment_resilient(id,&frame[..size]).map_err(|e|anyhow::anyhow!("Frame fragmentation: {e:?}"))?{
                    let bytes=p.encode().map_err(|e|anyhow::anyhow!("Frame packet: {e:?}"))?;
                    if !matches!(timeout_at(end,c.send_datagram_wait(bytes.into())).await,Ok(Ok(()))){break;}
                }
                id=id.checked_add(1).context("Frame counter exhausted")?;
                tokio::task::yield_now().await;
            }else{tokio::time::sleep(Duration::from_millis(8)).await;}
            if last_frame.elapsed()>Duration::from_secs(15){deny.abort();anyhow::bail!("Capture stopped producing frames");}
        }
        deny.abort();c.close(0u32.into(),b"session ended");deadline=Instant::now()+Duration::from_secs(30);
        cb.status("Waiting for approved viewer to reconnect");
    }
    endpoint.close(0u32.into(),b"host stopped");Ok(())
}

#[no_mangle]
pub unsafe extern "C" fn cf_ios_host(bind:*const c_char,cert:*const u8,cn:usize,key:*const u8,kn:usize,viewer:*const u8,vn:usize,prepared:*const c_char,callbacks:*const HostCallbacks)->i32{
    if callbacks.is_null(){return 1;}
    let cb=&*callbacks;
    let result=std::panic::catch_unwind(std::panic::AssertUnwindSafe(||->Result<()>{
        let bind=super::string(bind)?;
        let cert=super::bytes(cert,cn)?;let key=super::bytes(key,kn)?;let viewer=super::bytes(viewer,vn)?;
        let rt=tokio::runtime::Builder::new_current_thread().enable_all().build()?;
        let token=if prepared.is_null(){None}else{Some(super::string(prepared)?)};
        rt.block_on(serve(cb,bind,cert,key,viewer,token))
    }));
    match result{Ok(Ok(()))=>{cb.status("Hosting stopped");0},_=>{cb.status("Hosting ended; check network and approved identity");1}}
}
#[cfg(test)]
mod tests{
    use super::*;
    use std::sync::{atomic::{AtomicBool,Ordering},mpsc};
    struct Fixture{stop:AtomicBool,ready:mpsc::Sender<(String,String)>}
    extern "C" fn stopped(p:*mut c_void)->i32{unsafe{(*(p as *const Fixture)).stop.load(Ordering::Acquire) as i32}}
    extern "C" fn ready(p:*mut c_void,a:*const u8,an:usize,t:*const u8,tn:usize){
        unsafe{let fixture=&*(p as *const Fixture);
        let _=fixture.ready.send((String::from_utf8_lossy(std::slice::from_raw_parts(a,an)).into_owned(),String::from_utf8_lossy(std::slice::from_raw_parts(t,tn)).into_owned()));}
    }
    extern "C" fn status(_: *mut c_void,_:*const u8,_:usize){}
    extern "C" fn poll(_: *mut c_void,b:*mut u8,n:usize)->usize{
        let jpeg=[255,216,1,2,3,255,217];if n<jpeg.len(){return 0;}
        unsafe{std::ptr::copy_nonoverlapping(jpeg.as_ptr(),b,jpeg.len())};jpeg.len()
    }
    #[test]
    fn host_mutual_tls_wrong_token_and_frames(){
        let h=rcgen::generate_simple_self_signed(vec!["confluence-host".into()]).unwrap();
        let v=rcgen::generate_simple_self_signed(vec!["confluence-host".into()]).unwrap();
        let pin=h.cert.der().clone();let hc=pin.to_vec();let hk=h.key_pair.serialize_der();
        let vc=v.cert.der().to_vec();let vk=v.key_pair.serialize_der();let approved=vc.clone();
        let (tx,rx)=mpsc::channel();let fixture=Arc::new(Fixture{stop:AtomicBool::new(false),ready:tx});let worker=fixture.clone();
        let thread=std::thread::spawn(move||{
            let cb=HostCallbacks{context:Arc::as_ptr(&worker) as *mut c_void,stopped,poll_frame:poll,ready,status};
            tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap().block_on(serve(&cb,"127.0.0.1:0".into(),hc,hk,approved,Some("ab".repeat(32))))
        });
        let result=std::panic::catch_unwind(std::panic::AssertUnwindSafe(||{
            let (addr,token)=rx.recv_timeout(Duration::from_secs(10)).unwrap();assert_eq!(token,"ab".repeat(32));
            let rt=tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
            rt.block_on(async{
                let mut ep=Endpoint::client("127.0.0.1:0".parse().unwrap()).unwrap();
                ep.set_default_client_config(super::super::config(&pin,vc,vk,false).unwrap());
                let addr=addr.parse().unwrap();
                let wrong=if token.starts_with('a'){format!("b{}",&token[1..])}else{format!("a{}",&token[1..])};
                assert!(super::super::connect(&ep,addr,&pin,&wrong).await.is_err());
                let c=super::super::connect(&ep,addr,&pin,&token).await.unwrap();
                let mut assembler=confluence_engine::packet::Assembler::new(250);let start=Instant::now();
                let jpeg=timeout(Duration::from_secs(5),async{
                    loop{let d=c.read_datagram().await.unwrap();
                        if let Ok(p)=confluence_engine::packet::Packet::decode(&d){
                            if let Ok(Some(body))=assembler.push(p,start.elapsed().as_millis() as u64){break body;}
                        }
                    }
                }).await.unwrap();
                assert_eq!(jpeg,[255,216,1,2,3,255,217]);
                let (mut tx,mut rx)=c.open_bi().await.unwrap();
                tx.write_all(b"CFI1").await.unwrap();assert_eq!(timeout(Duration::from_secs(3),rx.read_to_end(3)).await.unwrap().unwrap(),b"NO!");
                c.close(0u32.into(),b"viewer stopped");
            })
        }));
        fixture.stop.store(true,Ordering::Release);
        assert!(thread.join().unwrap().is_ok());result.unwrap();
    }
}

//! Consent-driven single-viewer Android host; no remote input or audio capture.
use anyhow::{ensure,Context,Result};
use jni::{JNIEnv,objects::{JByteArray,JClass,JObject,JString},sys::jint};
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
fn ready(env:&mut JNIEnv,cb:&JObject,address:&str,token:&str)->Result<()>{
    let a=JObject::from(env.new_string(address)?);let t=JObject::from(env.new_string(token)?);
    env.call_method(cb,"onReady","(Ljava/lang/String;Ljava/lang/String;)V",&[(&a).into(),(&t).into()])?;
    env.delete_local_ref(a)?;env.delete_local_ref(t)?;Ok(())
}
fn poll(env:&mut JNIEnv,cb:&JObject)->Result<Option<Vec<u8>>>{
    let obj=env.call_method(cb,"pollFrame","()[B",&[])?.l()?;if obj.is_null(){return Ok(None);}
    let a=JByteArray::from(obj);
    let n=env.get_array_length(&a)? as usize;
    ensure!(n>4&&n<=MAX_FRAME,"Invalid captured frame size");
    let bytes=env.convert_byte_array(&a)?;env.delete_local_ref(a)?;
    ensure!(bytes.starts_with(&[255,216])&&bytes.ends_with(&[255,217]),"Invalid JPEG capture");
    Ok(Some(bytes))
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
async fn serve(env:&mut JNIEnv<'_>,cb:&JObject<'_>,bind:String,cert:Vec<u8>,key:Vec<u8>,viewer:Vec<u8>)->Result<()>{
    let addr:SocketAddr=bind.parse()?;ensure!(addr.is_ipv4(),"IPv4 required");
    let pin=CertificateDer::from(viewer);
    let endpoint=Endpoint::server(server(cert,key,&pin)?,addr)?;
    let mut random=[0u8;32];SystemRandom::new().fill(&mut random).map_err(|_|anyhow::anyhow!("Random generation failed"))?;
    let token=random.iter().map(|b|format!("{b:02x}")).collect::<String>();
    ready(env,cb,&endpoint.local_addr()?.to_string(),&token)?;
    let started=Instant::now();let mut deadline=Instant::now()+Duration::from_secs(60);
    loop{
        if super::stopped(env,cb)?||started.elapsed()>=Duration::from_secs(7200){break;}
        ensure!(Instant::now()<deadline,"Viewer connection window expired");
        let incoming=match timeout(Duration::from_millis(100),endpoint.accept()).await{Ok(Some(i))=>i,Ok(None)=>break,Err(_)=>continue};
        let c=match timeout(Duration::from_secs(4),incoming).await{Ok(Ok(c))=>c,_=>continue};
        if !matches!(timeout(Duration::from_secs(4),authenticate(&c,&pin,&token)).await,Ok(Ok(()))){
            c.close(1u32.into(),b"pairing rejected");continue;
        }
        super::status(env,cb,"Approved viewer connected")?;
        // Discard any image captured before authentication.
        let _=poll(env,cb)?;
        let deny=tokio::spawn(deny_input(c.clone()));
        let mut id=1u64;
        let mut last_frame=Instant::now();
        loop{
            if super::stopped(env,cb)?||started.elapsed()>=Duration::from_secs(7200){
                deny.abort();c.close(0u32.into(),b"host stopped");endpoint.close(0u32.into(),b"host stopped");
                let _=timeout(Duration::from_secs(1),endpoint.wait_idle()).await;return Ok(());
            }
            if c.close_reason().is_some(){break;}
            if let Some(frame)=poll(env,cb)?{
                last_frame=Instant::now();
                let end=Clock::now()+Duration::from_millis(35);
                for p in fragment_resilient(id,&frame).map_err(|e|anyhow::anyhow!("Frame fragmentation: {e:?}"))?{
                    let bytes=p.encode().map_err(|e|anyhow::anyhow!("Frame packet: {e:?}"))?;
                    if !matches!(timeout_at(end,c.send_datagram_wait(bytes.into())).await,Ok(Ok(()))){break;}
                }
                id=id.checked_add(1).context("Frame counter exhausted")?;
            }else{tokio::time::sleep(Duration::from_millis(8)).await;}
            if last_frame.elapsed()>Duration::from_secs(15){deny.abort();anyhow::bail!("Capture stopped producing frames");}
        }
        deny.abort();c.close(0u32.into(),b"session ended");deadline=Instant::now()+Duration::from_secs(30);
        super::status(env,cb,"Waiting for approved viewer to reconnect")?;
    }
    endpoint.close(0u32.into(),b"host stopped");Ok(())
}
#[no_mangle]
pub extern "system" fn Java_com_somniel_confluence_NativeClient_host(mut env:JNIEnv,_:JClass,bind:JString,cert:JByteArray,key:JByteArray,viewer:JByteArray,cb:JObject)->jint{
    let result=(||->Result<()>{
        let bind:String=env.get_string(&bind)?.into();
        let cert=env.convert_byte_array(cert)?;let key=env.convert_byte_array(key)?;let viewer=env.convert_byte_array(viewer)?;
        let rt=tokio::runtime::Builder::new_current_thread().enable_all().build()?;
        rt.block_on(serve(&mut env,&cb,bind,cert,key,viewer))
    })();
    if result.is_ok(){let _=super::status(&mut env,&cb,"Hosting stopped");0}else{
        if !env.exception_check().unwrap_or(true){let _=super::status(&mut env,&cb,"Hosting ended; check network and approved certificate");}1
    }
}

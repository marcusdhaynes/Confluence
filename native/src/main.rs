//! Native QUIC transport; remote input is explicitly opt-in.
mod input;
mod feedback;
mod recovery;
mod gamepad;
mod audio;
mod identity;
struct AbortInput(tokio::task::JoinHandle<()>);
impl Drop for AbortInput {fn drop(&mut self){self.0.abort();}}
use anyhow::{ensure, Context, Result};
use bytes::Bytes;
use confluence_engine::packet::{fragment, fragment_resilient, Assembler, Packet};
use quinn::{ClientConfig, Endpoint, ServerConfig};
use rustls::pki_types::{CertificateDer, PrivatePkcs8KeyDer};
use std::{net::{Ipv4Addr,SocketAddr},sync::Arc,time::{Duration,Instant}};
use tokio::time::{timeout,timeout_at,Instant as TokioInstant};

use rand::RngCore;
use sha2::{Digest, Sha256};
use std::{fs::{self, OpenOptions}, io::Write};
use rustls::pki_types::PrivateKeyDer;
use tokio::io::{AsyncReadExt, AsyncWriteExt};

fn write_new(path:&str,data:&[u8],secret:bool)->Result<()>{
 let mut o=OpenOptions::new();o.write(true).create_new(true);
 #[cfg(unix)]{use std::os::unix::fs::OpenOptionsExt;o.mode(if secret{0o600}else{0o644});}
 let mut f=o.open(path).with_context(||format!("cannot create {path}; refusing to overwrite"))?;
 f.write_all(data)?;f.sync_all()?;Ok(())
}
fn generate_identity(cert_path:&str,key_path:&str)->Result<()>{
 ensure!(cert_path!=key_path,"certificate and private key paths must differ");
 let generated=rcgen::generate_simple_self_signed(vec!["confluence-host".into()])?;
 let cert=generated.cert.der().as_ref().to_vec();let key=generated.key_pair.serialize_der();
 write_new(key_path,&key,true)?;write_new(cert_path,&cert,false)?;
 let digest=Sha256::digest(generated.cert.der().as_ref());
 let fingerprint=digest.iter().map(|b|format!("{b:02X}")).collect::<Vec<_>>().join(":");
 println!("Identity created. SHA-256 certificate fingerprint: {fingerprint}");
 println!("Keep {key_path} private. Copy {cert_path} to the viewer through a trusted channel.");Ok(())
}
fn load_certs(path:&str)->Result<Vec<CertificateDer<'static>>>{
 let bytes=fs::read(path).with_context(||format!("cannot read DER certificate {path}"))?;
 ensure!(!bytes.is_empty(),"certificate file is empty");Ok(vec![CertificateDer::from(bytes)])
}
fn load_key(path:&str)->Result<PrivateKeyDer<'static>>{
 let bytes=fs::read(path).context("cannot read DER private key")?;
 ensure!(!bytes.is_empty(),"private key file is empty");
 Ok(PrivateKeyDer::Pkcs8(PrivatePkcs8KeyDer::from(bytes)))
}
fn constant_time_eq(a:&[u8],b:&[u8])->bool{
 if a.len()!=b.len(){return false;}a.iter().zip(b).fold(0u8,|d,(x,y)|d|(*x^*y))==0
}
async fn authenticate_host(c:&quinn::Connection,token:&[u8])->Result<()>{
 let (mut send,mut recv)=timeout(Duration::from_secs(10),c.accept_bi()).await.context("client did not open control stream")??;
 let request=timeout(Duration::from_secs(10),recv.read_to_end(256)).await.context("authentication timed out")??;
 let prefix=b"CONFLUENCE/1:";
 ensure!(request.starts_with(prefix),"unsupported client protocol");
 ensure!(constant_time_eq(&request[prefix.len()..],token),"invalid pairing token");
 send.write_all(b"OK/1").await?;send.finish()?;Ok(())
}
async fn authenticate_viewer(c:&quinn::Connection,token:&[u8])->Result<()>{
 ensure!(token.len()==64&&token.iter().all(|b|b.is_ascii_hexdigit()),"CONFLUENCE_TOKEN must be a 64-character hex token");
 let (mut send,mut recv)=timeout(Duration::from_secs(10),c.open_bi()).await.context("cannot open control stream")??;
 let mut request=b"CONFLUENCE/1:".to_vec();request.extend_from_slice(token);
 send.write_all(&request).await?;send.finish()?;
 let response=timeout(Duration::from_secs(10),recv.read_to_end(32)).await.context("host authentication timed out")??;
 ensure!(response==b"OK/1","host rejected pairing token");Ok(())
}
// Apply one frame-wide deadline to queue admission; already queued datagrams
// may still be delivered later. Do not restart the timeout for each shard.
async fn queue_before(c:&quinn::Connection,data:Bytes,deadline:TokioInstant)->Result<bool>{
 if TokioInstant::now()>=deadline{return Ok(false);}
 let max=c.max_datagram_size().context("QUIC datagrams unavailable")?;
 if data.len()>max{return Ok(false);}
 match timeout_at(deadline,c.send_datagram_wait(data)).await{
  Ok(Ok(()))=>Ok(true),
  Ok(Err(e))=>Err(e.into()),
  Err(_)=>Ok(false),
 }
}
async fn remote_host(bind:&str,cert_path:&str,key_path:&str,drop_first:bool,allow_input:bool,drop_burst:bool,frame_budget_ms:u64,gamepad_path:Option<String>,trusted_viewer:Option<&str>)->Result<()>{
 ensure!(!allow_input||input::supported(),"remote input is currently supported only on Windows hosts");
 let viewer_pin=trusted_viewer.map(identity::pin).transpose()?;
 ensure!((10..=250).contains(&frame_budget_ms),"frame budget must be 10–250 ms");
 let mut config=identity::server(cert_path,key_path,viewer_pin.as_ref())?;
 let mut transport=quinn::TransportConfig::default();
 transport.datagram_send_buffer_size(128*1024);
 config.transport_config(Arc::new(transport));
 let address:SocketAddr=bind.parse().context("invalid --bind address")?;
 let endpoint=Endpoint::server(config,address)?;
 let mut token=[0u8;32];let mut rng=rand::rngs::OsRng;rng.fill_bytes(&mut token);
 let token_hex=token.iter().map(|b|format!("{b:02x}")).collect::<String>();
 eprintln!("LISTENING {}",endpoint.local_addr()?);eprintln!("CERTIFICATE {cert_path}");eprintln!("PAIRING TOKEN {token_hex}");
 let incoming=endpoint.accept().await.context("QUIC endpoint closed")?;
 let connection=timeout(Duration::from_secs(60),incoming).await.context("connection timed out")??;
 if let Some(pin)=viewer_pin.as_ref(){if let Err(error)=identity::check(&connection,pin){connection.close(1u32.into(),b"device rejected");return Err(error);}}
 if let Err(error)=authenticate_host(&connection,token_hex.as_bytes()).await{connection.close(1u32.into(),b"pairing rejected");return Err(error);}
 eprintln!("CONNECTED {}",connection.remote_address());
 if viewer_pin.is_some(){eprintln!("DEVICE VERIFIED viewer certificate and private key");}
 let _input_task=AbortInput(tokio::spawn(input::host(connection.clone(),allow_input,gamepad_path)));
 connection.max_datagram_size().context("QUIC datagrams unavailable")?;
 let mut input=tokio::io::stdin();let mut frame_id=1u64;
 let mut completed=0u64;let mut abandoned=0u64;let mut last_report=Instant::now();
 let sent=Arc::new(std::sync::atomic::AtomicU64::new(0));
 let feedback=Arc::new(std::sync::Mutex::new(feedback::Feedback::default()));
 let _feedback_task=AbortInput(tokio::spawn(feedback::receive(connection.clone(),sent.clone(),feedback.clone())));
 loop{
  let mut prefix=[0u8;4];if input.read(&mut prefix[..1]).await?==0{break;}
  input.read_exact(&mut prefix[1..]).await?;
  let size=u32::from_be_bytes(prefix) as usize;
  ensure!(size>0&&size<=confluence_engine::packet::MAX_FRAME,"invalid frame size");
  let mut frame=vec![0u8;size];input.read_exact(&mut frame).await?;
  let deadline=TokioInstant::now()+Duration::from_millis(frame_budget_ms);
  let packets=fragment_resilient(frame_id,&frame).map_err(|e|anyhow::anyhow!("packetization: {e:?}"))?;
  sent.store(frame_id,std::sync::atomic::Ordering::Relaxed);
  let mut all_queued=true;
  for packet in packets{
   if drop_first&&packet.index==0{continue;}
   if drop_burst&&packet.index<4&&frame.len()>=32_000{continue;}
   let encoded=packet.encode().map_err(|e|anyhow::anyhow!("packet encoding: {e:?}"))?;
   if !queue_before(&connection,Bytes::from(encoded),deadline).await?{all_queued=false;break;}
  }
  if all_queued{completed+=1;}else{abandoned+=1;}
  if last_report.elapsed()>=Duration::from_secs(2){
   let gap=feedback.lock().unwrap().fresh_gap(Instant::now());
   let suffix=gap.map(|p|format!(" receiver_gap_pct={p}")).unwrap_or_default();
   eprintln!("VIDEO queued={completed} abandoned={abandoned} rtt_ms={} free_queue_bytes={}{suffix}",connection.rtt().as_millis(),connection.datagram_send_buffer_space());
   last_report=Instant::now();
  }
  frame_id=frame_id.checked_add(1).context("frame sequence exhausted")?;
 }
 connection.close(0u32.into(),b"host stopped");endpoint.wait_idle().await;Ok(())
}
async fn remote_view(address:&str,cert_path:&str,control:bool,extended:bool,controller:bool,viewer_identity:Option<(&str,&str)>)->Result<()>{
 let host_pin=identity::pin(cert_path)?;
 let config=identity::client(&host_pin,viewer_identity)?;
 let bind:SocketAddr="0.0.0.0:0".parse()?;let mut endpoint=Endpoint::client(bind)?;
 endpoint.set_default_client_config(config);
 let remote:SocketAddr=address.parse().context("invalid --address; use IP:port")?;
 let connection=timeout(Duration::from_secs(30),endpoint.connect(remote,"confluence-host")?).await.context("connection timed out")??;
 identity::check(&connection,&host_pin)?;
 let token=std::env::var("CONFLUENCE_TOKEN").context("set CONFLUENCE_TOKEN to the host pairing token")?;
 authenticate_viewer(&connection,token.as_bytes()).await?;
 eprintln!("CONNECTED securely to {}",connection.remote_address());
 let input_task=if control{let c=connection.clone();Some(tokio::spawn(async move{if let Err(e)=input::viewer(c,extended,controller).await{eprintln!("INPUT DENIED: {e}");}}))}else{None};
 let mut assembler=Assembler::new(250);let start=Instant::now();let mut output=tokio::io::stdout();
 let mut report=feedback::Report::default();let mut last_feedback=Instant::now();
 loop{
  let datagram=match connection.read_datagram().await{Ok(d)=>d,Err(_)=>break};
  let packet=match Packet::decode(&datagram){Ok(p)=>p,Err(_)=>continue};
  let now=start.elapsed().as_millis().min(u64::MAX as u128) as u64;
  let id=packet.frame;
  match assembler.push(packet,now){
   Ok(Some(frame))=>{let size=u32::try_from(frame.len()).context("frame too large")?;output.write_all(&size.to_be_bytes()).await?;output.write_all(&frame).await?;output.flush().await?;report.complete(id);
    if last_feedback.elapsed()>=Duration::from_secs(2){let _=connection.send_datagram(report.encode());last_feedback=Instant::now();}
   }
   Ok(None)=>{},
   Err(confluence_engine::packet::PacketError::Expired)=>{},
   Err(error)=>eprintln!("Discarded malformed frame packet: {error:?}"),
  }
 }
 connection.close(0u32.into(),b"viewer stopped");if let Some(t)=input_task{t.abort();let _=t.await;}endpoint.wait_idle().await;Ok(())
}
fn optional_budget(args:&[String])->Result<u64>{
 if args.iter().any(|x|x=="--frame-budget-ms"){
  let value:u64=flag_value(args,"--frame-budget-ms")?.parse().context("invalid frame budget")?;
  ensure!((10..=250).contains(&value),"frame budget must be 10–250 ms");Ok(value)
 }else{Ok(100)}
}
fn flag_value(args:&[String],name:&str)->Result<String>{
 let i=args.iter().position(|x|x==name).with_context(||format!("missing {name}"))?;
 args.get(i+1).cloned().with_context(||format!("missing value after {name}"))
}


fn endpoints()->Result<(Endpoint,Endpoint)>{
    let generated=rcgen::generate_simple_self_signed(vec!["localhost".into()])?;
    let cert:CertificateDer<'static>=generated.cert.der().clone();
    let key=PrivatePkcs8KeyDer::from(generated.key_pair.serialize_der());
    let server_config=ServerConfig::with_single_cert(vec![cert.clone()],key.into())?;
    let addr=SocketAddr::from((Ipv4Addr::LOCALHOST,0));
    let server=Endpoint::server(server_config,addr)?;
    // Trust only the certificate generated for this local diagnostic.
    let mut roots=rustls::RootCertStore::empty();
    roots.add(cert)?;
    let mut client=Endpoint::client(addr)?;
    client.set_default_client_config(ClientConfig::with_root_certificates(Arc::new(roots))?);
    Ok((server,client))
}
async fn probe()->Result<()>{
    let (server,client)=endpoints()?;
    let address=server.local_addr()?;
    let accepted=async{let incoming=server.accept().await.context("server closed")?;Ok::<_,anyhow::Error>(incoming.await?)};
    let connected=async{Ok::<_,anyhow::Error>(client.connect(address,"localhost")?.await?)};
    let (host,viewer)=tokio::try_join!(accepted,connected)?;
    // Reliable control stream with protocol version negotiation.
    let control_host=async{
        let (mut send,mut recv)=host.accept_bi().await?;
        let request=recv.read_to_end(32).await?;
        ensure!(request==b"CONFLUENCE/1","protocol mismatch");
        send.write_all(b"OK/1").await?;send.finish()?;
        Ok::<_,anyhow::Error>(())
    };
    let control_viewer=async{
        let (mut send,mut recv)=viewer.open_bi().await?;
        send.write_all(b"CONFLUENCE/1").await?;send.finish()?;
        ensure!(recv.read_to_end(32).await?==b"OK/1","invalid response");
        Ok::<_,anyhow::Error>(())
    };
    tokio::try_join!(control_host,control_viewer)?;
    let original:Vec<u8>=(0..2500).map(|i|(i%251) as u8).collect();
    let packets=fragment(1,&original,true).map_err(|e|anyhow::anyhow!("fragment: {e:?}"))?;
    let max=host.max_datagram_size().context("datagrams not negotiated")?;
    let start=Instant::now();
    // Drop shard 1 deliberately; remaining packets travel over real QUIC datagrams.
    for (index,packet) in packets.iter().enumerate(){
        if index==1{continue;}
        let bytes=packet.encode().map_err(|e|anyhow::anyhow!("encode: {e:?}"))?;
        ensure!(bytes.len()<=max,"path datagram budget too small");
        host.send_datagram(Bytes::from(bytes))?;
        let received=viewer.read_datagram().await?;
        ensure!(received.len()<=max,"invalid datagram");
        // Confirm each send to keep this diagnostic deterministic on loopback.
        viewer.send_datagram(received)?;
        let echoed=host.read_datagram().await?;
        ensure!(echoed.as_ref()==packet.encode().map_err(|e|anyhow::anyhow!("{e:?}"))?.as_slice(),"echo mismatch");
    }
    // Second pass exercises live receive/reassembly with an intentional erasure.
    let mut assembler=Assembler::new(3000);
    let mut recovered=None;
    for (index,packet) in packets.into_iter().enumerate(){
        if index==1{continue;}
        host.send_datagram(Bytes::from(packet.encode().map_err(|e|anyhow::anyhow!("{e:?}"))?))?;
        let received=viewer.read_datagram().await?;
        let p=Packet::decode(&received).map_err(|e|anyhow::anyhow!("{e:?}"))?;
        recovered=assembler.push(p,start.elapsed().as_millis() as u64).map_err(|e|anyhow::anyhow!("{e:?}"))?.or(recovered);
    }
    ensure!(recovered.as_deref()==Some(original.as_slice()),"frame recovery mismatch");
    println!("PASS: TLS-validated QUIC, reliable control, datagrams, one erased shard recovered; elapsed {:?} (loopback diagnostic, not video latency)",start.elapsed());
    host.close(0u32.into(),b"done");viewer.close(0u32.into(),b"done");
    server.wait_idle().await;client.wait_idle().await;
    Ok(())
}
#[tokio::main]
async fn main()->Result<()>{
 let args=std::env::args().skip(1).collect::<Vec<_>>();
 if args.iter().any(|x|x=="--sign-relay-challenge"){
  let challenge=flag_value(&args,"--challenge")?;
  ensure!(challenge.len()==64&&challenge.bytes().all(|b|b.is_ascii_digit()||(b'a'..=b'f').contains(&b)),"Invalid relay challenge");
  let path=flag_value(&args,"--key")?;
  ensure!(fs::metadata(&path)?.len()<=65536,"Private key too large");
  let key=rustls::pki_types::PrivateKeyDer::Pkcs8(rustls::pki_types::PrivatePkcs8KeyDer::from(fs::read(path)?));
  let signer=rustls::crypto::ring::sign::any_supported_type(&key)?;
  let signer=signer.choose_scheme(&[rustls::SignatureScheme::ECDSA_NISTP256_SHA256]).context("Expected P-256 device key")?;
  let signature=signer.sign(format!("CONFLUENCE-RELAY-PROOF/1:{challenge}").as_bytes())?;
  println!("{}",signature.iter().map(|b|format!("{b:02x}")).collect::<String>());return Ok(());
 }
 if args.iter().any(|x|x=="--check-identity"){identity::server(&flag_value(&args,"--cert")?,&flag_value(&args,"--key")?,None)?;println!("IDENTITY OK");return Ok(());}
 if args.iter().any(|x|x=="--check-public-cert"){identity::validate_public(&flag_value(&args,"--cert")?)?;println!("CERTIFICATE OK");return Ok(());}
 let relay_safe=args.iter().any(|x|x=="--relay-safe");
 let relay_address=if args.iter().any(|x|x=="--relay-address"){Some(flag_value(&args,"--relay-address")?)}else{None};
 ensure!(!relay_safe||args.iter().any(|x|x=="--recover"),"relay transport requires --recover");
 ensure!(relay_address.is_none()||relay_safe&&args.iter().any(|x|x=="--view")&&!args.iter().any(|x|x=="--control"),"alternate relay route requires recoverable view-only mode");
 let trust_viewer=if args.iter().any(|x|x=="--trust-viewer-cert"){
  ensure!(args.iter().any(|x|x=="--host"),"--trust-viewer-cert requires --host");Some(flag_value(&args,"--trust-viewer-cert")?)
 }else{None};
 let viewer_cert=if args.iter().any(|x|x=="--viewer-cert"){Some(flag_value(&args,"--viewer-cert")?)}else{None};
 let viewer_key=if args.iter().any(|x|x=="--viewer-key"){Some(flag_value(&args,"--viewer-key")?)}else{None};
 ensure!(viewer_cert.is_some()==viewer_key.is_some(),"viewer certificate and key must be supplied together");
 ensure!(viewer_cert.is_none()||args.iter().any(|x|x=="--view"),"viewer identity requires --view");
 let viewer_identity=viewer_cert.as_deref().zip(viewer_key.as_deref());
 ensure!(!relay_safe||if args.iter().any(|x|x=="--host"){trust_viewer.is_some()}else{args.iter().any(|x|x=="--view")&&viewer_identity.is_some()&&!args.iter().any(|x|x=="--control")},"relay sessions require mutually authenticated identities and view-only viewer");
 let gamepad_path=if args.iter().any(|x|x=="--gamepad-dll"){
  ensure!(cfg!(windows)&&args.iter().any(|x|x=="--host")&&args.iter().any(|x|x=="--allow-input"),"--gamepad-dll requires explicit Windows host input authorization");
  let p=flag_value(&args,"--gamepad-dll")?;
  ensure!(std::path::Path::new(&p).is_absolute()&&std::path::Path::new(&p).is_file(),"supply an existing absolute path to a trusted local gamepad DLL");
  Some(p)
 }else{None};
 let controller=args.iter().any(|x|x=="--gamepad");
 let audio_enabled=args.iter().any(|x|x=="--audio");
 ensure!(!audio_enabled||args.iter().any(|x|x=="--recover"),"audio requires --recover");
 ensure!(!controller||args.iter().any(|x|x=="--view")&&args.iter().any(|x|x=="--control"),"--gamepad requires --view --control");
 if args.iter().any(|x|x=="--generate-identity"){return generate_identity(&flag_value(&args,"--cert")?,&flag_value(&args,"--key")?);}
 if args.iter().any(|x|x=="--recover"){
  ensure!(!args.iter().any(|x|matches!(x.as_str(),"--drop-first-shard"|"--drop-burst")),"recovery does not support diagnostic shard dropping");
  if args.iter().any(|x|x=="--host"){return recovery::host(&flag_value(&args,"--bind")?,&flag_value(&args,"--cert")?,&flag_value(&args,"--key")?,optional_budget(&args)?,args.iter().any(|x|x=="--allow-input"),gamepad_path,audio_enabled,trust_viewer.as_deref(),relay_safe).await;}
  if args.iter().any(|x|x=="--view"){return recovery::viewer(&flag_value(&args,"--address")?,&flag_value(&args,"--trust-cert")?,args.iter().any(|x|x=="--control"),args.iter().any(|x|x=="--extended-input"),controller,audio_enabled,viewer_identity,relay_safe,relay_address.as_deref()).await;}
  anyhow::bail!("--recover requires --host or --view");
 }
 if args.iter().any(|x|x=="--host"){return remote_host(&flag_value(&args,"--bind")?,&flag_value(&args,"--cert")?,&flag_value(&args,"--key")?,args.iter().any(|x|x=="--drop-first-shard"),args.iter().any(|x|x=="--allow-input"),args.iter().any(|x|x=="--drop-burst"),optional_budget(&args)?,gamepad_path,trust_viewer.as_deref()).await;}
 if args.iter().any(|x|x=="--view"){return remote_view(&flag_value(&args,"--address")?,&flag_value(&args,"--trust-cert")?,args.iter().any(|x|x=="--control"),args.iter().any(|x|x=="--extended-input"),controller,viewer_identity).await;}
 if args.iter().any(|x|x=="--media"){return media_session().await;}
 timeout(Duration::from_secs(15),probe()).await.context("diagnostic timed out")??;Ok(())
}
#[cfg(test)]
mod tests{
    #[tokio::test]
    async fn encrypted_loopback(){tokio::time::timeout(std::time::Duration::from_secs(15),super::probe()).await.unwrap().unwrap();}
}

async fn media_session()->Result<()>{
    use std::io::{Read,Write};
    use confluence_engine::packet::MAX_FRAME;
    let (server,client)=endpoints()?;
    let address=server.local_addr()?;
    let accepted=async{Ok::<_,anyhow::Error>(server.accept().await.context("server closed")?.await?)};
    let connected=async{Ok::<_,anyhow::Error>(client.connect(address,"localhost")?.await?)};
    let (host,viewer)=timeout(Duration::from_secs(5),async{tokio::try_join!(accepted,connected)}).await??;
    let max=host.max_datagram_size().context("datagrams not negotiated")?;
    let mut input=std::io::stdin().lock();
    let mut output=std::io::stdout().lock();
    let start=Instant::now();
    let mut assembler=Assembler::new(5000);
    for frame_id in 1..=300u64{
        let mut prefix=[0u8;4];
        if input.read(&mut prefix[..1])?==0{break;}
        input.read_exact(&mut prefix[1..])?;
        let size=u32::from_be_bytes(prefix) as usize;
        ensure!(size>0&&size<=MAX_FRAME,"invalid frame length");
        let mut original=vec![0;size];input.read_exact(&mut original)?;
        let packets=fragment(frame_id,&original,true).map_err(|e|anyhow::anyhow!("{e:?}"))?;
        let mut recovered=None;
        // Omit one data shard deliberately. Sequential send/receive isolates correctness,
        // not streaming throughput or latency. Production scheduling remains separate.
        timeout(Duration::from_secs(5),async{
            for (i,packet) in packets.into_iter().enumerate(){
                if i==0{continue;}
                let data=packet.encode().map_err(|e|anyhow::anyhow!("{e:?}"))?;
                ensure!(data.len()<=max,"datagram budget too small");
                host.send_datagram(Bytes::from(data))?;
                let received=viewer.read_datagram().await?;
                let packet=Packet::decode(&received).map_err(|e|anyhow::anyhow!("{e:?}"))?;
                if let Some(frame)=assembler.push(packet,start.elapsed().as_millis() as u64).map_err(|e|anyhow::anyhow!("{e:?}"))?{recovered=Some(frame);}
            }
            Ok::<_,anyhow::Error>(())
        }).await??;
        let frame=recovered.context("frame not recovered")?;
        ensure!(frame==original,"recovered media mismatch");
        output.write_all(&(frame.len() as u32).to_be_bytes())?;
        output.write_all(&frame)?;output.flush()?;
    }
    host.close(0u32.into(),b"done");viewer.close(0u32.into(),b"done");
    timeout(Duration::from_secs(5),async{server.wait_idle().await;client.wait_idle().await;}).await?;
    Ok(())
}

#[cfg(test)]
mod queue_tests{
 use super::*;
 #[test] fn frame_budget_validation(){
  assert_eq!(optional_budget(&[]).unwrap(),100);
  for (s,ok) in [("9",false),("10",true),("250",true),("251",false),("x",false)]{
   assert_eq!(optional_budget(&["--frame-budget-ms".into(),s.into()]).is_ok(),ok);
  }
 }
 #[tokio::test] async fn expired_queue_deadline_drops_without_sending(){
  let (server,client)=endpoints().unwrap();
  let address=server.local_addr().unwrap();
  let (host,view)=tokio::join!(async{server.accept().await.unwrap().await.unwrap()},async{client.connect(address,"localhost").unwrap().await.unwrap()});
  assert!(!queue_before(&host,Bytes::from_static(b"expired"),TokioInstant::now()).await.unwrap());
  assert!(queue_before(&host,Bytes::from_static(b"fresh"),TokioInstant::now()+Duration::from_secs(1)).await.unwrap());
  assert_eq!(timeout(Duration::from_secs(2),view.read_datagram()).await.unwrap().unwrap(),Bytes::from_static(b"fresh"));
 }
}

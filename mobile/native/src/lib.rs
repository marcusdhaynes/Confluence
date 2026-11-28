//! Native Android viewer; shares the desktop packet assembler and wire protocol.
use anyhow::{ensure,Context,Result};
use confluence_engine::packet::{Assembler,Packet};
use jni::{JNIEnv,objects::{JByteArray,JClass,JObject,JString},sys::jint};
use quinn::{ClientConfig,Connection,ConnectionError,Endpoint,TransportConfig,crypto::rustls::QuicClientConfig};
use rustls::{RootCertStore,pki_types::{CertificateDer,PrivateKeyDer,PrivatePkcs8KeyDer}};
use std::{net::SocketAddr,sync::Arc,time::{Duration,Instant}};
use tokio::time::timeout;
use confluence_engine::mobile_sync::{self,Playout};
mod relay;
mod host;

fn status(env:&mut JNIEnv,cb:&JObject,message:&str)->Result<()>{
    let s=env.new_string(message)?;let object=JObject::from(s);
    env.call_method(cb,"onStatus","(Ljava/lang/String;)V",&[(&object).into()])?;
    env.delete_local_ref(object)?;Ok(())
}
fn stopped(env:&mut JNIEnv,cb:&JObject)->Result<bool>{
    Ok(env.call_method(cb,"isStopped","()Z",&[])?.z()?)
}
fn payload(env:&mut JNIEnv,cb:&JObject,method:&str,bytes:&[u8])->Result<()>{
    let array=JObject::from(env.byte_array_from_slice(bytes)?);
    env.call_method(cb,method,"([B)V",&[(&array).into()])?;
    env.delete_local_ref(array)?;Ok(())
}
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
fn control_enabled(env:&mut JNIEnv,cb:&JObject)->Result<bool>{
    Ok(env.call_method(cb,"wantsControl","()Z",&[])?.z()?)
}
fn control_state(env:&mut JNIEnv,cb:&JObject,granted:bool)->Result<()>{
    env.call_method(cb,"onControl","(Z)V",&[jni::objects::JValue::Bool(granted as u8)])?;Ok(())
}
fn poll_input(env:&mut JNIEnv,cb:&JObject,pad:bool)->Result<Option<Vec<u8>>>{
    let obj=env.call_method(cb,"pollInput","()[B",&[])?.l()?;
    if obj.is_null(){return Ok(None);}
    let array=JByteArray::from(obj);let data=env.convert_byte_array(&array)?;
    env.delete_local_ref(array)?;
    ensure!(data.len()==40,"Invalid input length");
    if data[0]==3{
        ensure!(pad&&data[1..4]==[0;3]&&u16::from_be_bytes([data[4],data[5]])&!0xf3ff==0&&data[16..].iter().all(|b|*b==0),"Invalid controller state");
    }else{
        ensure!(data[0]==1&&data[1]<=1&&data[2]<=1&&data[3]==0&&(data[1]!=0||data[2]==0),"Invalid input state");
        for k in 0..=255usize{
            let allowed=matches!(k,8|9|13|16|17|18|19|20|27|32..=40|45|46|48..=57|65..=90|96..=111|112..=123|144|145|186..=192|219..=222);
            ensure!(allowed||data[8+k/8]&(1<<(k%8))==0,"Unsupported key");
        }
    }
    Ok(Some(data))
}
async fn input_channel(c:&Connection,pad:bool)->Result<Option<quinn::SendStream>>{
    timeout(Duration::from_secs(4),async{
        let (mut tx,mut rx)=c.open_bi().await?;
        tx.write_all(if pad{b"CFI3"}else{b"CFI1"}).await?;
        if rx.read_to_end(3).await?==b"YES"{Ok(Some(tx))}else{let _=tx.finish();Ok(None)}
    }).await?
}
fn supported_video(body:&[u8])->bool{
    if body.starts_with(&[255,216])&&body.ends_with(&[255,217]){return true;}
    // Validate independent H.264 access units, same SPS/PPS/IDR contract as desktop.
    let mut types=0u32;let mut first=None;let mut i=0;
    while i+3<body.len(){
        let n=if body[i..].starts_with(&[0,0,0,1]){4}else if body[i..].starts_with(&[0,0,1]){3}else{i+=1;continue};
        if i+n>=body.len(){break;}
        let kind=body[i+n]&31;if first.is_none(){first=Some((i,kind));}
        types|=1u32<<kind;i+=n+1;
    }
    first==Some((0,9))&&types&((1<<7)|(1<<8)|(1<<5))==((1<<7)|(1<<8)|(1<<5))&&types&0x1e==0
}
fn string_callback(env:&mut JNIEnv,cb:&JObject,name:&str)->Result<String>{
    let obj=env.call_method(cb,name,"()Ljava/lang/String;",&[])?.l()?;
    let s=JString::from(obj);let value:String=env.get_string(&s)?.into();env.delete_local_ref(s)?;Ok(value)
}
async fn session(env:&mut JNIEnv<'_>,cb:&JObject<'_>,address:String,token:String,host:Vec<u8>,cert:Vec<u8>,key:Vec<u8>)->Result<()>{
    let addr:SocketAddr=address.parse().context("Enter an IPv4 address and port")?;
    ensure!(addr.is_ipv4()&&addr.port()!=0,"IPv4 endpoint required");
    ensure!(token.len()==64&&token.bytes().all(|b|b.is_ascii_hexdigit()),"Invalid pairing token");
    let relay_remote=string_callback(env,cb,"relayAddress")?;
    let relay_key=string_callback(env,cb,"relayKey")?;
    let mode=string_callback(env,cb,"relayMode")?;
    ensure!(matches!(mode.as_str(),"direct"|"auto"|"relay-only"),"Invalid route mode");
    let relayed=mode!="direct";
    ensure!(!relayed||(!cert.is_empty()&&!key.is_empty()&&!control_enabled(env,cb)?),"Relay requires mutual TLS and view-only mode");
    let pin=CertificateDer::from(host);
    // A wildcard socket can send on LAN and loopback; its loopback source port is fixed.
    let mut endpoint=Endpoint::client("0.0.0.0:0".parse()?)?;
    endpoint.set_default_client_config(config(&pin,cert,key,relayed)?);
    let adapter=if relayed{
        let remote:SocketAddr=relay_remote.parse().context("Relay must be a numeric IPv4 endpoint")?;
        let peer=SocketAddr::from(([127,0,0,1],endpoint.local_addr()?.port()));
        Some(relay::Adapter::start(remote,&relay_key,peer).await?)
    }else{None};
    let mut routes=Vec::new();if mode!="relay-only"{routes.push(addr);}
    if let Some(a)=adapter.as_ref(){routes.push(a.address);}
    let mut route=0usize;
    status(env,cb,"Connecting securely")?;
    let mut c=match connect(&endpoint,routes[0],&pin,&token).await{
        Ok(c)=>c,
        Err(e)=>{if routes.len()==1{return Err(e);}route=1;status(env,cb,"Direct unavailable — trying approved relay")?;connect(&endpoint,routes[1],&pin,&token).await?}
    };
    loop {
        if stopped(env,cb)?{break;}
        control_state(env,cb,false)?;
        status(env,cb,if adapter.as_ref().is_some_and(|a|a.address==routes[route]){"Connected via relay — waiting for video"}else{"Connected directly — waiting for video"})?;
        let pad=env.call_method(cb,"wantsGamepad","()Z",&[])?.z()?;
        let audio=env.call_method(cb,"wantsAudio","()Z",&[])?.z()?;
        let timed=env.call_method(cb,"wantsSync","()Z",&[])?.z()?;
        ensure!(!timed||audio,"Timestamped mode requires audio enabled");
        let mut playout=Playout::default();
        let mut input=if control_enabled(env,cb)?{input_channel(&c,pad).await.unwrap_or(None)}else{None};
        control_state(env,cb,input.is_some())?;
        let mut assembler=Assembler::new(250);let started=Instant::now();
        let mut last_frame=Instant::now();let mut feedback_at=Instant::now();
        let mut highest=0u64;let mut delivered=0u64;
        loop {
            if stopped(env,cb)?{c.close(0u32.into(),b"viewer stopped");return Ok(());}
            if let Some(tx)=input.as_mut(){
                if let Some(data)=poll_input(env,cb,pad)?{
                    if !matches!(timeout(Duration::from_millis(250),tx.write_all(&data)).await,Ok(Ok(()))){c.close(1u32.into(),b"input stalled");break;}
                }
            }
            if timed{
                let now=started.elapsed().as_micros() as u64;
                if let Some(body)=playout.pop_video(now){payload(env,cb,"onFrame",&body)?;}
                for _ in 0..4{if let Some(body)=playout.pop_audio(now){payload(env,cb,"onAudio",&body)?;}else{break;}}
            }
            match timeout(Duration::from_millis(if timed{5}else{16}),c.read_datagram()).await{
                Ok(Ok(d))=>{
                    if d.starts_with(b"CFA1"){
                        let body=&d[4..];
                        if audio&&body.len()>8&&body.len()<=1000&&body[..8]!=[0;8]{
                            if timed{if let Some((at,raw))=mobile_sync::audio(body){playout.push_audio(at,raw,started.elapsed().as_micros() as u64);}}
                            else if !body[8..].starts_with(b"CFA2"){payload(env,cb,"onAudio",body)?;}
                        }
                    }else if let Ok(p)=Packet::decode(&d){
                        let id=p.frame;
                        if let Ok(Some(body))=assembler.push(p,started.elapsed().as_millis() as u64){
                            if timed{
                                let (at,raw)=mobile_sync::video(&body).context("Enable timestamped A/V on the desktop host")?;
                                ensure!(supported_video(raw),"Unsupported video codec");
                                playout.push_video(at,raw,started.elapsed().as_micros() as u64);
                            }else{
                                ensure!(supported_video(&body),"Unsupported video; select matching timestamped A/V mode");
                                payload(env,cb,"onFrame",&body)?;
                            }
                            last_frame=Instant::now();
                            if id>highest{highest=id;delivered=delivered.saturating_add(1);}
                            if feedback_at.elapsed()>=Duration::from_secs(2){
                                let mut report=b"CFR1".to_vec();report.extend_from_slice(&highest.to_be_bytes());report.extend_from_slice(&delivered.to_be_bytes());
                                let _=c.send_datagram(report.into());feedback_at=Instant::now();
                            }
                        }
                    }
                }
                Ok(Err(ConnectionError::ApplicationClosed(close))) if close.reason.as_ref()==b"host stopped"=>return Ok(()),
                Ok(Err(_))=>break,
                Err(_)=>{}
            }
            if last_frame.elapsed()>=Duration::from_secs(4){break;}
        }
        control_state(env,cb,false)?;
        if let Some(mut tx)=input{let _=tx.finish();}
        c.close(0u32.into(),b"viewer stalled");
        status(env,cb,"Reconnecting")?;
        let deadline=Instant::now()+Duration::from_secs(30);let mut delay=250u64;
        loop{
            if stopped(env,cb)?{return Ok(());}
            ensure!(Instant::now()<deadline,"Recovery window expired");
            tokio::time::sleep(Duration::from_millis(delay)).await;
            if stopped(env,cb)?{return Ok(());}
            let remaining=deadline.saturating_duration_since(Instant::now());
            if let Ok(Ok(next))=timeout(remaining,connect(&endpoint,routes[route],&pin,&token)).await{c=next;break;}
            route=(route+1)%routes.len();
            delay=(delay*2).min(2000);
        }
    }
    c.close(0u32.into(),b"viewer stopped");Ok(())
}
#[no_mangle]
pub extern "system" fn Java_com_somniel_confluence_NativeClient_run(mut env:JNIEnv,_:JClass,address:JString,token:JString,host:JByteArray,cert:JByteArray,key:JByteArray,cb:JObject)->jint{
    let result=(||->Result<()>{
        let address:String=env.get_string(&address)?.into();
        let token:String=env.get_string(&token)?.into();
        let host=env.convert_byte_array(host)?;let cert=env.convert_byte_array(cert)?;let key=env.convert_byte_array(key)?;
        let rt=tokio::runtime::Builder::new_current_thread().enable_all().build()?;
        rt.block_on(session(&mut env,&cb,address,token,host,cert,key))
    })();
    match result{Ok(())=>{let _=status(&mut env,&cb,"Disconnected");0},Err(e)=>{if !env.exception_check().unwrap_or(true){let _=status(&mut env,&cb,&format!("Session ended: {e}"));}1}}
}
#[no_mangle]
pub extern "system" fn Java_com_somniel_confluence_NativeClient_generate(mut env:JNIEnv,_:JClass,cert:JString,key:JString)->jint{
    let result=(||->Result<()>{
        use std::{fs::OpenOptions,io::Write,os::unix::fs::OpenOptionsExt};
        let cert:String=env.get_string(&cert)?.into();let key:String=env.get_string(&key)?.into();
        let identity=rcgen::generate_simple_self_signed(vec!["confluence-host".into()])?;
        OpenOptions::new().write(true).create_new(true).mode(0o600).open(&key)?.write_all(&identity.key_pair.serialize_der())?;
        if let Err(e)=OpenOptions::new().write(true).create_new(true).mode(0o600).open(&cert).and_then(|mut f|f.write_all(identity.cert.der().as_ref())){
            let _=std::fs::remove_file(&key);return Err(e.into());
        }
        Ok(())
    })();if result.is_ok(){0}else{1}
}

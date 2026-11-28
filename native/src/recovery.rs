//! Opt-in bounded recovery. Capture survives a network outage.
use crate::audio;
use super::{authenticate_host,authenticate_viewer,feedback,identity,queue_before,AbortInput};
use rustls::pki_types::CertificateDer;
use anyhow::{ensure,Context,Result};
use bytes::Bytes;
use confluence_engine::packet::{fragment_resilient,Assembler,Packet,MAX_FRAME};
use quinn::{Connection,ConnectionError,Endpoint,TransportConfig};
use rand::RngCore;
use std::{io::Read,net::SocketAddr,sync::{Arc,Mutex,atomic::{AtomicU64,Ordering}},time::{Duration,Instant}};
use tokio::{io::AsyncWriteExt,sync::watch,time::{timeout_at,Instant as Clock}};

const GRACE:Duration=Duration::from_secs(30);
const STALL:Duration=Duration::from_secs(4);
const HANDSHAKE:Duration=Duration::from_secs(4);

fn transport(relay_safe:bool)->Arc<TransportConfig>{
    let mut t=TransportConfig::default();
    t.datagram_send_buffer_size(128*1024);
    // Reserve space for relay envelope and outer IP/UDP headers.
    if relay_safe{t.initial_mtu(1200);t.mtu_discovery_config(None);}
    t.max_idle_timeout(Some(Duration::from_secs(5).try_into().expect("valid idle timeout")));
    t.keep_alive_interval(Some(Duration::from_secs(1)));
    Arc::new(t)
}

#[derive(Clone)]
enum Capture{Waiting,Frame(Bytes),End,Error(String)}
fn capture_pipe(audio_enabled:bool)->(watch::Receiver<Capture>,watch::Receiver<Option<Bytes>>){
    let (tx,rx)=watch::channel(Capture::Waiting);
    let (audio_tx,audio_rx)=watch::channel(None);
    std::thread::spawn(move||{
        let mut input=std::io::stdin().lock();
        loop{
            let next=(||->Result<Option<(bool,Bytes)>>{
                let mut header=[0u8;4];
                if input.read(&mut header[..1])?==0{return Ok(None);}
                input.read_exact(&mut header[1..])?;
                let word=u32::from_be_bytes(header);
                let is_audio=word&audio::FLAG!=0;
                let size=(word&!audio::FLAG) as usize;
                ensure!(size>0&&size<=if is_audio{audio::MAX_BODY}else{MAX_FRAME},"invalid capture frame size");
                ensure!(!is_audio||audio_enabled,"audio not authorized");
                let mut frame=vec![0;size];input.read_exact(&mut frame)?;
                if is_audio{ensure!(audio::valid(&frame),"invalid audio packet");}
                Ok(Some((is_audio,Bytes::from(frame))))
            })();
            match next{
                Ok(Some((false,frame)))=>{if tx.send(Capture::Frame(frame)).is_err(){return;}},
                Ok(Some((true,frame)))=>{if audio_tx.send(Some(frame)).is_err(){return;}},
                Ok(None)=>{let _=tx.send(Capture::End);return;},
                Err(e)=>{let _=tx.send(Capture::Error(e.to_string()));return;},
            }
        }
    });
    (rx,audio_rx)
}
async fn capture_ended(rx:&mut watch::Receiver<Capture>)->Result<()>{
    let state=rx.wait_for(|s|matches!(s,Capture::End|Capture::Error(_))).await?;
    match &*state{Capture::Error(e)=>anyhow::bail!("capture: {e}"),_=>Ok(())}
}
async fn accept(endpoint:&Endpoint,token:&[u8],deadline:Clock,viewer_pin:Option<&CertificateDer<'static>>)->Result<Connection>{
    loop{
        let incoming=timeout_at(deadline,endpoint.accept()).await?.context("endpoint closed")?;
        let attempt=deadline.min(Clock::now()+HANDSHAKE);
        let c=match timeout_at(attempt,incoming).await{Ok(Ok(c))=>c,_=>continue};
        if let Some(pin)=viewer_pin{if identity::check(&c,pin).is_err(){c.close(1u32.into(),b"device rejected");continue;}}
        match timeout_at(attempt,authenticate_host(&c,token)).await{
            Ok(Ok(()))=>return Ok(c),
            _=>{c.close(1u32.into(),b"pairing rejected");}
        }
    }
}

enum Outcome{End,Disconnected}
async fn send_session(c:&Connection,rx:&mut watch::Receiver<Capture>,budget:Duration)->Result<Outcome>{
    let sent=Arc::new(AtomicU64::new(0));
    let feedback=Arc::new(Mutex::new(feedback::Feedback::default()));
    let _task=AbortInput(tokio::spawn(feedback::receive(c.clone(),sent.clone(),feedback.clone())));
    let mut frame_id=1u64;
    let mut queued=0u64;let mut abandoned=0u64;let mut last=Instant::now();
    // Only send a newly captured frame after pairing, never replay a stale one.
    let initial=rx.borrow_and_update().clone();
    match initial{Capture::End=>return Ok(Outcome::End),Capture::Error(e)=>anyhow::bail!("capture: {e}"),_=>{}}
    loop{
        tokio::select!{
            _=c.closed()=>return Ok(Outcome::Disconnected),
            changed=rx.changed()=>{if changed.is_err(){return Ok(Outcome::End);}}
        }
        let state=rx.borrow_and_update().clone();
        let frame=match state{Capture::Frame(frame)=>frame,Capture::Waiting=>continue,
            Capture::End=>return Ok(Outcome::End),Capture::Error(e)=>anyhow::bail!("capture: {e}")};
        let deadline=Clock::now()+budget;
        sent.store(frame_id,Ordering::Relaxed);
        let mut complete=true;
        for p in fragment_resilient(frame_id,&frame).map_err(|e|anyhow::anyhow!("packetization: {e:?}"))?{
            let bytes=Bytes::from(p.encode().map_err(|e|anyhow::anyhow!("packet encoding: {e:?}"))?);
            match queue_before(c,bytes,deadline).await{
                Ok(true)=>{},Ok(false)=>{complete=false;break;},Err(e)=>{
                    if c.close_reason().is_some(){return Ok(Outcome::Disconnected);}
                    return Err(e);
                }
            }
        }
        if complete{queued+=1;}else{abandoned+=1;}
        if last.elapsed()>=Duration::from_secs(2){
            let suffix=feedback.lock().unwrap().fresh_gap(Instant::now()).map(|p|format!(" receiver_gap_pct={p}")).unwrap_or_default();
            eprintln!("VIDEO queued={queued} abandoned={abandoned} rtt_ms={} free_queue_bytes={}{suffix}",c.rtt().as_millis(),c.datagram_send_buffer_space());
            last=Instant::now();
        }
        frame_id=frame_id.checked_add(1).context("frame ID exhausted")?;
    }
}

pub async fn host(bind:&str,cert:&str,key:&str,budget_ms:u64,allow_input:bool,gamepad_path:Option<String>,audio_enabled:bool,trusted_viewer:Option<&str>,relay_safe:bool)->Result<()>{
    ensure!(!allow_input||super::input::supported(),"recoverable remote input is supported only on Windows hosts");
    if allow_input{eprintln!("WARNING: remote control authorized for authenticated reconnects until host stops");}
    let viewer_pin=trusted_viewer.map(identity::pin).transpose()?;
    let mut cfg=identity::server(cert,key,viewer_pin.as_ref())?;
    cfg.transport_config(transport(relay_safe));
    let endpoint=Endpoint::server(cfg,bind.parse::<SocketAddr>()?)?;
    let mut secret=[0u8;32];rand::rngs::OsRng.fill_bytes(&mut secret);
    let token=secret.iter().map(|b|format!("{b:02x}")).collect::<String>();
    eprintln!("LISTENING {}",endpoint.local_addr()?);
    eprintln!("CERTIFICATE {cert}");eprintln!("PAIRING TOKEN {token}");
    let (mut rx,audio_rx)=capture_pipe(audio_enabled);
    let mut end_rx=rx.clone();
    let mut deadline=Clock::now()+Duration::from_secs(60);
    let mut paired=false;
    loop{
        let c=tokio::select!{
            result=accept(&endpoint,token.as_bytes(),deadline,viewer_pin.as_ref())=>match result{
                Ok(c)=>c,
                Err(e)=>{if paired{eprintln!("RECOVERY expired");return Ok(());}return Err(e);}
            },
            result=capture_ended(&mut end_rx)=>{result?;return Ok(());}
        };
        eprintln!("CONNECTED {}",c.remote_address());
        if viewer_pin.is_some(){eprintln!("DEVICE VERIFIED viewer certificate and private key");}
        if paired{eprintln!("RECOVERY host resumed");}
        paired=true;
        // Join the cancelled input task before accepting another connection.
        // Dropping its Held state releases any keys/buttons from this session.
        let input_task=tokio::spawn(super::input::host(c.clone(),allow_input,gamepad_path.clone()));
        let audio_task=if audio_enabled{
            let conn=c.clone();let mut a=audio_rx.clone();
            Some(tokio::spawn(async move{
                a.borrow_and_update(); // never replay a packet from before pairing
                while a.changed().await.is_ok(){
                    let body=a.borrow_and_update().clone();
                    if let Some(body)=body{
                        if let Ok(wire)=audio::encode(&body){
                            if queue_before(&conn,wire,Clock::now()+Duration::from_millis(10)).await.is_err(){break;}
                        }
                    }
                }
            }))
        }else{None};
        let outcome=send_session(&c,&mut rx,Duration::from_millis(budget_ms)).await;
        if let Some(t)=audio_task{t.abort();let _=t.await;}
        input_task.abort();
        let _=input_task.await;
        match outcome?{
            Outcome::End=>{c.close(0u32.into(),b"host stopped");endpoint.wait_idle().await;return Ok(());}
            Outcome::Disconnected=>{
                c.close(0u32.into(),b"session ended");
                eprintln!("RECOVERY waiting for paired viewer (30 seconds)");
                deadline=Clock::now()+GRACE;
            }
        }
    }
}

async fn connect(endpoint:&Endpoint,address:SocketAddr,token:&[u8],deadline:Clock,host_pin:&CertificateDer<'static>)->Result<Connection>{
    let c=timeout_at(deadline,endpoint.connect(address,"confluence-host")?).await??;
    if let Err(e)=identity::check(&c,host_pin){c.close(1u32.into(),b"device rejected");return Err(e);}
    match timeout_at(deadline,authenticate_viewer(&c,token)).await{
        Ok(Ok(()))=>Ok(c),
        Ok(Err(e))=>{c.close(1u32.into(),b"pairing rejected");Err(e)},
        Err(e)=>{c.close(1u32.into(),b"authentication timeout");Err(e.into())}
    }
}

pub async fn viewer(address:&str,cert:&str,control:bool,extended:bool,controller:bool,audio_enabled:bool,viewer_identity:Option<(&str,&str)>,relay_safe:bool,relay_address:Option<&str>)->Result<()>{
    let host_pin=identity::pin(cert)?;
    let mut cfg=identity::client(&host_pin,viewer_identity)?;
    cfg.transport_config(transport(relay_safe));
    let mut endpoint=Endpoint::client("0.0.0.0:0".parse()?)?;
    endpoint.set_default_client_config(cfg);
    let addr:SocketAddr=address.parse()?;
    let mut routes=vec![addr];
    if let Some(address)=relay_address{let relay:SocketAddr=address.parse()?;ensure!(relay.ip().is_loopback()&&relay.port()!=0,"relay adapter must use a local socket");ensure!(relay!=addr,"relay route must differ from direct route");routes.push(relay);}
    let token=std::env::var("CONFLUENCE_TOKEN").context("set CONFLUENCE_TOKEN")?;
    ensure!(token.len()==64&&token.bytes().all(|b|b.is_ascii_hexdigit()),"invalid token");
    let mut current=0usize;
    let mut c=match connect(&endpoint,routes[0],token.as_bytes(),Clock::now()+if control||routes.len()>1{HANDSHAKE}else{Duration::from_secs(15)},&host_pin).await{
        Ok(c)=>c,
        Err(e)=>{
            if routes.len()==1{return Err(e);}
            eprintln!("ROUTE direct unavailable; attempting approved relay");
            current=1;
            connect(&endpoint,routes[1],token.as_bytes(),Clock::now()+Duration::from_secs(12),&host_pin).await?
        }
    };
    let mut output=tokio::io::stdout();
    let mut recovery_deadline:Option<Clock>=None;
    let mut delay=Duration::from_millis(250);
    loop{
        eprintln!("CONNECTED securely to {}",c.remote_address());
        if routes.len()>1{eprintln!("ROUTE active {}",if current==0{"direct"}else{"relay"});}
        // Control mode is one native process per attempt: the UI supervisor
        // creates a fresh input queue and decoder instead of replaying stdin.
        let _input=if control{let conn=c.clone();Some(AbortInput(tokio::spawn(async move{
            if let Err(e)=super::input::viewer(conn,extended,controller).await{eprintln!("INPUT DENIED: {e}");}
        })))}else{None};
        let mut assembler=Assembler::new(250);
        let start=Instant::now();
        let mut last_feedback=Instant::now();
        let mut report=feedback::Report::default();
        let mut stall=Clock::now()+STALL;
        loop{
            let until=recovery_deadline.map_or(stall,|d|d.min(stall));
            let datagram=match timeout_at(until,c.read_datagram()).await{
                Ok(Ok(d))=>d,
                Ok(Err(ConnectionError::ApplicationClosed(close))) if close.reason.as_ref()==b"host stopped"=>return Ok(()),
                _=>break
            };
            if let Some(body)=audio::decode(&datagram){
                if audio_enabled{
                    output.write_all(&(audio::FLAG|body.len() as u32).to_be_bytes()).await?;
                    output.write_all(body).await?;output.flush().await?;
                }
                continue;
            }
            let Ok(packet)=Packet::decode(&datagram)else{continue};
            let id=packet.frame;
            if let Ok(Some(frame))=assembler.push(packet,start.elapsed().as_millis() as u64){
                output.write_all(&(frame.len() as u32).to_be_bytes()).await?;
                output.write_all(&frame).await?;output.flush().await?;
                report.complete(id);
                if recovery_deadline.take().is_some(){eprintln!("RECOVERY viewer resumed");}
                delay=Duration::from_millis(250);
                stall=Clock::now()+STALL;
                if last_feedback.elapsed()>=Duration::from_secs(2){
                    let _=c.send_datagram(report.encode());last_feedback=Instant::now();
                }
            }
        }
        c.close(0u32.into(),b"viewer stalled");
        if control{eprintln!("RECOVERY control interrupted");anyhow::bail!("control session interrupted");}
        let deadline=*recovery_deadline.get_or_insert_with(||Clock::now()+GRACE);
        eprintln!("RECOVERY viewer retrying");
        loop{
            ensure!(Clock::now()<deadline,"recovery window expired");
            tokio::time::sleep_until((Clock::now()+delay).min(deadline)).await;
            ensure!(Clock::now()<deadline,"recovery window expired");
            match connect(&endpoint,routes[current],token.as_bytes(),deadline.min(Clock::now()+HANDSHAKE),&host_pin).await{
                Ok(next)=>{c=next;break;}
                Err(_)=>{current=(current+1)%routes.len();delay=(delay*2).min(Duration::from_secs(2));}
            }
        }
    }
}

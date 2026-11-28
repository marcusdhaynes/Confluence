//! Explicitly authorized, session-scoped keyboard/mouse snapshots.
use anyhow::{ensure,Result};
use std::time::{Duration,Instant};
use tokio::time::timeout;
pub const SIZE:usize=40;
const LEASE:Duration=Duration::from_millis(1200);
const MAGIC:&[u8;4]=b"CFI1";

#[derive(Clone,Copy,Debug,Default,PartialEq,Eq)]
pub struct State { pub keys:[u8;32], pub buttons:u8, pub pointer:Option<(u16,u16)> }
pub fn allowed(k:u8)->bool {
    matches!(k,8|9|13|16|17|18|19|20|27|32..=40|45|46|48..=57|65..=90|96..=111|112..=123|144|145|186..=192|219..=222)
}
impl State {
    pub fn decode(b:&[u8])->Result<Self>{
        ensure!(b.len()==SIZE&&b[0]==1&&b[1]<=1&&b[2]<=7&&b[3]==0,"invalid input snapshot");
        let mut keys=[0;32];keys.copy_from_slice(&b[8..]);
        for k in 0..=255u8 {ensure!(!Self::pressed(&keys,k)||allowed(k),"unsupported key");}
        ensure!(b[1]!=0||b[2]==0,"mouse buttons require an active pointer");
        Ok(Self{keys,buttons:b[2],pointer:if b[1]==1{Some((u16::from_be_bytes([b[4],b[5]]),u16::from_be_bytes([b[6],b[7]])))}else{None}})
    }
    fn pressed(keys:&[u8;32],k:u8)->bool{keys[k as usize/8]&(1<<(k%8))!=0}
}
pub trait Backend {
    fn key(&mut self,k:u8,down:bool)->Result<()>;
    fn button(&mut self,k:u8,down:bool)->Result<()>;
    fn pointer(&mut self,x:u16,y:u16)->Result<()>;
}
struct Held<B:Backend>{backend:B,state:State}
impl<B:Backend> Held<B>{
    fn new(backend:B)->Self{Self{backend,state:State::default()}}
    fn apply(&mut self,next:State)->Result<()>{
        if let Some((x,y))=next.pointer { if next.pointer!=self.state.pointer {self.backend.pointer(x,y)?;} }
        // Release keys/buttons before new presses. Update tracked state after each successful operation.
        for down in [false,true] {
            for k in 0..=255u8{
                let old=State::pressed(&self.state.keys,k);let new=State::pressed(&next.keys,k);
                if old!=new&&new==down {
                    self.backend.key(k,new)?;
                    let slot=&mut self.state.keys[k as usize/8];let mask=1<<(k%8);
                    if new{*slot|=mask;}else{*slot&=!mask;}
                }
            }
            for k in 0..3u8 {
                let mask=1<<k;let old=self.state.buttons&mask!=0;let new=next.buttons&mask!=0;
                if old!=new&&new==down{self.backend.button(k,new)?;if new{self.state.buttons|=mask;}else{self.state.buttons&=!mask;}}
            }
        }
        self.state.pointer=next.pointer;Ok(())
    }
}
impl<B:Backend> Drop for Held<B>{
    fn drop(&mut self){
        for k in 0..=255u8{if State::pressed(&self.state.keys,k){if let Err(e)=self.backend.key(k,false){eprintln!("Input key release failed: {e}");}}}
        for k in 0..3u8{if self.state.buttons&(1<<k)!=0{if let Err(e)=self.backend.button(k,false){eprintln!("Input button release failed: {e}");}}}
    }
}

async fn receive<B:Backend>(c:&quinn::Connection,enabled:bool,backend:B)->Result<()>{
    let (mut send,mut recv)=c.accept_bi().await?;
    let mut hello=[0;4];timeout(Duration::from_secs(5),recv.read_exact(&mut hello)).await??;
    ensure!(&hello==MAGIC,"invalid input request");
    if !enabled {
        send.write_all(b"NO!").await?;send.finish()?;
        let _=timeout(Duration::from_secs(2),send.stopped()).await;
        return Ok(());
    }
    send.write_all(b"YES").await?;send.finish()?;
    eprintln!("REMOTE INPUT ACTIVE; stop the host to revoke control");
    let mut held=Held::new(backend);
    let mut last=Instant::now();
    let mut burst=0u32;
    loop {
        let mut b=[0;SIZE];
        match timeout(LEASE,recv.read_exact(&mut b)).await {
            Ok(Ok(()))=>{},
            _=>break,
        }
        if last.elapsed()>=Duration::from_secs(1){last=Instant::now();burst=0;}
        burst+=1;ensure!(burst<=180,"input snapshot rate exceeded");
        held.apply(State::decode(&b)?)?;
    }
    let _=recv.stop(0u32.into());
    eprintln!("REMOTE INPUT ENDED; releasing held inputs");
    Ok(())
}

pub async fn host(c:quinn::Connection,enabled:bool){
    if let Err(e)=receive(&c,enabled,OsBackend).await{eprintln!("Input channel closed: {e}");}
}
pub async fn viewer(c:quinn::Connection)->Result<()>{
    let (mut send,mut recv)=timeout(Duration::from_secs(5),c.open_bi()).await??;
    send.write_all(MAGIC).await?;
    let response=timeout(Duration::from_secs(5),recv.read_to_end(3)).await??;
    if response!=b"YES"{eprintln!("INPUT DENIED");return Ok(());}
    eprintln!("INPUT GRANTED");
    let (tx,mut rx)=tokio::sync::mpsc::channel::<[u8;SIZE]>(1);
    // A dedicated stdin thread cannot block the async runtime's shutdown.
    std::thread::spawn(move||{
        use std::io::Read;
        let mut stdin=std::io::stdin().lock();
        loop{let mut b=[0;SIZE];if stdin.read_exact(&mut b).is_err()||tx.blocking_send(b).is_err(){break;}}
    });
    loop{
        tokio::select!{
            _=c.closed()=>break,
            b=rx.recv()=>match b{
                Some(b)=>{State::decode(&b)?;timeout(LEASE,send.write_all(&b)).await??;}
                None=>break,
            }
        }
    }
    let _=send.finish();Ok(())
}
pub struct OsBackend;
pub fn supported()->bool{cfg!(windows)}
#[cfg(not(windows))]
impl Backend for OsBackend{
    fn key(&mut self,_:u8,_:bool)->Result<()>{anyhow::bail!("native input not supported on this host")}
    fn button(&mut self,_:u8,_:bool)->Result<()>{anyhow::bail!("native input not supported on this host")}
    fn pointer(&mut self,_:u16,_:u16)->Result<()>{anyhow::bail!("native input not supported on this host")}
}
#[cfg(windows)]
mod win{
    use super::*;
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::{SendInput,INPUT,INPUT_0,INPUT_KEYBOARD,INPUT_MOUSE,KEYBDINPUT,MOUSEINPUT,KEYEVENTF_KEYUP,KEYEVENTF_EXTENDEDKEY,MOUSEEVENTF_ABSOLUTE,MOUSEEVENTF_VIRTUALDESK,MOUSEEVENTF_MOVE,MOUSEEVENTF_LEFTDOWN,MOUSEEVENTF_LEFTUP,MOUSEEVENTF_RIGHTDOWN,MOUSEEVENTF_RIGHTUP,MOUSEEVENTF_MIDDLEDOWN,MOUSEEVENTF_MIDDLEUP};
    fn inject(event:INPUT)->Result<()>{
        let n=unsafe{SendInput(1,&event,std::mem::size_of::<INPUT>() as i32)};
        ensure!(n==1,"Windows SendInput refused event (secure/elevated desktops may block input)");Ok(())
    }
    fn mouse(flags:u32,x:i32,y:i32)->Result<()>{
        inject(INPUT{r#type:INPUT_MOUSE,Anonymous:INPUT_0{mi:MOUSEINPUT{dx:x,dy:y,mouseData:0,dwFlags:flags,time:0,dwExtraInfo:0}}})
    }
    impl Backend for OsBackend{
        fn key(&mut self,k:u8,down:bool)->Result<()>{
            let extended=if matches!(k,33..=40|45|46|111){KEYEVENTF_EXTENDEDKEY}else{0};
            inject(INPUT{r#type:INPUT_KEYBOARD,Anonymous:INPUT_0{ki:KEYBDINPUT{wVk:k as u16,wScan:0,dwFlags:extended|if down{0}else{KEYEVENTF_KEYUP},time:0,dwExtraInfo:0}}})
        }
        fn button(&mut self,k:u8,down:bool)->Result<()>{
            let flag=match (k,down){(0,true)=>MOUSEEVENTF_LEFTDOWN,(0,false)=>MOUSEEVENTF_LEFTUP,(1,true)=>MOUSEEVENTF_RIGHTDOWN,(1,false)=>MOUSEEVENTF_RIGHTUP,(2,true)=>MOUSEEVENTF_MIDDLEDOWN,(2,false)=>MOUSEEVENTF_MIDDLEUP,_=>anyhow::bail!("invalid button")};
            mouse(flag,0,0)
        }
        fn pointer(&mut self,x:u16,y:u16)->Result<()>{mouse(MOUSEEVENTF_MOVE|MOUSEEVENTF_ABSOLUTE|MOUSEEVENTF_VIRTUALDESK,x as i32,y as i32)}
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    use std::sync::{Arc,Mutex};
    #[derive(Clone,Default)]
    struct Mock(Arc<Mutex<Vec<(u8,bool)>>>);
    impl Backend for Mock{
        fn key(&mut self,k:u8,d:bool)->Result<()>{self.0.lock().unwrap().push((k,d));Ok(())}
        fn button(&mut self,k:u8,d:bool)->Result<()>{self.0.lock().unwrap().push((k,d));Ok(())}
        fn pointer(&mut self,_:u16,_:u16)->Result<()>{Ok(())}
    }
    fn packet()->[u8;SIZE]{let mut b=[0;SIZE];b[0]=1;b[8+65/8]=1<<(65%8);b}
    #[test] fn reject_invalid(){let mut b=packet();b[8]=1;assert!(State::decode(&b).is_err());b=packet();b[2]=1;assert!(State::decode(&b).is_err());assert!(State::decode(&b[..39]).is_err());}
    #[test] fn deduplicate_and_release(){let m=Mock::default();{let mut h=Held::new(m.clone());let s=State::decode(&packet()).unwrap();h.apply(s).unwrap();h.apply(s).unwrap();}assert_eq!(*m.0.lock().unwrap(),vec![(65,true),(65,false)]);}
    #[tokio::test]
    async fn authorization_and_lease(){
        for enabled in [false,true]{
            let (server,client)=crate::endpoints().unwrap();
            let addr=server.local_addr().unwrap();
            let (host,view)=tokio::join!(async{server.accept().await.unwrap().await.unwrap()},async{client.connect(addr,"localhost").unwrap().await.unwrap()});
            let m=Mock::default();let other=m.clone();
            let host_for_task=host.clone();
            let task=tokio::spawn(async move{receive(&host_for_task,enabled,other).await.unwrap()});
            let (mut tx,mut rx)=view.open_bi().await.unwrap();
            tx.write_all(MAGIC).await.unwrap();
            let reply=rx.read_to_end(3).await.unwrap();
            if enabled{assert_eq!(reply,b"YES");tx.write_all(&packet()).await.unwrap();}
            else{assert_eq!(reply,b"NO!");}
            timeout(Duration::from_secs(4),task).await.unwrap().unwrap();
            assert_eq!(*m.0.lock().unwrap(),if enabled{vec![(65,true),(65,false)]}else{vec![]});
            view.close(0u32.into(),b"done");
        }
    }
}

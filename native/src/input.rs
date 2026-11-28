//! Explicitly authorized, session-scoped keyboard/mouse snapshots.
use anyhow::{ensure,Result};
use std::time::{Duration,Instant};
use tokio::time::timeout;
pub const SIZE:usize=40;
const LEASE:Duration=Duration::from_millis(1200);
const MAGIC:&[u8;4]=b"CFI1";
const MAGIC2:&[u8;4]=b"CFI2";
const MAGIC3:&[u8;4]=b"CFI3";
use crate::gamepad;

#[derive(Clone,Copy,Debug,Default,PartialEq,Eq)]
pub struct State { pub keys:[u8;32], pub buttons:u8, pub pointer:Option<(u16,u16)>, pub motion:Option<(i16,i16)>, pub wheel:Option<(i16,i16)> }
pub fn allowed(k:u8)->bool {
    matches!(k,8|9|13|16|17|18|19|20|27|32..=40|45|46|48..=57|65..=90|96..=111|112..=123|144|145|186..=192|219..=222)
}
impl State {
    pub fn decode(b:&[u8])->Result<Self>{
        Self::decode_version(b,false)
    }
    fn decode_version(b:&[u8],extended:bool)->Result<Self>{
        ensure!(b.len()==SIZE&&b[1]<=1&&b[2]<=7,"invalid input snapshot");
        let absolute=b[0]==1&&b[3]==0;
        let impulse=extended&&b[0]==2&&b[1]==0&&matches!(b[3],1|2);
        ensure!(absolute||impulse,"invalid or unnegotiated input mode");
        let mut keys=[0;32];keys.copy_from_slice(&b[8..]);
        for k in 0..=255u8 {ensure!(!Self::pressed(&keys,k)||allowed(k),"unsupported key");}
        ensure!(impulse||b[1]!=0||b[2]==0,"mouse buttons require an active pointer");
        let delta=(i16::from_be_bytes([b[4],b[5]]),i16::from_be_bytes([b[6],b[7]]));
        if impulse{
            ensure!((delta.0 as i32).abs()<=4096&&(delta.1 as i32).abs()<=4096,"input delta out of bounds");
        }
        Ok(Self{keys,buttons:b[2],pointer:if b[1]==1{Some((u16::from_be_bytes([b[4],b[5]]),u16::from_be_bytes([b[6],b[7]])))}else{None},
            motion:(impulse&&b[3]==1).then_some(delta),wheel:(impulse&&b[3]==2).then_some(delta)})
    }
    fn pressed(keys:&[u8;32],k:u8)->bool{keys[k as usize/8]&(1<<(k%8))!=0}
}
pub trait Backend {
    fn key(&mut self,k:u8,down:bool)->Result<()>;
    fn button(&mut self,k:u8,down:bool)->Result<()>;
    fn pointer(&mut self,x:u16,y:u16)->Result<()>;
    fn relative(&mut self,_x:i16,_y:i16)->Result<()>{anyhow::bail!("relative input unavailable")}
    fn wheel(&mut self,_x:i16,_y:i16)->Result<()>{anyhow::bail!("wheel input unavailable")}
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
        if let Some((x,y))=next.motion{if x!=0||y!=0{self.backend.relative(x,y)?;}}
        if let Some((x,y))=next.wheel{if x!=0||y!=0{self.backend.wheel(x,y)?;}}
        // Impulses are never stored/replayed as held state.
        if next.wheel.is_none(){self.state.pointer=next.pointer;}
        Ok(())
    }
}
impl<B:Backend> Drop for Held<B>{
    fn drop(&mut self){
        for k in 0..=255u8{if State::pressed(&self.state.keys,k){if let Err(e)=self.backend.key(k,false){eprintln!("Input key release failed: {e}");}}}
        for k in 0..3u8{if self.state.buttons&(1<<k)!=0{if let Err(e)=self.backend.button(k,false){eprintln!("Input button release failed: {e}");}}}
    }
}

async fn receive<B:Backend>(c:&quinn::Connection,enabled:bool,backend:B,gamepad_path:Option<&str>)->Result<()>{
    receive_with(c,enabled,backend,gamepad_path,gamepad::open).await
}
async fn receive_with<B:Backend,F>(c:&quinn::Connection,enabled:bool,backend:B,gamepad_path:Option<&str>,open:F)->Result<()>
where F:FnOnce(&str)->Result<Box<dyn gamepad::Sink>>+Send{
    let (mut send,mut recv)=c.accept_bi().await?;
    let mut hello=[0;4];timeout(Duration::from_secs(5),recv.read_exact(&mut hello)).await??;
    let controller=&hello==MAGIC3;
    let extended=&hello==MAGIC2||controller;
    ensure!(&hello==MAGIC||extended,"invalid input request");
    if !enabled || (controller && gamepad_path.is_none()) {
        send.write_all(b"NO!").await?;send.finish()?;
        let _=timeout(Duration::from_secs(2),send.stopped()).await;
        return Ok(());
    }
    let mut pad=if controller{
        match open(gamepad_path.unwrap()){
            Ok(sink)=>Some(gamepad::Lease::new(sink)),
            Err(e)=>{eprintln!("Controller backend unavailable: {e}");send.write_all(b"NO!").await?;send.finish()?;let _=timeout(Duration::from_secs(2),send.stopped()).await;return Ok(());}
        }
    }else{None};
    send.write_all(b"YES").await?;send.finish()?;
    eprintln!("REMOTE INPUT ACTIVE; stop the host to revoke control");
    let mut held=Held::new(backend);
    let mut last=Instant::now();
    let mut burst=0u32;
    loop {
        let mut b=[0;SIZE];
        match timeout(if controller{gamepad::LEASE}else{LEASE},recv.read_exact(&mut b)).await {
            Ok(Ok(()))=>{},
            _=>break,
        }
        if last.elapsed()>=Duration::from_secs(1){last=Instant::now();burst=0;}
        burst+=1;ensure!(burst<=180,"input snapshot rate exceeded");
        if let Some(p)=pad.as_mut(){p.expire(Instant::now())?;}
        if b[0]==3{
            let p=pad.as_mut().ok_or_else(||anyhow::anyhow!("controller not authorized"))?;
            p.apply(gamepad::Report::decode(&b)?,Instant::now())?;
        }else{held.apply(State::decode_version(&b,extended)?)?;}
    }
    let _=recv.stop(0u32.into());
    eprintln!("REMOTE INPUT ENDED; releasing held inputs");
    Ok(())
}

pub async fn host(c:quinn::Connection,enabled:bool,gamepad_path:Option<String>){
    if let Err(e)=receive(&c,enabled,OsBackend,gamepad_path.as_deref()).await{eprintln!("Input channel closed: {e}");}
}
pub async fn viewer(c:quinn::Connection,extended:bool,controller:bool)->Result<()>{
    let (mut send,mut recv)=timeout(Duration::from_secs(5),c.open_bi()).await??;
    send.write_all(if controller{MAGIC3}else if extended{MAGIC2}else{MAGIC}).await?;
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
                Some(b)=>{if controller&&b[0]==3{gamepad::Report::decode(&b)?;}else{State::decode_version(&b,extended||controller)?;}timeout(LEASE,send.write_all(&b)).await??;}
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
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::{SendInput,INPUT,INPUT_0,INPUT_KEYBOARD,INPUT_MOUSE,KEYBDINPUT,MOUSEINPUT,KEYEVENTF_KEYUP,KEYEVENTF_EXTENDEDKEY,MOUSEEVENTF_ABSOLUTE,MOUSEEVENTF_VIRTUALDESK,MOUSEEVENTF_MOVE,MOUSEEVENTF_LEFTDOWN,MOUSEEVENTF_LEFTUP,MOUSEEVENTF_RIGHTDOWN,MOUSEEVENTF_RIGHTUP,MOUSEEVENTF_MIDDLEDOWN,MOUSEEVENTF_MIDDLEUP,MOUSEEVENTF_WHEEL,MOUSEEVENTF_HWHEEL};
    fn inject(event:INPUT)->Result<()>{
        let n=unsafe{SendInput(1,&event,std::mem::size_of::<INPUT>() as i32)};
        ensure!(n==1,"Windows SendInput refused event (secure/elevated desktops may block input)");Ok(())
    }
    fn mouse_data(flags:u32,x:i32,y:i32,data:u32)->Result<()>{
        inject(INPUT{r#type:INPUT_MOUSE,Anonymous:INPUT_0{mi:MOUSEINPUT{dx:x,dy:y,mouseData:data,dwFlags:flags,time:0,dwExtraInfo:0}}})
    }
    fn mouse(flags:u32,x:i32,y:i32)->Result<()>{mouse_data(flags,x,y,0)}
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
        fn relative(&mut self,x:i16,y:i16)->Result<()>{mouse(MOUSEEVENTF_MOVE,x as i32,y as i32)}
        fn wheel(&mut self,x:i16,y:i16)->Result<()>{
            if x!=0{mouse_data(MOUSEEVENTF_HWHEEL,0,0,x as i32 as u32)?;}
            if y!=0{mouse_data(MOUSEEVENTF_WHEEL,0,0,y as i32 as u32)?;}
            Ok(())
        }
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
    #[derive(Default)]
    struct MotionMock(Vec<(i16,i16,u8)>);
    impl Backend for MotionMock{
        fn key(&mut self,_:u8,_:bool)->Result<()>{Ok(())}
        fn button(&mut self,_:u8,_:bool)->Result<()>{Ok(())}
        fn pointer(&mut self,_:u16,_:u16)->Result<()>{Ok(())}
        fn relative(&mut self,x:i16,y:i16)->Result<()>{self.0.push((x,y,1));Ok(())}
        fn wheel(&mut self,x:i16,y:i16)->Result<()>{self.0.push((x,y,2));Ok(())}
    }
    #[test] fn negotiated_impulses_and_neutral_heartbeat(){
        let mut b=[0;SIZE];b[0]=2;b[3]=1;b[4..6].copy_from_slice(&(-12i16).to_be_bytes());b[6..8].copy_from_slice(&20i16.to_be_bytes());
        assert!(State::decode(&b).is_err());
        let mut h=Held::new(MotionMock::default());
        h.apply(State::decode_version(&b,true).unwrap()).unwrap();
        h.apply(State::decode_version(&b,true).unwrap()).unwrap();
        b[4..8].fill(0);h.apply(State::decode_version(&b,true).unwrap()).unwrap();
        b[3]=2;b[6..8].copy_from_slice(&(-120i16).to_be_bytes());h.apply(State::decode_version(&b,true).unwrap()).unwrap();
        assert_eq!(h.backend.0,vec![(-12,20,1),(-12,20,1),(0,-120,2)]);
        b[4..6].copy_from_slice(&4097i16.to_be_bytes());assert!(State::decode_version(&b,true).is_err());
    }
    #[derive(Clone,Default)]
    struct WireMotion(Arc<Mutex<Vec<(i16,i16,u8)>>>);
    impl Backend for WireMotion{
        fn key(&mut self,_:u8,_:bool)->Result<()>{Ok(())}
        fn button(&mut self,_:u8,_:bool)->Result<()>{Ok(())}
        fn pointer(&mut self,_:u16,_:u16)->Result<()>{Ok(())}
        fn relative(&mut self,x:i16,y:i16)->Result<()>{self.0.lock().unwrap().push((x,y,1));Ok(())}
        fn wheel(&mut self,x:i16,y:i16)->Result<()>{self.0.lock().unwrap().push((x,y,2));Ok(())}
    }
    #[tokio::test]
    async fn extended_mouse_over_authenticated_quic_stream(){
        let (server,client)=crate::endpoints().unwrap();
        let addr=server.local_addr().unwrap();
        let (host,view)=tokio::join!(async{server.accept().await.unwrap().await.unwrap()},async{client.connect(addr,"localhost").unwrap().await.unwrap()});
        let m=WireMotion::default();let backend=m.clone();
        let task=tokio::spawn(async move{receive(&host,true,backend,None).await.unwrap()});
        let (mut tx,mut rx)=view.open_bi().await.unwrap();
        tx.write_all(MAGIC2).await.unwrap();
        assert_eq!(rx.read_to_end(3).await.unwrap(),b"YES");
        let mut b=[0u8;SIZE];b[0]=2;b[3]=1;b[4..6].copy_from_slice(&17i16.to_be_bytes());
        tx.write_all(&b).await.unwrap();
        b[4..8].fill(0);tx.write_all(&b).await.unwrap();
        b[3]=2;b[6..8].copy_from_slice(&(-120i16).to_be_bytes());tx.write_all(&b).await.unwrap();
        tx.finish().unwrap();
        timeout(Duration::from_secs(4),task).await.unwrap().unwrap();
        assert_eq!(*m.0.lock().unwrap(),vec![(17,0,1),(0,-120,2)]);
    }
    fn packet()->[u8;SIZE]{let mut b=[0;SIZE];b[0]=1;b[8+65/8]=1<<(65%8);b}
    #[derive(Clone,Default)]
    struct PadMock(Arc<Mutex<Vec<gamepad::Report>>>);
    impl gamepad::Sink for PadMock{fn update(&mut self,r:gamepad::Report)->Result<()>{self.0.lock().unwrap().push(r);Ok(())}}
    #[tokio::test] async fn controller_forwarding_and_independent_lease_over_quic(){
        let (server,client)=crate::endpoints().unwrap();
        let addr=server.local_addr().unwrap();
        let (host,view)=tokio::join!(async{server.accept().await.unwrap().await.unwrap()},async{client.connect(addr,"localhost").unwrap().await.unwrap()});
        let pad=PadMock::default();let backend=pad.clone();
        let task=tokio::spawn(async move{receive_with(&host,true,Mock::default(),Some("mock"),move |_|Ok(Box::new(backend))).await.unwrap()});
        let (mut tx,mut rx)=view.open_bi().await.unwrap();tx.write_all(MAGIC3).await.unwrap();
        assert_eq!(rx.read_to_end(3).await.unwrap(),b"YES");
        let mut b=[0u8;SIZE];b[0]=3;b[4..6].copy_from_slice(&0x1000u16.to_be_bytes());b[6]=255;b[8..10].copy_from_slice(&(-30000i16).to_be_bytes());
        tx.write_all(&b).await.unwrap();
        // Keyboard heartbeats must not extend the independent controller lease.
        let mut heartbeat=[0u8;SIZE];heartbeat[0]=1;
        for _ in 0..8{tokio::time::sleep(Duration::from_millis(100)).await;tx.write_all(&heartbeat).await.unwrap();}
        tx.finish().unwrap();
        timeout(Duration::from_secs(3),task).await.unwrap().unwrap();
        let events=pad.0.lock().unwrap();
        assert_eq!(events.first().unwrap().buttons,0x1000);
        assert_eq!(events.first().unwrap().lx,-30000);
        assert_eq!(events.first().unwrap().left_trigger,255);
        assert_eq!(events.get(1),Some(&gamepad::Report::default()));
        assert_eq!(events.last(),Some(&gamepad::Report::default()));
    }
    #[tokio::test] async fn controller_requires_separate_authorization(){
        let (server,client)=crate::endpoints().unwrap();
        let addr=server.local_addr().unwrap();
        let (host,view)=tokio::join!(async{server.accept().await.unwrap().await.unwrap()},async{client.connect(addr,"localhost").unwrap().await.unwrap()});
        let task=tokio::spawn(async move{receive(&host,true,Mock::default(),None).await.unwrap()});
        let (mut tx,mut rx)=view.open_bi().await.unwrap();tx.write_all(MAGIC3).await.unwrap();
        assert_eq!(rx.read_to_end(3).await.unwrap(),b"NO!");
        timeout(Duration::from_secs(4),task).await.unwrap().unwrap();
    }
    #[test] fn reject_invalid(){let mut b=packet();b[8]=1;assert!(State::decode(&b).is_err());b=packet();b[2]=1;assert!(State::decode(&b).is_err());assert!(State::decode(&b[..39]).is_err());}
    #[test] fn deduplicate_and_release(){let m=Mock::default();{let mut h=Held::new(m.clone());let s=State::decode(&packet()).unwrap();h.apply(s).unwrap();h.apply(s).unwrap();}assert_eq!(*m.0.lock().unwrap(),vec![(65,true),(65,false)]);}
    #[tokio::test]
    async fn authorization_and_lease(){
        for (enabled,extended) in [(false,false),(true,false),(false,true),(true,true)]{
            let (server,client)=crate::endpoints().unwrap();
            let addr=server.local_addr().unwrap();
            let (host,view)=tokio::join!(async{server.accept().await.unwrap().await.unwrap()},async{client.connect(addr,"localhost").unwrap().await.unwrap()});
            let m=Mock::default();let other=m.clone();
            let host_for_task=host.clone();
            let task=tokio::spawn(async move{receive(&host_for_task,enabled,other,None).await.unwrap()});
            let (mut tx,mut rx)=view.open_bi().await.unwrap();
            tx.write_all(if extended{MAGIC2}else{MAGIC}).await.unwrap();
            let reply=rx.read_to_end(3).await.unwrap();
            if enabled{assert_eq!(reply,b"YES");tx.write_all(&packet()).await.unwrap();}
            else{assert_eq!(reply,b"NO!");}
            timeout(Duration::from_secs(4),task).await.unwrap().unwrap();
            assert_eq!(*m.0.lock().unwrap(),if enabled{vec![(65,true),(65,false)]}else{vec![]});
            view.close(0u32.into(),b"done");
        }
    }
}

//! Shared opt-in CFV2/CFA2 receive scheduling for native mobile viewers.
//! Times are monotonic microseconds, not wall time. Queues hold encoded data only.
use std::collections::{BTreeMap,VecDeque};
pub const MAX_VIDEO:usize=2_048_000;
const MAX_VIDEO_BYTES:usize=8*1024*1024;
const LIMIT:usize=12;
const LATE:i128=80_000;
pub fn video(body:&[u8])->Option<(u64,&[u8])>{
    if body.len()<=12||body.len()>MAX_VIDEO||&body[..4]!=b"CFV2"{return None;}
    let stamp=u64::from_be_bytes(body[4..12].try_into().ok()?);
    if stamp==0||stamp>=1u64<<63{return None;}
    Some((stamp,&body[12..]))
}
// Outer CFA1 datagram magic is removed by the transport. Restore the legacy
// sequence+Opus body only after validating the timestamp envelope.
pub fn audio(body:&[u8])->Option<(u64,Vec<u8>)>{
    if body.len()<=20||body.len()>1000||&body[8..12]!=b"CFA2"||body[..8]==[0;8]{return None;}
    let stamp=u64::from_be_bytes(body[12..20].try_into().ok()?);
    if stamp==0||stamp>=1u64<<63{return None;}
    let mut payload=Vec::with_capacity(body.len()-12);payload.extend_from_slice(&body[..8]);payload.extend_from_slice(&body[20..]);
    Some((stamp,payload))
}
#[derive(Debug)]
struct Clock{
    samples:VecDeque<(u64,i128)>,offset:Option<i128>,delay:i128,last:u64,jitter:i128,tracks:[Option<(u64,u64)>;2],
}
impl Default for Clock{
    fn default()->Self{Self{samples:VecDeque::new(),offset:None,delay:80_000,last:0,jitter:0,tracks:[None,None]}}
}
impl Clock{
    fn observe(&mut self,stamp:u64,now:u64,track:usize){
        if let Some((prior,arrival))=self.tracks[track]{
            if stamp<=prior{return;}
            let deviation=((now as i128-arrival as i128)-(stamp as i128-prior as i128)).abs().min(250_000);
            self.jitter=(95*self.jitter+5*deviation)/100;
        }
        self.tracks[track]=Some((stamp,now));
        self.samples.push_back((now,now as i128-stamp as i128));
        while self.samples.len()>512||self.samples.front().is_some_and(|(at,_)|now.saturating_sub(*at)>5_000_000){self.samples.pop_front();}
        let target=self.samples.iter().map(|(_,offset)|*offset).min().unwrap();
        let dt=now.saturating_sub(self.last).min(1_000_000) as i128;
        let offset=self.offset.get_or_insert(target);let slew=dt/100;
        *offset+=(target-*offset).clamp(-slew,slew);
        let desired=(60_000+4*self.jitter).clamp(60_000,160_000);
        self.delay+=(desired-self.delay).clamp(-dt/50,dt*6/100);
        self.last=now;
    }
    fn due(&self,stamp:u64)->i128{self.offset.map_or(i128::MAX,|o|stamp as i128+o+self.delay)}
}
#[derive(Default)]
struct Queue{
    items:BTreeMap<u64,Vec<u8>>,last:u64,bytes:usize,
}
impl Queue{
    fn remove(&mut self,stamp:u64)->Option<Vec<u8>>{
        let body=self.items.remove(&stamp)?;self.bytes-=body.len();self.last=self.last.max(stamp);Some(body)
    }
    fn push(&mut self,stamp:u64,body:Vec<u8>,budget:usize){
        if stamp<=self.last||self.items.contains_key(&stamp)||body.len()>budget{return;}
        self.bytes+=body.len();self.items.insert(stamp,body);
        while self.items.len()>LIMIT||self.bytes>budget{
            let at=*self.items.first_key_value().unwrap().0;self.remove(at);
        }
    }
    fn pop(&mut self,clock:&Clock,now:u64,latest:bool)->Option<Vec<u8>>{
        let now=now as i128;
        while let Some((&at,_))=self.items.first_key_value(){
            if clock.due(at)>=now-LATE{break;}
            self.remove(at);
        }
        let at=if latest{self.items.keys().copied().take_while(|at|clock.due(*at)<=now).last()?}
            else{let at=*self.items.first_key_value()?.0;if clock.due(at)>now{return None;}at};
        while self.items.first_key_value().is_some_and(|(k,_)|*k<at){
            let old=*self.items.first_key_value().unwrap().0;self.remove(old);
        }
        self.remove(at)
    }
}
#[derive(Default)]
pub struct Playout{clock:Clock,video:Queue,audio:Queue}
impl Playout{
    pub fn push_video(&mut self,stamp:u64,body:&[u8],now:u64){
        self.clock.observe(stamp,now,0);self.video.push(stamp,body.to_vec(),MAX_VIDEO_BYTES);
    }
    pub fn push_audio(&mut self,stamp:u64,body:Vec<u8>,now:u64){
        self.clock.observe(stamp,now,1);self.audio.push(stamp,body,12_000);
    }
    pub fn pop_video(&mut self,now:u64)->Option<Vec<u8>>{self.video.pop(&self.clock,now,true)}
    pub fn pop_audio(&mut self,now:u64)->Option<Vec<u8>>{self.audio.pop(&self.clock,now,false)}
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]fn wire_compatibility(){
        let mut v=b"CFV2".to_vec();v.extend_from_slice(&123u64.to_be_bytes());v.extend_from_slice(b"jpeg");
        assert_eq!(video(&v),Some((123,b"jpeg".as_slice())));v[4]=128;assert!(video(&v).is_none());
        let mut a=1u64.to_be_bytes().to_vec();a.extend_from_slice(b"CFA2");a.extend_from_slice(&123u64.to_be_bytes());a.push(42);
        assert_eq!(audio(&a),Some((123,vec![0,0,0,0,0,0,0,1,42])));a[7]=0;assert!(audio(&a).is_none());
    }
    #[test]fn common_clock_and_latest_video(){
        let mut p=Playout::default();p.push_video(1_000_000,b"a",100_000);p.push_audio(1_000_000,vec![1],100_000);
        assert!(p.pop_video(150_000).is_none());assert!(p.pop_audio(150_000).is_none());
        assert_eq!(p.pop_video(180_000),Some(b"a".to_vec()));assert_eq!(p.pop_audio(180_000),Some(vec![1]));
        p.push_video(1_020_000,b"b",120_000);p.push_video(1_040_000,b"c",140_000);
        assert_eq!(p.pop_video(230_000),Some(b"c".to_vec()));assert!(p.pop_video(230_000).is_none());
    }
    #[test]fn bounded_reorder_late_and_fresh_session(){
        let mut p=Playout::default();for i in 1..=20{p.push_video(i*20_000,&vec![0;1_000_000],i*20_000);}
        assert!(p.video.items.len()<=8);assert!(p.video.bytes<=MAX_VIDEO_BYTES);
        p.push_video(20_000,b"old",400_000);assert!(p.pop_video(1_000_000).is_none());
        let mut q=Playout::default();q.push_audio(100,vec![1],1000);q.push_audio(120,vec![3],1020);q.push_audio(110,vec![2],1030);
        assert_eq!(q.pop_audio(90_000),Some(vec![1]));assert_eq!(q.pop_audio(90_000),Some(vec![2]));assert_eq!(q.pop_audio(90_000),Some(vec![3]));
        let mut reset=Playout::default();reset.push_video(1,b"new",100);assert_eq!(reset.pop_video(80_100),Some(b"new".to_vec()));
    }
}

//! Small, authenticated, best-effort receiver reports over QUIC datagrams.
use bytes::Bytes;
use std::sync::{Arc,Mutex,atomic::{AtomicU64,Ordering}};
use std::time::{Duration,Instant};

const MAGIC:&[u8;4]=b"CFR1";
const SIZE:usize=20;

#[derive(Clone,Copy,Debug,Default,PartialEq,Eq)]
pub struct Report { pub highest:u64, pub delivered:u64 }
impl Report {
    pub fn encode(self)->Bytes {
        let mut b=[0u8;SIZE];
        b[..4].copy_from_slice(MAGIC);
        b[4..12].copy_from_slice(&self.highest.to_be_bytes());
        b[12..20].copy_from_slice(&self.delivered.to_be_bytes());
        Bytes::copy_from_slice(&b)
    }
    pub fn decode(b:&[u8])->Option<Self>{
        if b.len()!=SIZE || &b[..4]!=MAGIC{return None;}
        let r=Self{highest:u64::from_be_bytes(b[4..12].try_into().ok()?),
                   delivered:u64::from_be_bytes(b[12..20].try_into().ok()?)};
        (r.highest>0 && r.delivered>0 && r.delivered<=r.highest).then_some(r)
    }
    pub fn complete(&mut self,id:u64){
        if id>self.highest{
            self.highest=id;
            self.delivered=self.delivered.saturating_add(1);
        }
    }
}

#[derive(Default)]
pub struct Feedback {
    previous:Option<Report>,
    received:Option<(Instant,u64)>,
}
impl Feedback {
    pub fn observe(&mut self,r:Report,sent:u64,now:Instant)->bool{
        if r.highest>sent{return false;}
        if let Some(p)=self.previous{
            if r.highest<=p.highest || r.delivered<p.delivered{return false;}
            let span=r.highest-p.highest;
            let count=r.delivered-p.delivered;
            if count==0 || count>span{return false;}
            // Missing completed frame IDs, not raw network packet loss.
            let pct=((span-count) as u128*100/span as u128) as u64;
            self.received=Some((now,pct));
        }
        self.previous=Some(r);
        true
    }
    pub fn fresh_gap(&self,now:Instant)->Option<u64>{
        self.received.filter(|(t,_)|now.saturating_duration_since(*t)<=Duration::from_secs(5)).map(|(_,p)|p)
    }
}
pub async fn receive(c:quinn::Connection, sent:Arc<AtomicU64>, state:Arc<Mutex<Feedback>>){
    let mut last:Option<Instant>=None;
    while let Ok(d)=c.read_datagram().await{
        if let Some(report)=Report::decode(&d){
            let now=Instant::now();
            if last.is_some_and(|t|now.duration_since(t)<Duration::from_millis(500)){continue;}
            if state.lock().unwrap().observe(report,sent.load(Ordering::Relaxed),now){
                last=Some(now);
            }
        }
    }
}

#[cfg(test)]
mod tests{
    use super::*;
    #[test] fn validated_and_monotonic(){
        let mut f=Feedback::default();let t=Instant::now();
        let a=Report{highest:10,delivered:9};
        assert_eq!(Report::decode(&a.encode()),Some(a));
        assert_eq!(Report::decode(b"CFR1"),None);
        assert!(!f.observe(a,9,t));
        assert!(f.observe(a,10,t));
        assert_eq!(f.fresh_gap(t),None);
        assert!(!f.observe(a,20,t));
        assert!(!f.observe(Report{highest:12,delivered:12},20,t));
        assert!(f.observe(Report{highest:20,delivered:16},20,t));
        assert_eq!(f.fresh_gap(t),Some(30));
        assert_eq!(f.fresh_gap(t+Duration::from_secs(6)),None);
    }
    #[test] fn completion_only_counts_new_ids(){
        let mut r=Report::default();for i in [1,1,3,2,5]{r.complete(i);}
        assert_eq!(r,Report{highest:5,delivered:3});
    }
    #[tokio::test] async fn feedback_crosses_real_quic(){
        let (server,client)=crate::endpoints().unwrap();
        let addr=server.local_addr().unwrap();
        let (host,view)=tokio::join!(async{server.accept().await.unwrap().await.unwrap()},async{client.connect(addr,"localhost").unwrap().await.unwrap()});
        let r=Report{highest:9,delivered:8};
        view.send_datagram(r.encode()).unwrap();
        let d=tokio::time::timeout(Duration::from_secs(2),host.read_datagram()).await.unwrap().unwrap();
        assert_eq!(Report::decode(&d),Some(r));
    }
}

//! Bounded, versioned frame datagrams with legacy XOR parity and interleaved group parity.
//! The caller must deliver authenticated packets and expire incomplete frames.
pub const SHARD: usize = 1000;
pub const MAX_SHARDS: usize = 2048;
pub const MAX_FRAME: usize = SHARD * MAX_SHARDS;
pub const HEADER: usize = 19;
const MAGIC: &[u8; 3] = b"CF1";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PacketError { Size, Header, Conflict, Expired }
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Packet { pub frame: u64, pub total: usize, pub index: usize, pub payload: Vec<u8> }

const GROUP_SIZE:usize=8;
fn count(total: usize) -> usize { total.div_ceil(SHARD) }
fn groups(n:usize)->usize{n.div_ceil(GROUP_SIZE)}
fn parity_groups(n:usize)->usize{if n>GROUP_SIZE{groups(n)}else{0}}
impl Packet {
    fn valid(&self) -> bool {
        self.total > 0 && self.total <= MAX_FRAME && self.index <= count(self.total)+parity_groups(count(self.total)) &&
        self.payload.len() == if self.index >= count(self.total) { SHARD } else { (self.total - self.index * SHARD).min(SHARD) }
    }
    pub fn encode(&self) -> Result<Vec<u8>, PacketError> {
        if !self.valid() { return Err(PacketError::Size); }
        let mut out=Vec::with_capacity(HEADER+self.payload.len());
        out.extend_from_slice(MAGIC);
        out.extend_from_slice(&self.frame.to_be_bytes());
        out.extend_from_slice(&(self.total as u32).to_be_bytes());
        out.extend_from_slice(&(self.index as u16).to_be_bytes());
        out.extend_from_slice(&(self.payload.len() as u16).to_be_bytes());
        out.extend_from_slice(&self.payload);
        Ok(out)
    }
    pub fn decode(data: &[u8]) -> Result<Self, PacketError> {
        if data.len()<HEADER || data.len()>HEADER+SHARD || &data[..3]!=MAGIC { return Err(PacketError::Header); }
        let frame=u64::from_be_bytes(data[3..11].try_into().unwrap());
        let total=u32::from_be_bytes(data[11..15].try_into().unwrap()) as usize;
        let index=u16::from_be_bytes(data[15..17].try_into().unwrap()) as usize;
        let len=u16::from_be_bytes(data[17..19].try_into().unwrap()) as usize;
        if len!=data.len()-HEADER {return Err(PacketError::Size);}
        let p=Self{frame,total,index,payload:data[HEADER..].to_vec()};
        if !p.valid(){return Err(PacketError::Size);}
        Ok(p)
    }
}
pub fn fragment(frame:u64, bytes:&[u8], parity:bool)->Result<Vec<Packet>,PacketError>{
    if bytes.is_empty()||bytes.len()>MAX_FRAME{return Err(PacketError::Size);}
    let mut out=Vec::with_capacity(count(bytes.len())+if parity {1}else{0});
    let mut xor=vec![0;SHARD];
    for (index,chunk) in bytes.chunks(SHARD).enumerate(){
        if parity { for (dst,src) in xor.iter_mut().zip(chunk){*dst^=*src;} }
        out.push(Packet{frame,total:bytes.len(),index,payload:chunk.to_vec()});
    }
    if parity {out.push(Packet{frame,total:bytes.len(),index:count(bytes.len()),payload:xor});}
    Ok(out)
}
/// Keep legacy global parity, and add one XOR shard for each interleaved
/// group of at most eight data shards. Adjacent data packets belong to different
/// groups. Two losses in a single group may remain unrecoverable.
pub fn fragment_resilient(frame:u64,bytes:&[u8])->Result<Vec<Packet>,PacketError>{
    let mut out=fragment(frame,bytes,true)?;
    let n=count(bytes.len());let g=parity_groups(n);
    if g==0{return Ok(out);}
    let mut parity=vec![vec![0u8;SHARD];g];
    for (i,part) in bytes.chunks(SHARD).enumerate(){
        for (a,b) in parity[i%g].iter_mut().zip(part){*a^=*b;}
    }
    for (i,payload) in parity.into_iter().enumerate(){
        out.push(Packet{frame,total:bytes.len(),index:n+1+i,payload});
    }
    Ok(out)
}
struct Pending {
    frame:u64,total:usize,first_ms:u64,parts:Vec<Option<Vec<u8>>>,
    parity:Option<Vec<u8>>,group_parity:Vec<Option<Vec<u8>>>,
    missing:usize,group_missing:Vec<usize>
}
impl Pending{
    fn new(frame:u64,total:usize,first_ms:u64)->Self{
        let n=count(total);let g=groups(n);
        let mut missing=vec![0;g];
        for i in 0..n{missing[i%g]+=1;}
        Self{frame,total,first_ms,parts:vec![None;n],parity:None,
            group_parity:vec![None;parity_groups(n)],missing:n,group_missing:missing}
    }
    fn store(&mut self,i:usize,data:Vec<u8>){
        let g=i%self.group_missing.len();
        self.parts[i]=Some(data);self.missing-=1;self.group_missing[g]-=1;
    }
    fn repair_group(&mut self,g:usize){
        if self.group_missing[g]!=1{return;}
        let Some(parity)=self.group_parity.get(g).and_then(|v|v.as_ref())else{return;};
        let mut restored=parity.clone();
        let mut missing=None;
        for i in (g..self.parts.len()).step_by(self.group_missing.len()){
            match &self.parts[i]{
                Some(part)=>for (a,b) in restored.iter_mut().zip(part){*a^=*b;},
                None=>missing=Some(i),
            }
        }
        if let Some(i)=missing{
            restored.truncate((self.total-i*SHARD).min(SHARD));self.store(i,restored);
        }
    }
    fn repair_global(&mut self){
        if self.missing!=1{return;}
        let Some(parity)=&self.parity else{return;};
        let mut restored=parity.clone();
        let mut missing=None;
        for (i,part) in self.parts.iter().enumerate(){
            match part{
                Some(part)=>for (a,b) in restored.iter_mut().zip(part){*a^=*b;},
                None=>missing=Some(i),
            }
        }
        if let Some(i)=missing{
            restored.truncate((self.total-i*SHARD).min(SHARD));self.store(i,restored);
        }
    }
}
/// Holds one frame only; newer frames supersede incomplete older frames.
pub struct Assembler{pending:Option<Pending>,retired:Option<u64>,deadline_ms:u64}
impl Assembler{
    pub fn new(deadline_ms:u64)->Self{Self{pending:None,retired:None,deadline_ms:deadline_ms.max(1)}}
    pub fn expire(&mut self,now_ms:u64){
        if self.pending.as_ref().is_some_and(|p|now_ms.saturating_sub(p.first_ms)>=self.deadline_ms){
            self.retired=self.pending.take().map(|p|p.frame);
        }
    }
    pub fn push(&mut self,packet:Packet,now_ms:u64)->Result<Option<Vec<u8>>,PacketError>{
        if !packet.valid(){return Err(PacketError::Size);}
        self.expire(now_ms);
        if self.retired.is_some_and(|f|packet.frame<=f){return Err(PacketError::Expired);}
        if let Some(p)=&self.pending{
            if packet.frame<p.frame{return Err(PacketError::Expired);}
            if packet.frame>p.frame{self.retired=Some(p.frame);self.pending=None;}
        }
        let p=self.pending.get_or_insert_with(||Pending::new(packet.frame,packet.total,now_ms));
        if p.total!=packet.total{return Err(PacketError::Conflict);}
        let n=p.parts.len();
        if packet.index<n{
            if let Some(old)=&p.parts[packet.index]{
                if *old!=packet.payload{return Err(PacketError::Conflict);}
            }else{
                let g=packet.index%p.group_missing.len();
                p.store(packet.index,packet.payload);
                p.repair_group(g);
            }
        }else if packet.index==n{
            if let Some(old)=&p.parity{
                if *old!=packet.payload{return Err(PacketError::Conflict);}
            }else{p.parity=Some(packet.payload);}
        }else{
            let g=packet.index-n-1;
            let slot=&mut p.group_parity[g];
            if let Some(old)=slot{
                if *old!=packet.payload{return Err(PacketError::Conflict);}
            }else{*slot=Some(packet.payload);}
            p.repair_group(g);
        }
        p.repair_global();
        if p.missing!=0{return Ok(None);}
        let p=self.pending.take().unwrap();self.retired=Some(p.frame);
        let mut data=Vec::with_capacity(p.total);
        for part in p.parts.into_iter().flatten(){data.extend(part);}
        Ok(Some(data))
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    fn data()->Vec<u8>{(0..2457).map(|i|(i%251) as u8).collect()}
    #[test] fn wire_roundtrip(){for p in fragment(9,&data(),true).unwrap(){assert_eq!(Packet::decode(&p.encode().unwrap()).unwrap(),p);}}
    #[test] fn one_loss_every_position(){let d=data();let packets=fragment(1,&d,true).unwrap();for lost in 0..3{let mut a=Assembler::new(50);let mut result=None;for (i,p) in packets.iter().enumerate().rev(){if i!=lost{if let Ok(Some(v))=a.push(p.clone(),1){result=Some(v);}}}assert_eq!(result,Some(d.clone()));}}
    #[test] fn two_losses_no_fake_frame(){let mut a=Assembler::new(50);let p=fragment(1,&data(),true).unwrap();assert_eq!(a.push(p[0].clone(),0),Ok(None));assert_eq!(a.push(p[3].clone(),1),Ok(None));}
    #[test] fn stale_and_expired(){let mut a=Assembler::new(20);let p=fragment(1,&data(),false).unwrap();a.push(p[0].clone(),0).unwrap();assert_eq!(a.push(p[1].clone(),20),Err(PacketError::Expired));}
    #[test] fn new_frame_supersedes(){let mut a=Assembler::new(50);let p=fragment(1,&data(),false).unwrap();a.push(p[0].clone(),0).unwrap();let next=fragment(2,b"next",false).unwrap();assert_eq!(a.push(next[0].clone(),1),Ok(Some(b"next".to_vec())));assert_eq!(a.push(p[1].clone(),2),Err(PacketError::Expired));}
    #[test] fn malformed(){assert!(Packet::decode(b"bad").is_err());assert!(fragment(1,&[],true).is_err());assert!(fragment(1,&vec![0;MAX_FRAME+1],false).is_err());let mut w=fragment(1,b"data",false).unwrap()[0].encode().unwrap();w[17]=255;assert!(Packet::decode(&w).is_err());}
    #[test] fn large_frame_survives_single_erasure(){
        let d:Vec<u8>=(0..(SHARD*1500+321)).map(|i|(i%239) as u8).collect();
        let packets=fragment(77,&d,true).unwrap();
        let mut a=Assembler::new(5000);let mut result=None;
        for (i,p) in packets.into_iter().enumerate(){if i!=500{if let Some(v)=a.push(p,1).unwrap(){result=Some(v);}}}
        assert_eq!(result,Some(d));
    }
    fn simulate(d:&[u8],lost:&[usize],reverse:bool)->Option<Vec<u8>>{
        let mut packets=fragment_resilient(1,d).unwrap();
        if reverse{packets.reverse();}
        let mut a=Assembler::new(100);
        for packet in packets{
            if lost.contains(&packet.index){continue;}
            let p=Packet::decode(&packet.encode().unwrap()).unwrap();
            match a.push(p,1){Ok(Some(v))=>return Some(v),Ok(None)=>{},Err(e)=>panic!("{e:?}")}
        }
        None
    }
    #[test] fn recover_burst_in_distinct_groups(){
        let d:Vec<u8>=(0..31_419).map(|i|(i%239) as u8).collect();
        for start in 0..29{for reverse in [true,false]{
            assert_eq!(simulate(&d,&[start,start+1,start+2,start+3],reverse),Some(d.clone()));
        }}
    }
    #[test] fn group_collision_fails_closed(){
        let d=vec![37;32_000];
        assert_eq!(simulate(&d,&[0,4],false),None);
    }
    #[test] fn global_parity_recovers_when_one_group_parity_lost(){
        let d:Vec<u8>=(0..32_000).map(|i|(i%239) as u8).collect();
        assert_eq!(simulate(&d,&[0,1,33],false),Some(d));
    }
    #[test] fn group_overhead_bounded(){
        let d=vec![17;32_000];
        let packets=fragment_resilient(2,&d).unwrap();
        assert_eq!(packets.len(),37);
        assert!(packets.iter().all(|p|p.encode().unwrap().len()<=HEADER+SHARD));
        let mut invalid=packets.last().unwrap().clone();invalid.index+=1;
        assert_eq!(invalid.encode(),Err(PacketError::Size));
    }
    #[test] fn conflicting_duplicate(){let mut a=Assembler::new(50);let p=fragment(1,&data(),false).unwrap();a.push(p[0].clone(),0).unwrap();let mut q=p[0].clone();q.payload[0]^=1;assert_eq!(a.push(q,1),Err(PacketError::Conflict));}
}

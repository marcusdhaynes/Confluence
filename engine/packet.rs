//! Bounded, versioned frame datagrams with single-erasure XOR parity.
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

fn count(total: usize) -> usize { total.div_ceil(SHARD) }
impl Packet {
    fn valid(&self) -> bool {
        self.total > 0 && self.total <= MAX_FRAME && self.index <= count(self.total) &&
        self.payload.len() == if self.index == count(self.total) { SHARD } else { (self.total - self.index * SHARD).min(SHARD) }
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
struct Pending { frame:u64,total:usize,first_ms:u64,parts:Vec<Option<Vec<u8>>>,parity:Option<Vec<u8>> }
/// Holds one frame only. Newer frames supersede older incomplete frames.
/// For independently decodable units only; inter-frame decoder recovery is a separate layer.
pub struct Assembler { pending:Option<Pending>, retired:Option<u64>, deadline_ms:u64 }
impl Assembler {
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
        if let Some(p)=&self.pending {
            if packet.frame<p.frame{return Err(PacketError::Expired);}
            if packet.frame>p.frame{self.retired=Some(p.frame);self.pending=None;}
        }
        let p=self.pending.get_or_insert_with(||Pending{frame:packet.frame,total:packet.total,first_ms:now_ms,parts:vec![None;count(packet.total)],parity:None});
        if p.total!=packet.total{return Err(PacketError::Conflict);}
        let slot=if packet.index==p.parts.len(){&mut p.parity}else{&mut p.parts[packet.index]};
        if let Some(old)=slot {if *old!=packet.payload{return Err(PacketError::Conflict);}}
        else {*slot=Some(packet.payload);}
        let missing:Vec<usize>=p.parts.iter().enumerate().filter_map(|(i,v)|v.is_none().then_some(i)).collect();
        if missing.len()==1 {
            if let Some(parity)=&p.parity{
                let i=missing[0];let mut restored=parity.clone();
                for part in p.parts.iter().flatten(){for (a,b) in restored.iter_mut().zip(part){*a^=*b;}}
                restored.truncate((p.total-i*SHARD).min(SHARD));
                p.parts[i]=Some(restored);
            }else{return Ok(None);}
        }else if !missing.is_empty(){return Ok(None);}
        let p=self.pending.take().unwrap();
        self.retired=Some(p.frame);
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
    #[test] fn conflicting_duplicate(){let mut a=Assembler::new(50);let p=fragment(1,&data(),false).unwrap();a.push(p[0].clone(),0).unwrap();let mut q=p[0].clone();q.payload[0]^=1;assert_eq!(a.push(q,1),Err(PacketError::Conflict));}
}

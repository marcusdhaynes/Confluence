//! One independently sequenced 20 ms Opus packet per QUIC datagram.
use anyhow::{ensure,Result};
use bytes::Bytes;
pub const FLAG:u32=0x80000000;
pub const MAX_BODY:usize=1000;
const MAGIC:&[u8;4]=b"CFA1";
pub fn valid(body:&[u8])->bool{
    body.len()>8&&body.len()<=MAX_BODY&&body[..8]!=[0;8]
}
pub fn encode(body:&[u8])->Result<Bytes>{
    ensure!(valid(body),"invalid audio packet");
    let mut b=Vec::with_capacity(body.len()+4);b.extend_from_slice(MAGIC);b.extend_from_slice(body);
    Ok(Bytes::from(b))
}
pub fn decode(wire:&[u8])->Option<&[u8]>{
    if wire.starts_with(MAGIC)&&valid(&wire[4..]){Some(&wire[4..])}else{None}
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test] fn bounds_and_distinct_wire(){
        let mut b=vec![0u8;9];b[7]=1;b[8]=9;
        assert_eq!(decode(&encode(&b).unwrap()),Some(b.as_slice()));
        assert!(decode(b"CF1").is_none());assert!(encode(&b[..8]).is_err());
        b[7]=0;assert!(encode(&b).is_err());b[7]=1;b.resize(1001,0);assert!(encode(&b).is_err());
    }
}

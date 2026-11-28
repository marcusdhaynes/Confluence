//! CFR2 authenticated, single-session viewer adapter, compatible with native/relay.py.
use anyhow::{ensure,Result};
use ring::hmac;
use std::{net::SocketAddr,time::Duration};
use tokio::{net::UdpSocket,task::JoinHandle};
const MAX_INNER:usize=1472;
const MAX_WIRE:usize=13+MAX_INNER+32;
const ROLE:u8=2;
fn key(raw:&str)->Result<hmac::Key>{
    ensure!(raw.len()==64&&raw.bytes().all(|b|b.is_ascii_hexdigit()),"Invalid relay key");
    let mut k=[0u8;32];
    for (i,v) in k.iter_mut().enumerate(){*v=u8::from_str_radix(&raw[i*2..i*2+2],16)?;}
    Ok(hmac::Key::new(hmac::HMAC_SHA256,&k))
}
fn encode(key:&hmac::Key,seq:u64,body:&[u8],down:bool)->Vec<u8>{
    let mut data=Vec::with_capacity(1+MAX_WIRE);
    data.push(if down{b'D'}else{b'U'});data.extend_from_slice(b"CFR2");data.push(ROLE);
    data.extend_from_slice(&seq.to_be_bytes());data.extend_from_slice(body);
    let mac=hmac::sign(key,&data);data.extend_from_slice(mac.as_ref());data.remove(0);data
}
fn decode<'a>(key:&hmac::Key,wire:&'a[u8],down:bool)->Option<(u64,&'a[u8])>{
    if !(45..=MAX_WIRE).contains(&wire.len())||&wire[..4]!=b"CFR2"||wire[4]!=ROLE{return None;}
    let seq=u64::from_be_bytes(wire[5..13].try_into().ok()?);if seq==0{return None;}
    let end=wire.len()-32;
    let mut data=Vec::with_capacity(end+1);data.push(if down{b'D'}else{b'U'});data.extend_from_slice(&wire[..end]);
    hmac::verify(key,&data,&wire[end..]).ok()?;Some((seq,&wire[13..end]))
}
#[derive(Default)]
struct Replay{high:u64,bits:u128}
impl Replay{
    fn admit(&mut self,seq:u64)->bool{
        if seq==0{return false;}
        if seq>self.high{
            let shift=seq-self.high;self.bits=if shift>=128{1}else{(self.bits<<shift)|1};self.high=seq;return true;
        }
        let delta=self.high-seq;
        if delta>=128||self.bits&(1u128<<delta)!=0{return false;}
        self.bits|=1u128<<delta;true
    }
}
pub struct Adapter{pub address:SocketAddr,task:JoinHandle<()>}
impl Drop for Adapter{fn drop(&mut self){self.task.abort();}}
impl Adapter{
    pub async fn start(remote:SocketAddr,secret:&str,peer:SocketAddr)->Result<Self>{
        ensure!(remote.is_ipv4()&&remote.port()!=0&&!remote.ip().is_unspecified()&&!remote.ip().is_multicast(),"Invalid relay IPv4 endpoint");
        ensure!(peer.ip().is_loopback()&&peer.port()!=0,"Invalid local QUIC peer");
        let key=key(secret)?;
        let inside=UdpSocket::bind("127.0.0.1:0").await?;
        let outside=UdpSocket::bind("0.0.0.0:0").await?;outside.connect(remote).await?;
        let address=inside.local_addr()?;
        let task=tokio::spawn(async move{
            let mut seq=0u64;let mut replay=Replay::default();
            let mut beat=tokio::time::interval(Duration::from_secs(2));
            beat.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
            let mut local=[0u8;MAX_INNER+1];let mut remote=[0u8;MAX_WIRE+1];
            loop{
                tokio::select!{
                    _=beat.tick()=>{seq=seq.saturating_add(1);let _=outside.send(&encode(&key,seq,&[],false)).await;}
                    r=inside.recv_from(&mut local)=>if let Ok((n,source))=r{
                        if source==peer&&n>0&&n<=MAX_INNER{
                            seq=seq.saturating_add(1);let _=outside.send(&encode(&key,seq,&local[..n],false)).await;
                        }
                    },
                    r=outside.recv(&mut remote)=>if let Ok(n)=r{
                        if let Some((number,body))=decode(&key,&remote[..n],true){
                            if replay.admit(number)&&!body.is_empty(){let _=inside.send_to(body,peer).await;}
                        }
                    }
                }
                if seq==u64::MAX{break;}
            }
        });
        Ok(Self{address,task})
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]fn authenticated_direction_and_replay(){
        let k=key(&"ab".repeat(32)).unwrap();let w=encode(&k,7,b"quic",true);
        assert_eq!(decode(&k,&w,true),Some((7,b"quic".as_slice())));
        assert!(decode(&k,&w,false).is_none());
        let mut bad=w;bad[13]^=1;assert!(decode(&k,&bad,true).is_none());
        let mut replay=Replay::default();assert!(replay.admit(10));assert!(replay.admit(8));assert!(!replay.admit(8));assert!(replay.admit(200));assert!(!replay.admit(10));
    }
}

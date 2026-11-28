//! Versioned controller snapshots, independent expiry and optional virtual device.
use anyhow::{ensure,Result};
use std::time::{Duration,Instant};
pub const MASK:u16=0xf3ff;
pub const LEASE:Duration=Duration::from_millis(500);

#[repr(C)]
#[derive(Clone,Copy,Debug,Default,PartialEq,Eq)]
pub struct Report {
    pub buttons:u16,pub left_trigger:u8,pub right_trigger:u8,
    pub lx:i16,pub ly:i16,pub rx:i16,pub ry:i16,
}
impl Report {
    pub fn decode(b:&[u8])->Result<Self>{
        ensure!(b.len()==40&&b[0]==3&&b[1..4]==[0;3]&&b[16..].iter().all(|x|*x==0),"invalid controller report");
        let buttons=u16::from_be_bytes([b[4],b[5]]);
        ensure!(buttons&!MASK==0,"unsupported controller buttons");
        let axis=|i:usize|i16::from_be_bytes([b[i],b[i+1]]);
        Ok(Self{buttons,left_trigger:b[6],right_trigger:b[7],lx:axis(8),ly:axis(10),rx:axis(12),ry:axis(14)})
    }
}
pub trait Sink:Send{fn update(&mut self,r:Report)->Result<()>;}
pub struct Lease{sink:Box<dyn Sink>,last:Option<Instant>,state:Report}
impl Lease{
    pub fn new(sink:Box<dyn Sink>)->Self{Self{sink,last:None,state:Report::default()}}
    pub fn apply(&mut self,r:Report,now:Instant)->Result<()>{
        if r!=self.state{self.sink.update(r)?;self.state=r;}
        self.last=Some(now);Ok(())
    }
    pub fn expire(&mut self,now:Instant)->Result<()>{
        if self.last.is_some_and(|t|now.saturating_duration_since(t)>=LEASE){
            self.sink.update(Report::default())?;self.state=Report::default();self.last=None;
        }
        Ok(())
    }
}
impl Drop for Lease{fn drop(&mut self){let _=self.sink.update(Report::default());}}

#[cfg(not(windows))]
pub fn open(_path:&str)->Result<Box<dyn Sink>>{anyhow::bail!("virtual gamepad supported only on Windows")}
#[cfg(windows)]
pub fn open(path:&str)->Result<Box<dyn Sink>>{Ok(Box::new(win::Device::open(path)?))}

#[cfg(windows)]
mod win{
    use super::*;
    use libloading::os::windows::Library;
    use std::{ffi::c_void,path::Path,ptr};
    type Handle=*mut c_void;
    type Alloc=unsafe extern "C" fn()->Handle;
    type Free=unsafe extern "C" fn(Handle);
    type Connect=unsafe extern "C" fn(Handle)->u32;
    type Pair=unsafe extern "C" fn(Handle,Handle)->u32;
    type Update=unsafe extern "C" fn(Handle,Handle,Report)->u32;
    const OK:u32=0x20000000;
    pub struct Device{
        _lib:Library,client:Handle,target:Handle,connected:bool,added:bool,
        free:Free,disconnect:Free,target_free:Free,remove:Pair,update:Update,
    }
    // Exclusive ownership; no callbacks are registered and calls are serialized by the input task.
    unsafe impl Send for Device{}
    impl Device{
        pub fn open(path:&str)->Result<Self>{
            ensure!(Path::new(path).is_absolute(),"gamepad DLL must use an explicit absolute path");
            let path=std::fs::canonicalize(path)?;
            // Restrict dependency search to this trusted DLL directory and System32.
            let lib=unsafe{Library::load_with_flags(path,0x00000100|0x00000800)?};
            unsafe{
                let alloc=*lib.get::<Alloc>(b"vigem_alloc\0")?;
                let connect=*lib.get::<Connect>(b"vigem_connect\0")?;
                let free=*lib.get::<Free>(b"vigem_free\0")?;
                let disconnect=*lib.get::<Free>(b"vigem_disconnect\0")?;
                let target_alloc=*lib.get::<Alloc>(b"vigem_target_x360_alloc\0")?;
                let target_free=*lib.get::<Free>(b"vigem_target_free\0")?;
                let add=*lib.get::<Pair>(b"vigem_target_add\0")?;
                let remove=*lib.get::<Pair>(b"vigem_target_remove\0")?;
                let update=*lib.get::<Update>(b"vigem_target_x360_update\0")?;
                let mut d=Self{_lib:lib,client:ptr::null_mut(),target:ptr::null_mut(),connected:false,added:false,free,disconnect,target_free,remove,update};
                d.client=alloc();ensure!(!d.client.is_null(),"virtual controller allocation failed");
                ensure!(connect(d.client)==OK,"virtual controller driver unavailable");
                d.connected=true;d.target=target_alloc();
                ensure!(!d.target.is_null(),"virtual target allocation failed");
                ensure!(add(d.client,d.target)==OK,"virtual controller creation failed");
                d.added=true;d.update(Report::default())?;Ok(d)
            }
        }
    }
    impl Sink for Device{
        fn update(&mut self,r:Report)->Result<()>{
            ensure!(unsafe{(self.update)(self.client,self.target,r)}==OK,"virtual controller update failed");
            Ok(())
        }
    }
    impl Drop for Device{
        fn drop(&mut self){unsafe{
            if self.added{let _=(self.update)(self.client,self.target,Report::default());let _=(self.remove)(self.client,self.target);}
            if !self.target.is_null(){(self.target_free)(self.target);}
            if self.connected{(self.disconnect)(self.client);}
            if !self.client.is_null(){(self.free)(self.client);}
        }}
    }
}

#[cfg(test)]
mod tests{
    use super::*;
    use std::sync::{Arc,Mutex};
    #[derive(Clone,Default)]
    struct Mock(Arc<Mutex<Vec<Report>>>);
    impl Sink for Mock{fn update(&mut self,r:Report)->Result<()>{self.0.lock().unwrap().push(r);Ok(())}}
    #[test] fn wire_extremes_and_reserved_fields(){
        let mut b=[0u8;40];b[0]=3;b[4..6].copy_from_slice(&0x1000u16.to_be_bytes());
        b[6]=255;b[8..10].copy_from_slice(&i16::MIN.to_be_bytes());b[14..16].copy_from_slice(&i16::MAX.to_be_bytes());
        let r=Report::decode(&b).unwrap();assert_eq!(r.lx,i16::MIN);assert_eq!(r.ry,i16::MAX);assert_eq!(r.left_trigger,255);
        b[39]=1;assert!(Report::decode(&b).is_err());b[39]=0;b[4]=4;assert!(Report::decode(&b).is_err());
        assert!(Report::decode(&b[..39]).is_err());assert_eq!(std::mem::size_of::<Report>(),12);
    }
    #[test] fn lease_expires_and_drop_neutralizes(){
        let m=Mock::default();let t=Instant::now();let active=Report{buttons:0x1000,..Report::default()};
        {let mut l=Lease::new(Box::new(m.clone()));l.apply(active,t).unwrap();l.apply(active,t).unwrap();
         l.expire(t+LEASE).unwrap();l.apply(active,t+LEASE).unwrap();}
        assert_eq!(*m.0.lock().unwrap(),vec![active,Report::default(),active,Report::default()]);
    }
}

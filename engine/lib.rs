//! Deterministic network adaptation policy. Not yet connected to native transport.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Profile { pub kbps: u32, pub height: u16, pub fps: u16 }
pub const PROFILES: [Profile; 7] = [
 Profile{kbps:500,height:360,fps:15}, Profile{kbps:1000,height:480,fps:30},
 Profile{kbps:2500,height:720,fps:30}, Profile{kbps:5000,height:720,fps:60},
 Profile{kbps:10000,height:1080,fps:60}, Profile{kbps:25000,height:1440,fps:120},
 Profile{kbps:60000,height:2160,fps:120},
];
#[derive(Clone, Copy, Debug)]
pub struct Sample { pub available_kbps: Option<u32>, pub loss_percent: f32, pub jitter_ms: f32, pub rtt_ms: f32 }
pub struct Controller { level: usize, cap: usize, healthy: u8 }
impl Controller {
 pub fn new(cap: usize) -> Self { let cap=cap.min(PROFILES.len()-1); Self{level:cap.min(3),cap,healthy:0} }
 pub fn profile(&self)->Profile { PROFILES[self.level] }
 pub fn update(&mut self,s:Sample)->Profile {
  if !s.loss_percent.is_finite() || !s.jitter_ms.is_finite() || !s.rtt_ms.is_finite() || s.loss_percent<0.0 || s.jitter_ms<0.0 || s.rtt_ms<0.0 { self.healthy=0; return self.profile(); }
  let budget=s.available_kbps.map(|v| (v as u64*80/100) as u32);
  let constrained=budget.is_some_and(|v| v<self.profile().kbps);
  if s.loss_percent>=3.0 || s.jitter_ms>=35.0 || s.rtt_ms>=250.0 || constrained {
   self.level=self.level.saturating_sub(1);
   if let Some(b)=budget { while self.level>0 && self.profile().kbps>b {self.level-=1;} }
   self.healthy=0;
  } else if s.loss_percent<0.5 && s.jitter_ms<12.0 && s.rtt_ms<150.0 && self.level<self.cap && budget.is_some_and(|v| v>=PROFILES[self.level+1].kbps) {
   self.healthy=self.healthy.saturating_add(1);
   if self.healthy>=8 { self.level+=1; self.healthy=0; }
  } else {self.healthy=0;}
  self.profile()
 }
}
#[cfg(test)]
mod tests {
 use super::*;
 fn sample(b:u32,l:f32)->Sample {Sample{available_kbps:Some(b),loss_percent:l,jitter_ms:5.0,rtt_ms:30.0}}
 #[test] fn collapse_fast(){let mut c=Controller::new(6); assert_eq!(c.update(sample(900,9.0)).kbps,500);}
 #[test] fn recover_slowly(){let mut c=Controller::new(6);c.update(sample(900,9.0));for _ in 0..7{assert_eq!(c.update(sample(100000,0.0)).kbps,500);}assert_eq!(c.update(sample(100000,0.0)).kbps,1000);}
 #[test] fn cap_respected(){let mut c=Controller::new(1);for _ in 0..40 {c.update(sample(100000,0.0));}assert_eq!(c.profile().kbps,1000);}
 #[test] fn unknown_bandwidth_does_not_upshift(){let mut c=Controller::new(6);for _ in 0..40 {c.update(Sample{available_kbps:None,loss_percent:0.0,jitter_ms:1.0,rtt_ms:20.0});}assert_eq!(c.profile().kbps,5000);}
 #[test] fn invalid_sample_does_not_change_level(){let mut c=Controller::new(6);assert_eq!(c.update(sample(0,f32::NAN)).kbps,5000);}
}


pub mod packet;

pub mod mobile_sync;

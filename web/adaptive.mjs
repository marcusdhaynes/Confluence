export const profiles=Object.freeze([500,1000,2500,5000,10000,25000,60000].map((kbps,i)=>Object.freeze({kbps,height:[360,480,720,720,1080,1440,2160][i],fps:[24,30,30,60,60,120,120][i]})));
const valid=v=>Number.isFinite(v)&&v>=0;
export class Adaptive {
 constructor(cap=4){this.cap=Math.max(0,Math.min(6,Number.isInteger(cap)?cap:4));this.level=Math.min(3,this.cap);this.good=0;this.bad=0;this.probe=false;this.probeAge=0;this.cooldown=0;}
 get profile(){return profiles[this.level];}
 update({availableKbps,loss,jitter,rtt}){
  const budget=valid(availableKbps)?availableKbps*.8:null;
  const severe=loss>=5||rtt>=350||(jitter>=100&&(loss>=1||rtt>=150));
  const pressure=loss>=3||rtt>=250||(jitter>=35&&(loss>=1||rtt>=150));
  const healthy=[loss,jitter,rtt].every(valid)&&loss<.5&&rtt<150&&jitter<45;
  this.bad=pressure?this.bad+1:0;
  if(this.cooldown>0)this.cooldown--;
  // Do not repeatedly downshift on jitter alone: delayed RTCP estimates can
  // outlive a congestion episode. The capacity ceiling remains immediate.
  if(severe||this.bad>=2||(budget!==null&&budget<this.profile.kbps)){
   const wasProbe=this.probe;this.level=Math.max(0,this.level-1);
   while(this.level>0&&budget!==null&&this.profile.kbps>budget)this.level--;
   this.good=0;this.bad=0;this.probe=false;this.probeAge=0;
   if(wasProbe)this.cooldown=8;
  }else if(healthy&&this.level<this.cap&&budget!==null&&!this.cooldown&&budget>=profiles[this.level+1].kbps*1.15){
   if(++this.good>=4){this.level++;this.good=0;this.probe=true;this.probeAge=0;}
  }else this.good=0;
  if(this.probe&&++this.probeAge>=4)this.probe=false;
  // On a severely impaired link prioritize delivery over the 24 fps floor.
  if(this.level===0&&(severe||(budget!==null&&budget<350)))return {...this.profile,fps:15};
  return this.profile;
 }
}

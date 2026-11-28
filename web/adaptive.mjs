export const profiles=Object.freeze([500,1000,2500,5000,10000,25000,60000].map((kbps,i)=>Object.freeze({kbps,height:[360,480,720,720,1080,1440,2160][i],fps:[15,30,30,60,60,120,120][i]})));
export class Adaptive {
 constructor(cap=4){this.cap=Math.max(0,Math.min(6,Number.isInteger(cap)?cap:4));this.level=Math.min(3,this.cap);this.good=0;}
 get profile(){return profiles[this.level];}
 update({availableKbps,loss,jitter,rtt}){
  if(![loss,jitter,rtt].every(v=>Number.isFinite(v)&&v>=0)){this.good=0;return this.profile;}
  const budget=Number.isFinite(availableKbps)&&availableKbps>=0?availableKbps*.8:null;
  if(loss>=3||jitter>=35||rtt>=250||(budget!==null&&budget<this.profile.kbps)){
   this.level=Math.max(0,this.level-1);while(this.level>0&&budget!==null&&this.profile.kbps>budget)this.level--;this.good=0;
  }else if(loss<.5&&jitter<12&&rtt<150&&this.level<this.cap&&budget!==null&&budget>=profiles[this.level+1].kbps){
   if(++this.good>=8){this.level++;this.good=0;}
  }else this.good=0;
  return this.profile;
 }
}

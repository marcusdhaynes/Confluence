// Receiver-side WebRTC screen playout. Optional browser API, no forced audio delay.
const finite=v=>Number.isFinite(v)&&v>=0;
function delta(a,b,k){return finite(a?.[k])&&finite(b?.[k])&&a[k]>=b[k]?a[k]-b[k]:undefined;}
export function playoutMetrics(current,previous){
 if(!current||!previous||current.id!==previous.id)return {};
 const frames=delta(current,previous,'framesDecoded'),dropped=delta(current,previous,'framesDropped'),emitted=delta(current,previous,'jitterBufferEmittedCount'),delay=delta(current,previous,'jitterBufferDelay'),decode=delta(current,previous,'totalDecodeTime'),freezes=delta(current,previous,'freezeCount');
 const seconds=(current.timestamp-previous.timestamp)/1000;
 return {fps:finite(frames)&&seconds>0?frames/seconds:undefined,dropPct:finite(frames)&&finite(dropped)&&frames+dropped>0?100*dropped/(frames+dropped):undefined,bufferMs:emitted>0&&finite(delay)?1000*delay/emitted:undefined,decodeMs:frames>0&&finite(decode)?1000*decode/frames:undefined,freezes};
}
export class ScreenPlayout{
 constructor(){this.target=60;this.good=0;}
 update({jitterMs,loss,freezes,dropPct,rttMs}={}){
  const complete=[jitterMs,loss,freezes].every(finite);
  const severe=(finite(freezes)&&freezes>0)||(finite(loss)&&loss>=3)||(finite(jitterMs)&&jitterMs>=80);
  const demand=Math.min(160,Math.max(severe?100:20,finite(jitterMs)?Math.ceil(jitterMs*2/10)*10:20,finite(loss)&&loss>=1?60:20));
  if(demand>this.target){this.target=demand;this.good=0;}
  else if(complete&&loss<.5&&freezes===0&&(!finite(dropPct)||dropPct<2)&&(!finite(rttMs)||rttMs<150)&&demand<this.target){
   // Even with residual moderate jitter, shed obsolete buffer progressively.
   if(++this.good>=3){this.target=Math.max(demand,this.target-20);this.good=0;}
  }else this.good=0;
  return this.target;
 }
}
export function applyPlayout(receiver,target){
 if(!receiver||!Number.isFinite(target)||!('jitterBufferTarget' in receiver))return false;
 try{if(receiver.jitterBufferTarget!==target)receiver.jitterBufferTarget=target;return true;}catch{return false;}
}

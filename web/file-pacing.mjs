// Conservative application-level bulk pacing. WebRTC still owns congestion control.
export const FILE_CHUNK=16*1024, FILE_QUEUE_LIMIT=64*1024;
export const FILE_STALL_MS=30000;
export function fileRate({availableKbps,mediaKbps=0,rtt,loss,jitter}={}){
 const capacity=Number.isFinite(availableKbps)&&availableKbps>=0?availableKbps:null;
 const media=Number.isFinite(mediaKbps)?Math.max(0,mediaKbps):0;
 if((Number.isFinite(loss)&&loss>=5)||(Number.isFinite(rtt)&&rtt>=350)||(Number.isFinite(jitter)&&jitter>=60))return 0;
 const rate=capacity===null?512:Math.max(0,Math.min(8000,capacity*.25,capacity*.8-media));
 return Math.floor(rate*((loss>=2||rtt>=200||jitter>=30)?.25:1));
}
export class FilePacer{
 constructor(now=0){this.last=now;this.tokens=FILE_CHUNK;this.rate=512;this.measuredAt=null;}
 update(metrics,now){this.refill(now);this.rate=fileRate(metrics);this.measuredAt=now;if(this.rate===0)this.tokens=0;}
 refill(now){const elapsed=Math.max(0,Math.min(1000,now-this.last));const rate=this.measuredAt!==null&&now-this.measuredAt>3500?Math.min(this.rate,512):this.rate;this.tokens=Math.min(FILE_CHUNK,this.tokens+elapsed*rate/8);this.last=now;}
 take(bytes,now,buffered=0){this.refill(now);if(this.rate===0||bytes>this.tokens||buffered+bytes>FILE_QUEUE_LIMIT)return false;this.tokens-=bytes;return true;}
}

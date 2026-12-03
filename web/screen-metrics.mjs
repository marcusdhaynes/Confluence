// Use screen-specific RTP reports, never the first arbitrary video stream.
const isVideo=r=>(r.kind||r.mediaType)==='video';
export function screenReport(report,direction,trackId,mid){
 const entries=[...report.values()];
 const type=direction==='send'?'outbound-rtp':'inbound-rtp';
 const candidates=entries.filter(r=>r.type===type&&isVideo(r));
 const matched=candidates.find(r=>mid!=null&&r.mid===mid)||candidates.find(r=>trackId&&r.trackIdentifier===trackId)||candidates.find(r=>trackId&&report.get(r.mediaSourceId)?.trackIdentifier===trackId);
 // Ambiguous reports must not substitute webcam statistics.
 const stream=matched||null;
 const remote=direction==='send'&&stream?(report.get(stream.remoteId)||entries.find(r=>r.type==='remote-inbound-rtp'&&r.localId===stream.id)):null;
 const transport=report.get(stream?.transportId);
 const pair=report.get(transport?.selectedCandidatePairId)||entries.find(r=>r.type==='candidate-pair'&&r.nominated&&r.state==='succeeded');
 return {stream,remote,pair};
}
export function receiveLoss(current,previous){
 if(!current||!previous||current.id!==previous.id)return undefined;
 const lost=current.packetsLost-previous.packetsLost,received=current.packetsReceived-previous.packetsReceived;
 return Number.isFinite(lost)&&Number.isFinite(received)&&received>=0&&lost+received>0?Math.max(0,lost/(lost+received)*100):undefined;
}
export function screenCapacity(pair,extraKbps=0){
 return Number.isFinite(pair?.availableOutgoingBitrate)?Math.max(0,pair.availableOutgoingBitrate/1000-Math.max(0,extraKbps)):undefined;
}

/** Only persistent, positive evidence of a muted or undecodable stream is a
 * stall. A static screen may legitimately produce no new video frames. */
export class ScreenFrameHealth {
 constructor(){this.previous=null;this.since=null;this.stalled=false;}
 observe({report,displayed,muted=false,now,visible=true}={}){
  const current={id:report?.id,received:report?.framesReceived,decoded:report?.framesDecoded,displayed};
  const old=this.previous;this.previous=current;
  if(!visible||!Number.isFinite(now)){this.since=null;this.stalled=false;return false;}
  const same=!!current.id&&current.id===old?.id;
  const advanced=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&a>b;
  const progressed=advanced(displayed,old?.displayed);
  const decoderStuck=same&&advanced(current.received,old.received)&&!advanced(current.decoded,old.decoded);
  const rendererStuck=same&&advanced(current.decoded,old.decoded)&&Number.isFinite(displayed)&&Number.isFinite(old.displayed)&&!progressed;
  if(!progressed&&(muted||decoderStuck||rendererStuck)){this.since??=now;this.stalled=now-this.since>=8000;}
  else{this.since=null;this.stalled=false;}
  return this.stalled;
 }
}

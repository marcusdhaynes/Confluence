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

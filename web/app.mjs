import {Adaptive} from './adaptive.mjs';
import {DEFAULT_ICE_SERVERS, parseIceServers} from './ice.mjs';
const $=id=>document.getElementById(id);
const video=$('video'), incoming=$('incoming'), outgoing=$('outgoing');
let pc=null, capture=null, timer=null, epoch=0, busy=false, role=null, policy=null, previous=null, applied=null, sampling=false;
const ICE_KEY='confluence.iceServers.v1';
function currentIceServers(){try{const raw=sessionStorage.getItem(ICE_KEY);return raw?parseIceServers(raw):DEFAULT_ICE_SERVERS;}catch{return DEFAULT_ICE_SERVERS;}}
function loadIceSettings(){try{$('iceConfig').value=JSON.stringify(currentIceServers(),null,2);}catch{$('iceConfig').value=JSON.stringify(DEFAULT_ICE_SERVERS,null,2);}}
const status=m=>{$('status').textContent=m;};
function stop(){
 epoch++;clearInterval(timer);timer=null;capture?.getTracks().forEach(t=>t.stop());capture=null;
 pc?.close();pc=null;role=null;video.srcObject=null;video.muted=false;incoming.value='';outgoing.value='';
 $('connection').textContent='Disconnected';$('stats').textContent='No metrics yet';previous=null;applied=null;sampling=false;busy=false;controls();status('Disconnected.');
}
function controls(){
 $('host').disabled=busy||!!pc;$('viewer').disabled=busy||!!pc;$('answer').disabled=busy||role!=='host'||pc?.signalingState!=='have-local-offer';
 $('mode').disabled=busy||!!pc;$('copy').disabled=!outgoing.value;$('iceConfig').disabled=busy||!!pc;$('saveIce').disabled=busy||!!pc;$('defaultIce').disabled=busy||!!pc;
}
function makePeer(myEpoch){
 const peer=new RTCPeerConnection({iceServers:currentIceServers(),iceCandidatePoolSize:4,bundlePolicy:'max-bundle'});
 peer.onconnectionstatechange=()=>{if(epoch!==myEpoch)return;$('connection').textContent=peer.connectionState; if(peer.connectionState==='failed')status('Connection failed. Try a TURN relay in Connection settings, then reconnect.');};
 peer.oniceconnectionstatechange=()=>{if(epoch!==myEpoch)return;if(peer.iceConnectionState==='checking')status('Checking direct and relay routes…');if(peer.iceConnectionState==='connected'||peer.iceConnectionState==='completed')status('Network path established.');if(peer.iceConnectionState==='disconnected')status('Network path interrupted; attempting recovery.');};
 peer.ontrack=e=>{if(epoch!==myEpoch)return;const stream=e.streams[0]||new MediaStream([e.track]);if(video.srcObject!==stream){video.srcObject=stream;video.play().catch(()=>status('Press play to start viewing.'));}};
 return peer;
}
function parse(type){if(incoming.value.length>200000)throw Error('Pairing message is too large');const d=JSON.parse(incoming.value);if(d?.type!==type||typeof d.sdp!=='string'||!d.sdp.startsWith('v=0'))throw Error('Expected a valid '+type);return {type,sdp:d.sdp};}
async function gather(peer){
 if(peer.iceGatheringState==='complete')return;
 await new Promise((resolve,reject)=>{
  const cleanup=()=>{clearTimeout(timeout);peer.removeEventListener('icegatheringstatechange',change);};
  const change=()=>{if(peer.iceGatheringState==='complete'){cleanup();resolve();}};
  const timeout=setTimeout(()=>{cleanup();reject(Error('ICE gathering timed out; disconnect and retry.'));},15000);
  peer.addEventListener('icegatheringstatechange',change);change();
 });
}
async function apply(sender,p){
 if(applied===p.kbps)return;
 const params=sender.getParameters();if(!params.encodings?.length)return;
 const base=sender.track?.getSettings().height||p.height;
 params.encodings[0].maxBitrate=p.kbps*1000;params.encodings[0].maxFramerate=p.fps;
 params.encodings[0].scaleResolutionDownBy=Math.max(1,base/p.height);
 await sender.setParameters(params);applied=p.kbps;
}
async function sample(peer,myEpoch){
 if(sampling||epoch!==myEpoch||peer.connectionState!=='connected')return;sampling=true;
 try{
  const report=await peer.getStats();if(epoch!==myEpoch)return;
  const values=[...report.values()];
  const pair=values.find(x=>x.type==='candidate-pair'&&x.state==='succeeded'&&x.nominated);
  const remote=values.find(x=>x.type==='remote-inbound-rtp'&&(x.kind==='video'||x.mediaType==='video'));
  const local=values.find(x=>x.type==='inbound-rtp'&&(x.kind==='video'||x.mediaType==='video'));
  const stat=role==='host'?remote:local;
  const localCandidate=pair?.localCandidateId?report.get(pair.localCandidateId):null;
  const remoteCandidate=pair?.remoteCandidateId?report.get(pair.remoteCandidateId):null;
  const route=localCandidate&&remoteCandidate?(localCandidate.candidateType+' ↔ '+remoteCandidate.candidateType):'route unknown';
  const rtt=(pair?.currentRoundTripTime??remote?.roundTripTime);
  const jitter=stat?.jitter;
  let loss=NaN;
  if(role==='host'&&Number.isFinite(remote?.fractionLost))loss=Math.max(0,remote.fractionLost*100);
  else if(local&&previous&&previous.id===local.id){
   const lost=local.packetsLost-previous.packetsLost, received=local.packetsReceived-previous.packetsReceived;
   if(lost+received>0)loss=Math.max(0,lost/(lost+received)*100);
  }
  previous=local||null;
  const availableKbps=Number.isFinite(pair?.availableOutgoingBitrate)?pair.availableOutgoingBitrate/1000:undefined;
  const fmt=(v,suffix)=>Number.isFinite(v)?v.toFixed(1)+suffix:'—';
  let target='';
  if(role==='host'){
   const sender=peer.getSenders().find(s=>s.track?.kind==='video');
   if(sender){const p=policy.update({availableKbps,loss,jitter:jitter*1000,rtt:rtt*1000});await apply(sender,p);target=' · target '+p.kbps+' kbps';}
  }
  if(epoch===myEpoch)$('stats').textContent=route+' · RTT '+fmt(rtt*1000,' ms')+' · Loss '+fmt(loss,'%')+' · Jitter '+fmt(jitter*1000,' ms')+target;
 }catch(e){if(epoch===myEpoch)$('stats').textContent='Metrics/adaptation unavailable: '+e.message;}
 finally{if(epoch===myEpoch)sampling=false;}
}
async function run(fn){if(busy)return;busy=true;controls();const id=epoch;try{await fn(id);}catch(e){if(id===epoch){stop();status(e.message);}}finally{if(id===epoch){busy=false;controls();}}}
$('host').onclick=()=>run(async id=>{
 if(!navigator.mediaDevices?.getDisplayMedia)throw Error('Screen capture requires HTTPS or localhost and a supported browser.');
 const stream=await navigator.mediaDevices.getDisplayMedia({video:{frameRate:{ideal:60}},audio:true});
 if(id!==epoch){stream.getTracks().forEach(t=>t.stop());return;}
 capture=stream;role='host';policy=new Adaptive(Number($('mode').value));pc=makePeer(id);const peer=pc;
 video.muted=true;video.srcObject=stream;for(const track of stream.getTracks()){peer.addTrack(track,stream);if(track.kind==='video')track.onended=()=>{if(id===epoch)stop();};}
 await peer.setLocalDescription(await peer.createOffer());await gather(peer);if(id!==epoch)return;
 outgoing.value=JSON.stringify(peer.localDescription);status('Send offer privately to viewer, then paste their answer.');timer=setInterval(()=>sample(peer,id),1000);
});
$('viewer').onclick=()=>run(async id=>{
 const offer=parse('offer');role='viewer';pc=makePeer(id);const peer=pc;
 await peer.setRemoteDescription(offer);await peer.setLocalDescription(await peer.createAnswer());await gather(peer);if(id!==epoch)return;
 outgoing.value=JSON.stringify(peer.localDescription);status('Send answer privately to host.');timer=setInterval(()=>sample(peer,id),1000);
});
$('answer').onclick=()=>run(async id=>{const peer=pc;if(!peer||role!=='host')throw Error('No active host session');await peer.setRemoteDescription(parse('answer'));if(id===epoch)status('Answer applied; establishing connection.');});
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText(outgoing.value);status('Copied. Exchange privately.');}catch{outgoing.select();status('Select and copy the message manually.');}};
$('saveIce').onclick=()=>{try{const servers=parseIceServers($('iceConfig').value);sessionStorage.setItem(ICE_KEY,JSON.stringify(servers));status('Connection settings saved. Disconnect and reconnect to apply them.');}catch(e){status('Invalid connection settings: '+e.message);}};
$('defaultIce').onclick=()=>{sessionStorage.removeItem(ICE_KEY);loadIceSettings();status('Default STUN servers restored. Add a TURN server for relay fallback.');};
$('stop').onclick=stop;window.addEventListener('pagehide',stop);loadIceSettings();controls();

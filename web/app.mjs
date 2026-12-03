import {ScreenPlayout,playoutMetrics,applyPlayout} from './playout.mjs?v=4';
import {screenReport,receiveLoss,screenCapacity,ScreenFrameHealth} from './screen-metrics.mjs?v=2';
import {RecoveryBudget,DISCONNECT_GRACE,retrySignalingRead,transientReadError} from './browser-recovery.mjs?v=5';
import {BrowserCollaboration} from './browser-collaboration.mjs?v=7';
import {FriendSignaling,RequestSignaling} from './friends.mjs?v=20261129-browser-only1';
import {Adaptive} from './adaptive.mjs?v=5';
import {account} from './account.mjs?v=20261202-quick-connect';
import {Signaling,validId} from './signaling.mjs';
import {owned} from './owned-devices.mjs?v=6';
const signaling=new Signaling(account), friends=new FriendSignaling(account);let activeSignaling=signaling;
const requests=new RequestSignaling(account);let pendingHostRequest=null;
let ownHostSession=false,ownSession=false,ownHeartbeatBusy=false;
const ownReady=()=>!!owned.local;
let browserCapture=null,browserCapturePending=false,browserCaptureGeneration=0,browserSessionContact=null,browserRequestPollBusy=false,browserMonitor=null,approvedCount=0;
let browserPermissionVerified=false,browserPermissionCheck=null;
// This marker selects presentation only. It never grants native privileges or invokes browser chrome.
const persistentHostMode=()=>document.documentElement.dataset.confluenceBrowserAccessExtension==='4'&&document.documentElement.dataset.confluenceNativeHostAvailable!=='false';
const captureLive=()=>!!browserCapture?.getVideoTracks().some(t=>t.readyState==='live');
// Request higher source cadence only for the selected motion-capable profiles;
// WebRTC sender adaptation continues to enforce network and quality limits.
function screenCaptureOptions(){const high=Number(document.getElementById('mode')?.value)>=3;return {video:{width:{ideal:1920},height:{ideal:1080},frameRate:{ideal:high?60:30,max:60}},audio:true};}
const grantedContact=(rows,id)=>Array.isArray(rows)&&rows.some(r=>r.id===id&&r.state==='accepted'&&r.screen_access===true);
const grantedCount=rows=>Array.isArray(rows)?rows.filter(r=>r.state==='accepted'&&r.screen_access===true).length:0;
async function canShareWith(contact){return account.signedIn&&grantedContact(await account.rpc('confluence_contacts_v3'),contact);}
function renderBrowserAccess(){const ready=captureLive();if(persistentHostMode()&&!ready){$('browserAccessEnable').disabled=!account.signedIn||browserCapturePending||busy||!!pc||(!approvedCount&&!ownReady());$('browserAccessDisable').disabled=true;$('privilegeCaptureResume').hidden=!approvedCount;$('privilegeCaptureResume').disabled=$('browserAccessEnable').disabled;const message=approvedCount?'Access privileges saved. Persistent Minternet hosting is managed in the browser toolbar; browser hosting is also available here.':'Grant Access in Privileges or bring this browser host online.';$('browserAccessState').textContent=message;$('privilegeCaptureState').textContent=message;return;}$('browserAccessEnable').disabled=!account.signedIn||browserCapturePending||ready||busy||!!pc||(!approvedCount&&!ownReady());$('browserAccessDisable').disabled=!ready&&!browserCapturePending;const message=ready&&!browserPermissionVerified?'Hosting temporarily suspended while permissions are revalidated. Retrying automatically.':ready?'Ready for one-click access · '+approvedCount+' approved friend(s)'+(ownReady()?' and your devices':'')+'. No connection approval needed.':browserCapturePending?'Waiting for the browser screen picker…':(approvedCount||ownReady())?'Privileges saved. Browser capture is offline. Select a screen once to bring this device online.':'Browser capture is off. Grant Access in Privileges to a friend.';$('browserAccessState').textContent=message;$('privilegeCaptureState').textContent=message;$('privilegeCaptureResume').hidden=ready||!approvedCount;$('privilegeCaptureResume').disabled=$('browserAccessEnable').disabled;}
function disarmBrowserAccess(){clearWarmHost();browserCaptureGeneration++;browserCapturePending=false;browserPermissionVerified=false;browserPermissionCheck=null;const stream=browserCapture;browserCapture=null;clearInterval(browserMonitor);browserMonitor=null;stream?.getTracks().forEach(t=>t.stop());if(browserSessionContact||ownHostSession){browserSessionContact=null;stop();}if(ownReady()&&account.signedIn)void owned.call('offline').catch(()=>{});renderBrowserAccess();}
async function checkBrowserPermission(){
 const g=browserCaptureGeneration;
 if(browserPermissionCheck?.generation===g)return browserPermissionCheck.promise;
 const check={generation:g,promise:null};browserPermissionCheck=check;
 check.promise=(async()=>{
  try{
   const rows=await account.rpc('confluence_contacts_v3');
   if(g!==browserCaptureGeneration||!account.signedIn)return;
   if(!Array.isArray(rows))throw Error('Invalid permissions response');
   approvedCount=grantedCount(rows);browserPermissionVerified=true;
   if(captureLive()&&!approvedCount&&!ownReady()){
    disarmBrowserAccess();status('Browser access stopped: no approved friends.');
   }else if(browserSessionContact&&!grantedContact(rows,browserSessionContact)){
    stop();status('Access revoked for this friend. Other saved privileges remain active.');
   }
   renderBrowserAccess();
  }catch(error){
   if(g!==browserCaptureGeneration||!captureLive())return;
   browserPermissionVerified=false;clearWarmHost();
   if(!account.signedIn||!transientReadError(error)){
    disarmBrowserAccess();status('Browser access stopped: permissions could not be verified.');return;
   }
   // Stop remote media on uncertain permissions, retaining only the original
   // locally selected capture. Never invoke a screen picker for a guest.
   if(browserSessionContact||ownHostSession)stop(false,{preserveRequest:true});
   // Stop renewing presence; its short lease expires automatically. Do not
   // cancel still-authorized owned-device requests during transient failures.
   renderBrowserAccess();status('Temporary permissions outage. Hosting suspended; automatic revalidation active.');
  }finally{if(browserPermissionCheck===check)browserPermissionCheck=null;}
 })();
 return check.promise;
}
async function loadBrowserContacts(){if(!account.signedIn)return;const g=browserCaptureGeneration;try{const rows=await account.rpc('confluence_contacts_v3');if(account.signedIn&&g===browserCaptureGeneration){approvedCount=grantedCount(rows);renderBrowserAccess();}}catch{}}
async function armBrowserAccess(save=null,explicitBrowser=false){if(persistentHostMode()&&!explicitBrowser){if(save)await save();return false;}if(!account.signedIn||browserCapturePending||pc||busy)return false;if(captureLive()){if(save)await save();await checkBrowserPermission();return true;}if(!save&&!approvedCount&&!ownReady())return false;
 if(!navigator.mediaDevices?.getDisplayMedia){if(save)await save();status('This device cannot host its screen in this browser. Native screen hosting is required.');return false;}
 const g=++browserCaptureGeneration;lastHostLease=0;browserCapturePending=true;renderBrowserAccess();let stream=null;
 try{
  // Invoke the browser picker directly from the host's explicit privilege-save click.
  // No remote request can invoke this path.
  let selection;try{selection=Promise.resolve(navigator.mediaDevices.getDisplayMedia(screenCaptureOptions())).catch(()=>null);}catch{selection=Promise.resolve(null);}
  if(save){try{await save();}catch(e){(await selection)?.getTracks().forEach(t=>t.stop());throw e;}}
  stream=await selection;
  if(g!==browserCaptureGeneration||!account.signedIn){stream?.getTracks().forEach(t=>t.stop());return false;}
  const rows=await account.rpc('confluence_contacts_v3');if(g!==browserCaptureGeneration){stream?.getTracks().forEach(t=>t.stop());return false;}
  approvedCount=grantedCount(rows);
  if(!stream||(!approvedCount&&!ownReady())){stream?.getTracks().forEach(t=>t.stop());status('Permissions saved until revoked. Browser capture is offline.');return false;}
  browserCapture=stream;browserPermissionVerified=true;for(const t of stream.getVideoTracks())t.addEventListener('ended',()=>{if(g===browserCaptureGeneration)disarmBrowserAccess();},{once:true});
  browserMonitor=setInterval(checkBrowserPermission,4000);status('Permissions saved until revoked. Ready for one-click access.');return true;
 }catch(e){stream?.getTracks().forEach(t=>t.stop());if(g===browserCaptureGeneration)status('Browser access not enabled: '+e.message);throw e;}
 finally{if(g===browserCaptureGeneration){browserCapturePending=false;renderBrowserAccess();if(captureLive())void pollRequests();}}
}
// Privilege UI calls this only in its local trusted user gesture. Capture is
// reused for all approved contacts, never granted by an incoming request.
new MutationObserver(()=>{renderBrowserAccess();}).observe(document.documentElement,{attributes:true,attributeFilter:['data-confluence-browser-access-extension']});
window.addEventListener('confluence-save-access',e=>{const d=e.detail;if(typeof d?.save!=='function'||typeof d?.complete!=='function')return;if(persistentHostMode()||!navigator.userActivation?.isActive||captureLive()||browserCapturePending||pc||busy){d.complete(Promise.resolve().then(d.save));return;}d.complete(armBrowserAccess(d.save));});

const deviceService={create:async(_label,sdp)=>{const id=pendingHostRequest;await owned.write('offer',id,sdp);return id;},read:id=>owned.read(id),answer:(id,sdp)=>owned.write('answer',id,sdp),cancel:id=>owned.call('cancel',{p_request:id})};
const requestService={create:async(label,sdp)=>{if(!pendingHostRequest)throw Error('No screen request selected.');await requests.offer(pendingHostRequest,sdp);return pendingHostRequest;},read:id=>requests.read(id),answer:(id,sdp)=>requests.answer(id,sdp),cancel:id=>requests.cancel(id)};
import {DEFAULT_ICE_SERVERS, parseIceServers} from './ice.mjs';
import {gatherUsableCandidates,hostOnlyOffer} from './ice-startup.mjs?v=3';
import {ScreenPlayback} from './screen-playback.mjs?v=1';
const $=id=>document.getElementById(id);
const video=$('video'), incoming=$('incoming'), outgoing=$('outgoing');
let collaboration=null,sessionContact=null,permissionTimer=null,permissionChecking=false;
async function refreshSessionPermissions(){const c=collaboration,id=sessionContact,g=epoch;if(!c||!id||permissionChecking)return;permissionChecking=true;try{const rows=await account.rpc('confluence_contacts_v3');if(g!==epoch||c!==collaboration)return;const r=rows.find(x=>x.id===id&&x.state==='accepted');if(!r||(role==='host'&&r.screen_access!==true)||(role==='viewer'&&r.can_access!==true)){stop();status('Screen authorization revoked.');return;}c.setPermissions(r);}catch{if(g===epoch&&c===collaboration)c.setPermissions({});}finally{permissionChecking=false;}}

let pc=null, warmViewerPeer=null, capture=null, timer=null, epoch=0, busy=false, role=null, policy=null, previous=null, applied=null, sampling=false;
let mediaSample=null,playout=new ScreenPlayout();
let cloud=false,invite=null,pollTimer=null,polling=false;
let recovery=null,recoveryTimer=null,disconnectTimer=null,recovering=false,viewerHealthTimer=null,viewerHealthBusy=false;
let viewerFrameSeen=false,viewerFrameDeadline=0,screenPlayback=null;
const HOST_REQUEST_POLL_MS=125,NEGOTIATION_POLL_MS=75,HOST_LEASE_REFRESH_MS=5000;
let warmHost=null;
const WARM_HOST_MAX_AGE=60000;
let frameHealth=new ScreenFrameHealth(),presentationCallback=null;
let lastHostLease=0;
const viewerHasFrame=()=>!!video.srcObject&&video.readyState>=2&&video.videoWidth>0;
const FIRST_FRAME_TIMEOUT=12000;
function acknowledgeFirstFrame(){
 if(role!=='viewer'||!recovery||recovering||viewerFrameSeen||pc?.connectionState!=='connected'||!viewerHasFrame())return false;
 viewerFrameSeen=true;lastDecodedAt=Date.now();lastDecodedFrames=video.getVideoPlaybackQuality?.().totalVideoFrames||0;recovery.budget.connected(lastDecodedAt);connectionState('connected');status('Browser connection established.');reportConnectionStage('video');
 window.dispatchEvent(new CustomEvent('confluence-first-frame',{detail:{elapsedMs:Math.max(0,performance.now()-recovery.startedAt),stages:{...recovery.stages}}}));return true;
}
for(const event of ['loadeddata','playing','canplay'])video.addEventListener(event,acknowledgeFirstFrame);
let lastDecodedFrames=0,lastDecodedAt=0;
function reportConnectionStage(stage){
 const target=recovery;if(!target)return;
 target.stages??={};if(!(stage in target.stages))target.stages[stage]=Math.max(0,performance.now()-target.startedAt);
 if(!target.own||!target.trace||!owned.local||!account.signedIn)return;
 target.reported??=new Set();if(target.reported.has(stage))return;target.reported.add(stage);
 // Diagnostics never delay negotiation and contain only an opaque attempt ID
 // and a fixed stage code, not screen data, SDP, addresses or credentials.
 void owned.call('trace',{p_name:stage,p_request:target.trace}).catch(()=>{});
}
async function negotiationStep(label,work,timeoutMs=8000){
 let timer;try{return await Promise.race([Promise.resolve().then(work),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('ICE gathering timed out: '+label)),timeoutMs);})]);}
 finally{clearTimeout(timer);}
}
function clearRecovery(){clearTimeout(recoveryTimer);recoveryTimer=null;recovery=null;recovering=false;}

const ICE_KEY='confluence.iceServers.v1';
function currentIceServers(){try{const raw=sessionStorage.getItem(ICE_KEY);return raw?parseIceServers(raw):DEFAULT_ICE_SERVERS;}catch{return DEFAULT_ICE_SERVERS;}}
function loadIceSettings(){try{$('iceConfig').value=JSON.stringify(currentIceServers(),null,2);}catch{$('iceConfig').value=JSON.stringify(DEFAULT_ICE_SERVERS,null,2);}}
const status=m=>{$('status').textContent=m;$('accessProgress').textContent=m;};
function connectionState(s){$('connection').textContent=s;}
function stop(keepRecovery=false,{preserveRequest=false}={}){
 if(keepRecovery!==true)clearRecovery();clearTimeout(disconnectTimer);disconnectTimer=null;clearInterval(viewerHealthTimer);viewerHealthTimer=null;viewerHealthBusy=false;viewerFrameSeen=false;viewerFrameDeadline=0;lastDecodedFrames=0;lastDecodedAt=0;frameHealth=new ScreenFrameHealth();if(presentationCallback!==null)video.cancelVideoFrameCallback?.(presentationCallback);presentationCallback=null;screenPlayback?.close();screenPlayback=null;video.controls=false;
 const cancelled=invite, service=activeSignaling;invite=null;epoch++;if(cancelled)promptedRequests.delete(cancelled);cloud=false;clearInterval(pollTimer);pollTimer=null;polling=false;
 // Only an involuntary host transport failure leaves the row readable for reauthorization.
 const cancellation=cancelled&&account.signedIn&&!preserveRequest?service.cancel(cancelled).catch(()=>false):Promise.resolve(true);
 browserSessionContact=null;sessionContact=null;ownSession=false;ownHostSession=false;clearInterval(permissionTimer);permissionTimer=null;clearInterval(timer);timer=null;capture?.getTracks().forEach(t=>t.stop());capture=null;
 warmViewerPeer?.close();warmViewerPeer=null;clearWarmHost();
 const oldCollaboration=collaboration,oldPeer=pc;collaboration=null;pc=null;role=null;oldCollaboration?.close();oldPeer?.close();video.srcObject=null;video.muted=false;window.dispatchEvent(new Event('confluence-media'));incoming.value='';outgoing.value='';
 $('connection').textContent='Disconnected';$('stats').textContent='No metrics yet';previous=null;applied=null;mediaSample=null;playout=new ScreenPlayout();sampling=false;busy=false;controls();status('Disconnected.');return cancellation;
}
function controls(){
 $('host').disabled=busy||!!pc;$('viewer').disabled=busy||!!pc;$('answer').disabled=busy||cloud||role!=='host'||pc?.signalingState!=='have-local-offer';
 $('cloudHost').disabled=busy||!!pc||!account.signedIn;$('cloudJoin').disabled=busy||!!pc||!account.signedIn;
 $('cloudRefresh').disabled=busy||!!pc||!account.signedIn;
 renderBrowserAccess();$('mode').disabled=busy||!!pc;$('copy').disabled=!outgoing.value;$('iceConfig').disabled=busy||!!pc;$('saveIce').disabled=busy||!!pc;$('defaultIce').disabled=busy||!!pc;
}
function createPeer(own=ownSession){return new RTCPeerConnection({iceServers:currentIceServers(),iceCandidatePoolSize:1,bundlePolicy:'max-bundle',...(own&&owned.local?{certificates:[owned.local.certificate]}:{})});}
function clearWarmHost(){warmHost?.peer.close();warmHost=null;}
function warmHostKey(own){return JSON.stringify([browserCaptureGeneration,own?owned.local?.id:null,currentIceServers()]);}
function prepareWarmHost(){
 if(!account.signedIn||!captureLive()||!browserPermissionVerified||pc||busy||browserCapturePending){clearWarmHost();return;}
 const own=ownReady(),key=warmHostKey(own),now=Date.now();
 if(warmHost?.key===key&&warmHost.peer.signalingState!=='closed'&&now-warmHost.at<WARM_HOST_MAX_AGE)return;
 clearWarmHost();
 // Only prepare ICE on a locally enabled host. No screen tracks, SDP or
 // data channels are attached until the server authorizes an actual request.
 try{warmHost={key,at:now,peer:createPeer(own)};}catch{}
}
function takeWarmHost(){const w=warmHost;if(!w)return null;warmHost=null;
 if(w.key===warmHostKey(ownSession)&&w.peer.signalingState!=='closed'&&Date.now()-w.at<WARM_HOST_MAX_AGE)return w.peer;
 w.peer.close();return null;
}
function makePeer(myEpoch){
 // Gather pooled candidates while waiting for the authorized host offer.
 // Do not attach capture, data channels or remote media until the offer is read.
 const peer=role==='viewer'&&warmViewerPeer?warmViewerPeer:role==='host'&&(ownHostSession||browserSessionContact)?takeWarmHost()||createPeer():createPeer();
 warmViewerPeer=null;
 peer.onconnectionstatechange=()=>{if(epoch!==myEpoch)return;collaboration?.render();const state=peer.connectionState;connectionState(state==='connected'&&role==='viewer'&&recovery&&!viewerFrameSeen?'Waiting for video':state);
 if(state==='connected'){if(role==='viewer')reportConnectionStage('connected');clearTimeout(disconnectTimer);disconnectTimer=null;if(recovery&&role==='viewer'){if(!viewerFrameSeen){viewerFrameDeadline=Date.now()+FIRST_FRAME_TIMEOUT;if(!acknowledgeFirstFrame())status('Network connected. Waiting for screen video…');}}}
 if(state==='disconnected'&&!disconnectTimer){status('Network interrupted. Waiting for recovery…');disconnectTimer=setTimeout(()=>{disconnectTimer=null;if(epoch===myEpoch&&peer.connectionState==='disconnected')void connectionLost(myEpoch);},DISCONNECT_GRACE);}
 if(state==='failed')void connectionLost(myEpoch);
 if(state==='closed'&&(browserSessionContact||ownHostSession))stop();
 };
 peer.oniceconnectionstatechange=()=>{if(epoch!==myEpoch)return;if(peer.iceConnectionState==='checking')status('Checking direct and relay routes…');if(peer.iceConnectionState==='connected'||peer.iceConnectionState==='completed')status('Network path established.');if(peer.iceConnectionState==='disconnected')status('Network path interrupted; attempting recovery.');};
 collaboration=new BrowserCollaboration(peer,status);if(sessionContact){void refreshSessionPermissions();permissionTimer=setInterval(refreshSessionPermissions,2500);}collaboration.onScreen=e=>{if(epoch!==myEpoch||role!=='viewer'||pc!==peer)return;if(!screenPlayback)screenPlayback=new ScreenPlayback(video,{active:()=>epoch===myEpoch&&pc===peer&&role==='viewer',onMedia:()=>window.dispatchEvent(new Event('confluence-media')),onBlocked:()=>status('Screen playback blocked. Use the video play control.')});if(e.track.kind==='video'){applyPlayout(e.transceiver?.receiver,playout.target);if(recovery&&typeof video.requestVideoFrameCallback==='function'&&presentationCallback===null){presentationCallback=video.requestVideoFrameCallback(()=>{presentationCallback=null;if(epoch!==myEpoch||pc!==peer||role!=='viewer'||!recovery)return;acknowledgeFirstFrame();window.dispatchEvent(new CustomEvent('confluence-first-presented',{detail:{elapsedMs:Math.max(0,performance.now()-recovery.startedAt)}}));});}}screenPlayback.add(e.track);};peer.ontrack=e=>{if(epoch===myEpoch)collaboration?.track(e);};peer.ondatachannel=e=>{if(epoch===myEpoch)collaboration?.attach(e.channel);else e.channel.close();};
 return peer;
}
function parse(type){if(incoming.value.length>200000)throw Error('Pairing message is too large');const d=JSON.parse(incoming.value);if(d?.type!==type||typeof d.sdp!=='string'||!d.sdp.startsWith('v=0'))throw Error('Expected a valid '+type);return {type,sdp:d.sdp};}
async function gather(peer){
 const relay=currentIceServers().some(s=>(Array.isArray(s.urls)?s.urls:[s.urls]).some(url=>/^turns?:/i.test(url)));
 return gatherUsableCandidates(peer,{relay,localOnly:!relay&&peer.remoteDescription?.type==='offer'&&hostOnlyOffer(peer.remoteDescription.sdp)});
}
async function apply(sender,p){
 const base=sender.track?.getSettings().height||p.height;
 const key=p.kbps+':'+p.fps+':'+p.height+':'+base;
 if(applied===key)return;
 const params=sender.getParameters();if(!params.encodings?.length)return;
 params.encodings[0].maxBitrate=p.kbps*1000;params.encodings[0].maxFramerate=p.fps;
 // Favor resolution reduction over motion loss on weak networks where supported.
 if('degradationPreference' in params)params.degradationPreference='maintain-framerate';
 params.encodings[0].scaleResolutionDownBy=Math.max(1,base/p.height);
 await sender.setParameters(params);applied=key;
}
async function sample(peer,myEpoch){
 if(sampling||epoch!==myEpoch||peer.connectionState!=='connected')return;sampling=true;
 try{
  const report=await peer.getStats();if(epoch!==myEpoch)return;
  const track=role==='host'?capture?.getVideoTracks()[0]:video.srcObject?.getVideoTracks()[0];
  const tr=peer.getTransceivers().find(t=>role==='host'?t.sender.track===track:t.receiver.track===track);
  const {stream,remote,pair}=screenReport(report,role==='host'?'send':'receive',track?.id,tr?.mid);
  const local=role==='viewer'?stream:null;
  const stat=role==='host'?remote:local;
  const localCandidate=pair?.localCandidateId?report.get(pair.localCandidateId):null;
  const remoteCandidate=pair?.remoteCandidateId?report.get(pair.remoteCandidateId):null;
  const route=localCandidate&&remoteCandidate?(localCandidate.candidateType+' ↔ '+remoteCandidate.candidateType):'route unknown';
  const rtt=(pair?.currentRoundTripTime??remote?.roundTripTime);
  const jitter=stat?.jitter;
  let loss=NaN;
  if(role==='host'&&Number.isFinite(remote?.fractionLost))loss=Math.max(0,remote.fractionLost*100);
  else if(local)loss=receiveLoss(local,previous);
  const playback=role==='viewer'?playoutMetrics(local,previous):{};
  if(role==='viewer'&&viewerFrameSeen&&recovery){const verdict=frameHealth.observe({report:local,displayed:video.getVideoPlaybackQuality?.().totalVideoFrames,muted:track?.muted===true,now:Date.now(),visible:!document.hidden});if(verdict){void connectionLost(myEpoch,{missingFrame:true,stalledFrame:true});return;}}
  const priorScreen=previous;previous=stream||null;
  const byteKey=role==='host'?'bytesSent':'bytesReceived',elapsed=stream&&priorScreen&&stream.id===priorScreen.id?stream.timestamp-priorScreen.timestamp:0;
  const screenKbps=elapsed>0&&Number.isFinite(stream[byteKey])&&Number.isFinite(priorScreen[byteKey])&&stream[byteKey]>=priorScreen[byteKey]?8*(stream[byteKey]-priorScreen[byteKey])/elapsed:undefined;
  let playoutText='';if(role==='viewer'){const target=playout.update({jitterMs:jitter*1000,loss,rttMs:rtt*1000,freezes:playback.freezes,dropPct:playback.dropPct,bufferMs:playback.bufferMs});const supported=applyPlayout(tr?.receiver,target);const metric=(v,s)=>Number.isFinite(v)?v.toFixed(1)+s:'—';playoutText=' · FPS '+metric(playback.fps,'')+' · Buffer '+metric(playback.bufferMs,' ms')+' · Decode '+metric(playback.decodeMs,' ms')+' · Playout '+(supported?target+' ms target':'browser-managed');}
  const extraKbps=role==='host'?peer.getSenders().filter(s=>s.track?.readyState==='live'&&s.track!==track).reduce((n,s)=>n+(s.track.kind==='video'?800:96),0):0;
  const availableKbps=role==='host'?screenCapacity(pair,extraKbps):undefined;
  const fmt=(v,suffix)=>Number.isFinite(v)?v.toFixed(1)+suffix:'—';
  let target='',targetKbps,targetHeight,targetFps;
  if(role==='host'){
   const sender=peer.getSenders().find(s=>s.track?.kind==='video'&&capture?.getVideoTracks().includes(s.track));
   if(sender){const p=policy.update({availableKbps,loss,jitter:jitter*1000,rtt:rtt*1000,screenKbps});await apply(sender,p);targetKbps=p.kbps;targetHeight=p.height;targetFps=p.fps;target=' · target '+p.kbps+' kbps';}
  }
  if(epoch===myEpoch){
   const now=performance.now(),outbound=[...report.values()].filter(r=>r.type==='outbound-rtp'&&Number.isFinite(r.bytesSent));
   const byId=new Map(outbound.map(r=>[r.id,r.bytesSent]));
   let measured=0;if(mediaSample&&now>mediaSample.now)for(const r of outbound){const before=mediaSample.byId.get(r.id);if(Number.isFinite(before)&&r.bytesSent>=before)measured+=(r.bytesSent-before)*8/(now-mediaSample.now);}
   mediaSample={now,byId};
   const reserve=role==='host'?Math.max(measured,(targetKbps||policy?.profile.kbps||0)*.8+extraKbps):Math.max(measured,peer.getSenders().filter(s=>s.track?.readyState==='live').reduce((n,s)=>n+(s.track.kind==='video'?800:96),0));
   collaboration?.updateNetwork({availableKbps:screenCapacity(pair),mediaKbps:reserve,rtt:rtt*1000,loss,jitter:jitter*1000});
  }
  if(epoch===myEpoch)window.dispatchEvent(new CustomEvent('confluence-metrics',{detail:{rtt:rtt*1000,loss,jitter:jitter*1000,availableKbps,...playback,role,screenKbps,targetKbps,targetHeight,targetFps,width:stream?.frameWidth,height:stream?.frameHeight,localRoute:localCandidate?.candidateType,remoteRoute:remoteCandidate?.candidateType,playoutTargetMs:role==='viewer'?playout.target:undefined,fileRateKbps:collaboration?.pacer?.rate}}));
  if(epoch===myEpoch)$('stats').textContent=route+' · RTT '+fmt(rtt*1000,' ms')+' · Loss '+fmt(loss,'%')+' · Jitter '+fmt(jitter*1000,' ms')+target+playoutText;
 }catch(e){if(epoch===myEpoch)$('stats').textContent='Metrics/adaptation unavailable: '+e.message;}
 finally{if(epoch===myEpoch)sampling=false;}
}
async function run(fn){if(busy){status('A connection is already in progress. Press End Session to cancel.');return;}busy=true;controls();const id=epoch;try{await fn(id);}catch(e){if(id===epoch){reportConnectionStage('failed');const retryHost=role==='host'&&(!!browserSessionContact||ownHostSession)&&(activeSignaling===requestService||activeSignaling===deviceService)&&/ICE gathering timed out/i.test(e.message);stop(false,{preserveRequest:retryHost});status(retryHost?'Host network setup interrupted; retrying authorized requests.':e.message);}}finally{if(id===epoch){busy=false;controls();}}}
async function startHost(id,useCloud=false,prepared=null){const service=activeSignaling, recipient=$('shareRecipient').value;
 if(!prepared&&!navigator.mediaDevices?.getDisplayMedia)throw Error('Screen capture requires HTTPS or localhost and a supported browser.');
 const stream=prepared||await navigator.mediaDevices.getDisplayMedia(screenCaptureOptions());
 if(id!==epoch){stream.getTracks().forEach(t=>t.stop());return;}
 capture=stream;role='host';policy=new Adaptive(Number($('mode').value));pc=makePeer(id);const peer=pc;collaboration.host();
 video.muted=true;video.srcObject=stream;window.dispatchEvent(new Event('confluence-media'));for(const track of stream.getTracks()){if(track.kind==='video')try{track.contentHint='detail';}catch{}const init={direction:'sendonly',streams:[stream]};if(track.kind==='video'){const profile=policy.profile;const height=track.getSettings().height||profile.height;init.sendEncodings=[{maxBitrate:profile.kbps*1000,maxFramerate:profile.fps,scaleResolutionDownBy:Math.max(1,height/profile.height)}];}try{peer.addTransceiver(track,init);}catch(error){if(!init.sendEncodings)throw error;delete init.sendEncodings;peer.addTransceiver(track,init);}if(track.kind==='video')track.onended=()=>{if(id===epoch)stop();};}
 await peer.setLocalDescription(await peer.createOffer());await gather(peer);if(id!==epoch)return;
 outgoing.value=JSON.stringify(peer.localDescription);timer=setInterval(()=>sample(peer,id),1000);
 if(!useCloud){status('Send offer privately to viewer, then paste their answer.');return;}
 const created=await service.create($('cloudLabel').value,peer.localDescription.sdp,recipient);
 if(id!==epoch){if(account.signedIn)service.cancel(created).catch(()=>{});return;}
 invite=created;outgoing.value='';status(browserSessionContact?'Approved guest invitation published. Waiting for connection…':'Private invitation published. Expires in thirty minutes.');
 pollTimer=setInterval(()=>pollAnswer(peer,id,created,service),NEGOTIATION_POLL_MS);void pollAnswer(peer,id,created,service);
}
async function startViewer(id,offer,inviteId=null){
 role='viewer';pc=makePeer(id);const peer=pc;
 status('Applying host offer…');await negotiationStep('host offer',()=>peer.setRemoteDescription(offer));if(id!==epoch)return;collaboration.viewer(offer);status('Creating secure guest answer…');const answer=await negotiationStep('create guest answer',()=>peer.createAnswer());if(id!==epoch)return;await negotiationStep('apply guest answer',()=>peer.setLocalDescription(answer));if(id!==epoch)return;reportConnectionStage('answer-created');status('Finding a usable network route…');await gather(peer);if(id!==epoch)return;
 if(inviteId){status('Sending guest answer to host…');await activeSignaling.answer(inviteId,peer.localDescription.sdp);if(id!==epoch)return;reportConnectionStage('answer-sent');if(!viewerFrameSeen)status('Invitation answered; establishing encrypted connection.');setTimeout(()=>{if(id===epoch&&pc===peer&&peer.connectionState!=='connected')void connectionLost(id)},25000);}
 else{outgoing.value=JSON.stringify(peer.localDescription);status('Send answer privately to host.');}
 timer=setInterval(()=>sample(peer,id),1000);
}
async function pollAnswer(peer,id,code,service){
 if(polling||id!==epoch||invite!==code)return;polling=true;
 try{
  const row=await service.read(code);if(id!==epoch||invite!==code)return;
  if(!row){stop();status('Invitation expired or cancelled.');return;}
  if(row.answer){
   clearInterval(pollTimer);pollTimer=null;
   await peer.setRemoteDescription(row.answer);if(id!==epoch)return;
   if(!browserSessionContact&&!ownHostSession){invite=null;await service.cancel(code).catch(()=>{});}else{
    let nextRenewal=0;
    // Renew only an established, locally selected browser capture. The server
    // independently verifies the authenticated host, exact grant and live row.
    pollTimer=setInterval(async()=>{
     const active=()=>id===epoch&&pc===peer&&invite===code&&account.signedIn&&captureLive()&&browserPermissionVerified&&(!!browserSessionContact||ownHostSession);
     if(!active()||polling)return;polling=true;
     try{
      const row=await service.read(code);
      if(!active())return;
      if(!row){stop();status('Viewer disconnected. Browser access is ready again.');void pollRequests();return;}
      if(peer.connectionState==='connected'&&Date.now()>=nextRenewal){
       if(!ownHostSession&&!await canShareWith(browserSessionContact)){if(active()){stop();status('Screen authorization revoked.');}return;}
       if(!active()||peer.connectionState!=='connected')return;
       const renewed=ownHostSession?await owned.call('renew',{p_request:code}):await account.rpc('confluence_browser_session_renew',{p_id:code});
       if(!active())return;
       if(renewed!==true){stop();status('Browser session ended: authorization or session lease expired.');return;}
       nextRenewal=Date.now()+60000;
      }
     }catch(e){if(id===epoch){stop(false,{preserveRequest:transientReadError(e)});status('Browser session interrupted: signaling unavailable.');}}
     finally{if(id===epoch)polling=false;}
    },4000);
   }if(id===epoch)status('Answer applied; establishing connection.');
  }
 }catch(e){if(id===epoch){stop(false,{preserveRequest:(!!browserSessionContact||ownHostSession)&&transientReadError(e)});status('Signaling stopped: '+e.message);}}
 finally{if(id===epoch)polling=false;}
}
$('host').onclick=()=>run(id=>startHost(id));
$('viewer').onclick=()=>run(id=>startViewer(id,parse('offer')));
$('cloudHost').onclick=()=>run(async id=>{if(!account.signedIn)throw Error('Sign in first.');activeSignaling=$('shareRecipient').value?friends:signaling;cloud=true;await startHost(id,true);});
$('cloudRefresh').onclick=()=>run(async id=>{
 const [mine,contacts]=await Promise.all([signaling.list(),friends.list()]);const rows=[...mine.map(r=>({...r,kind:'self'})),...contacts.map(r=>({...r,kind:'friend'}))];if(id!==epoch)return;const list=$('cloudInvites');list.replaceChildren();
 for(const r of rows){const option=document.createElement('option');option.value=r.kind+':'+r.id;option.textContent=r.label;list.append(option);}
 status(rows.length?'Choose a private screen invitation.':'No pending invitations. Start sharing on your other device.');
});
$('cloudJoin').onclick=()=>run(async id=>{
 const [kind,raw]=$('cloudInvites').value.split(':');const code=validId(raw);activeSignaling=kind==='friend'?friends:signaling;cloud=true;const row=await activeSignaling.read(code);if(id!==epoch)return;
 if(!row||row.answer)throw Error('Invitation expired or already answered.');await startViewer(id,row.offer,code);
});
window.addEventListener('confluence-account-state',()=>{if(!account.signedIn){$('cloudInvites').replaceChildren();approvedCount=0;disarmBrowserAccess();if(cloud||recovery)stop();}else void loadBrowserContacts();controls();});
window.addEventListener('confluence-contacts',()=>{void loadBrowserContacts();void checkBrowserPermission();void refreshSessionPermissions();});
window.addEventListener('confluence-account-signout',()=>{disarmBrowserAccess();if(cloud||recovery)stop();});
$('answer').onclick=()=>run(async id=>{const peer=pc;if(!peer||role!=='host')throw Error('No active host session');await peer.setRemoteDescription(parse('answer'));if(id===epoch)status('Answer applied; establishing connection.');});
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText(outgoing.value);status('Copied. Exchange privately.');}catch{outgoing.select();status('Select and copy the message manually.');}};
$('saveIce').onclick=()=>{try{const servers=parseIceServers($('iceConfig').value);sessionStorage.setItem(ICE_KEY,JSON.stringify(servers));clearWarmHost();status('Connection settings saved. Disconnect and reconnect to apply them.');}catch(e){status('Invalid connection settings: '+e.message);}};
$('defaultIce').onclick=()=>{sessionStorage.removeItem(ICE_KEY);clearWarmHost();loadIceSettings();status('Default STUN servers restored. Add a TURN server for relay fallback.');};
$('sessionMic').onclick=()=>void collaboration?.toggle('mic');$('sessionCamera').onclick=()=>void collaboration?.toggle('camera');$('sessionFiles').onclick=()=>{if(!$('fileDialog').open)$('fileDialog').showModal();};$('fileClose').onclick=()=>$('fileDialog').close();$('fileChoose').onchange=e=>{const file=e.target.files?.[0];e.target.value='';if(file)void collaboration?.offer(file);};$('fileAccept').onclick=()=>collaboration?.accept();$('fileDecline').onclick=()=>collaboration?.decline();$('fileCancel').onclick=()=>collaboration?.cancel();$('playRemoteMedia').onclick=()=>{for(const id of ['remoteMic','remoteCamera'])if($(id).srcObject)$(id).play().catch(()=>{});$('playRemoteMedia').hidden=true;};$('stop').onclick=stop;$('browserAccessEnable').onclick=()=>void armBrowserAccess(null,true).catch(()=>{});$('privilegeCaptureResume').onclick=()=>void armBrowserAccess(null,true).catch(()=>{});$('browserAccessDisable').onclick=()=>{disarmBrowserAccess();status('Browser access disabled.');};$('accessSetupLink').onclick=()=>{location.hash='permissions';void loadBrowserContacts();};window.addEventListener('pagehide',()=>{disarmBrowserAccess();stop();});loadIceSettings();controls();

// Permission-based direct access. Recovery never invokes native hosting, never
// grants new privileges and never reopens a deliberately ended session.
async function checkViewerSession(id,code){
 if(id!==epoch||viewerHealthBusy||recovering||!pc||pc.connectionState!=='connected')return;
 if(!viewerFrameSeen){
  screenPlayback?.ensurePlaying();
  if(!acknowledgeFirstFrame()&&viewerFrameDeadline&&Date.now()>=viewerFrameDeadline){await connectionLost(id,{missingFrame:true});return;}
 }
 if(viewerFrameSeen){const n=video.getVideoPlaybackQuality?.().totalVideoFrames;if(Number.isFinite(n)&&n>lastDecodedFrames){lastDecodedFrames=n;lastDecodedAt=Date.now();}}
 viewerHealthBusy=true;try{const row=await activeSignaling.read(code);if(id===epoch&&!recovering&&!row){stop();status('Host ended the session or authorization expired.');}}catch(e){if(id===epoch&&ownSession&&/403|42501|register this device|Sign in again/i.test(e.message)){stop();status('Device access revoked.');}}finally{if(id===epoch)viewerHealthBusy=false;}
}
async function connectionLost(id,{missingFrame=false,stalledFrame=false}={}){
 if(id!==epoch||recovering)return;
 if(role==='host'&&(browserSessionContact||ownHostSession)&&invite&&(activeSignaling===requestService||activeSignaling===deviceService)){
  stop(false,{preserveRequest:true});status('Transport interrupted. Browser host ready for an authorized retry.');void pollRequests();return;
 }
 if((role!==null&&role!=='viewer')||!recovery||!invite||(activeSignaling!==requestService&&activeSignaling!==deviceService)){stop();status('Connection failed. Browser host is ready if capture remains active.');return;}
 const target=recovery,code=invite,service=activeSignaling;const delay=target.budget.next(Date.now());
 if(delay===null){reportConnectionStage('failed');stop();status('Could not reach the host after automatic retries. Check that the host is actively sharing and that the network permits WebRTC; restrictive networks may need a TURN relay. Saved Access remains active.');return;}
 recovering=true;connectionState('Recovering');status('Connection lost. Checking authorization before reconnecting…');
 try{
  const [row,contacts]=await Promise.all([retrySignalingRead(()=>service.read(code),{active:()=>id===epoch&&recovery===target&&account.signedIn}),retrySignalingRead(()=>target.own?owned.list():account.rpc('confluence_contacts_v3'),{active:()=>id===epoch&&recovery===target&&account.signedIn})]);
  if(id!==epoch||recovery!==target)return;
  if(!row||!contacts.some(r=>r.id===target.contactId&&(target.own?r.automatic&&!r.revoked_at:r.state==='accepted'&&r.can_access===true))){stop();status('Host ended the session or permission was revoked. No automatic reconnect.');return;}
  // ICE may recover while the authorization checks are in flight. Keep the
  // current authorized peer instead of tearing down a healthy connection.
  if(pc?.connectionState==='connected'&&(!missingFrame||(!stalledFrame&&viewerHasFrame()))){recovering=false;if(!viewerFrameSeen)acknowledgeFirstFrame();connectionState(viewerFrameSeen?'connected':'Waiting for video');status('Network recovered. Existing authorized connection retained.');return;}
  const cancellation=stop(true);const retryEpoch=epoch;busy=true;controls();connectionState('Recovering');status('Closing the interrupted browser session…');const cancelled=await cancellation;if(recovery!==target||!account.signedIn||epoch!==retryEpoch)return;if(cancelled===false){stop();status('Recovery stopped: old session cancellation could not be confirmed. Press Access when online.');return;}
  busy=true;controls();connectionState('Recovering');status('Automatically reconnecting to '+target.name+'…');
  recoveryTimer=setTimeout(()=>{recoveryTimer=null;if(recovery!==target||!account.signedIn||epoch!==retryEpoch)return;busy=false;recovering=false;void run(async g=>{const contacts=await retrySignalingRead(()=>target.own?owned.list():account.rpc('confluence_contacts_v3'),{active:()=>g===epoch&&recovery===target&&account.signedIn});if(g!==epoch||recovery!==target)return;if(!contacts.some(r=>r.id===target.contactId&&(target.own?r.automatic&&!r.revoked_at:r.state==='accepted'&&r.can_access===true)))throw Error('Authorization revoked.');await accessFriend(g,target.contactId,target.name,target.own);});},delay);
 }catch{if(id===epoch&&recovery===target){stop();status('Recovery stopped: authorization or signaling could not be verified. Press Access when online.');}}
}

async function accessFriend(id,contactId,name,own=false){
 const service=own?deviceService:requestService;
 // The saved grant can change after dashboard rendering; verify at click time.
 if(!own){const contacts=await retrySignalingRead(()=>account.rpc('confluence_contacts_v3'),{active:()=>id===epoch&&account.signedIn});if(id!==epoch)return;if(!contacts.some(r=>r.id===contactId&&r.state==='accepted'&&r.can_access===true))throw Error('This friend has not granted you Access in Privileges.');}
 connectionState('Requesting');status('Connecting to '+name+'\u2019s screen\u2026');
 // Candidate preparation can overlap the authorized create RPC. No remote SDP, media or channel is attached.
 try{warmViewerPeer=createPeer(own);}catch{warmViewerPeer=null;}
 let requestId;try{requestId=own?validId(await owned.call('create',{p_target:contactId})):await requests.createRequest(contactId);}catch(e){if(own&&/HTTP 403|42501/.test(e.message))throw Error('This device is signed in but its screen host is not ready. No additional guest permission is required.');if(!own&&/HTTP 403|42501/.test(e.message))throw Error('Access denied. Ask your friend to open People, select you, and enable Always allow screen access.');throw e;}
 if(id!==epoch){service.cancel(requestId).catch(()=>{});return;}
 activeSignaling=service;cloud=true;invite=requestId;ownSession=own;
  reportConnectionStage('request-created');sessionContact=own?null:contactId;
 connectionState('Waiting for host');status('Connecting to '+name+'. Waiting for their online host. No additional approval is required.');
 const waitStarted=Date.now(),deadline=waitStarted+45000;
 while(id===epoch){
  const row=await retrySignalingRead(()=>service.read(requestId),{active:()=>id===epoch&&account.signedIn,onRetry:()=>status('Temporary signaling interruption. Retrying without additional approval…')});if(id!==epoch)return;
  if(!row){invite=null;stop();status('The host declined, disconnected, or the request expired. Press Access to retry.');return;}
  if(row.offer){reportConnectionStage('offer-received');connectionState('Connecting');status('Host responded. Establishing browser video connection…');try{await startViewer(id,row.offer,requestId);}catch(e){if(id!==epoch||recovering)return;if(/ICE gathering timed out/i.test(e.message)){await connectionLost(id);return;}throw e;}if(id===epoch&&!recovering){acknowledgeFirstFrame();viewerHealthTimer=setInterval(()=>void checkViewerSession(id,requestId),4000);}return;}
  if(Date.now()>deadline){await connectionLost(id);return;}
  await new Promise(r=>setTimeout(r,Date.now()-waitStarted<3000?NEGOTIATION_POLL_MS:500));
 }
}
function beginDirectAccess(contactId,name,own=false){
 if(!account.signedIn){status('Sign in before connecting.');return;}
 if(typeof RTCPeerConnection!=='function'){status('This browser does not support WebRTC. Open Confluence in a modern browser.');return;}
 if(role==='host'||browserCapturePending||(busy&&!recovery)){status('End the current hosting or manual session before connecting.');return;}
 // Clicking a saved target must not be swallowed by a stuck prior viewer.
 // The old request ID is cancelled independently; the epoch invalidates its
 // callbacks so they cannot overwrite or cancel the new request.
 if(pc||busy||recovering){
  if(role==='viewer'&&recovery?.contactId===contactId&&!!recovery?.own===own&&pc?.connectionState==='connected'&&viewerHasFrame()&&!frameHealth.stalled)return;
  reportConnectionStage('cancelled');void stop();
 }
 clearRecovery();recovery={own,contactId,name,trace:crypto.randomUUID(),startedAt:performance.now(),budget:new RecoveryBudget({allowInitial:true})};
 run(async id=>{
  if(own&&!owned.local){status('Preparing secure device identity…');await owned.register((navigator.userAgentData?.platform||navigator.platform||'Browser')+' device');if(id!==epoch)return;window.dispatchEvent(new Event('confluence-refresh-presence'));}
  reportConnectionStage('click');await accessFriend(id,contactId,name,own);
 });
}
window.addEventListener('confluence-access',e=>{const d=e.detail||{};if(!d.contactId){status('Choose an accepted friend.');return;}beginDirectAccess(d.contactId,d.name||'your friend');});
window.addEventListener('confluence-own-access',e=>{const d=e.detail||{};if(!d.deviceId||d.deviceId===owned.local?.id)return;beginDirectAccess(d.deviceId,d.name||'your device',true);});
window.addEventListener('confluence-local-device',renderBrowserAccess);
window.addEventListener('confluence-local-host-enable',()=>{if(!navigator.userActivation?.isActive||!ownReady()||!account.signedIn)return;if(!navigator.mediaDevices?.getDisplayMedia){status('This browser cannot share its screen. Native screen hosting is required.');return;}void armBrowserAccess(null,true).catch(e=>status(e.message));});
window.addEventListener('confluence-device-revoked',()=>{if(ownSession)stop();disarmBrowserAccess();});
const promptedRequests=new Set();let requestPoll=null;
async function refreshHostLease(){
 if(!account.signedIn||!captureLive()||!browserPermissionVerified||!ownReady()||ownHeartbeatBusy||Date.now()-lastHostLease<HOST_LEASE_REFRESH_MS)return;
 const g=browserCaptureGeneration;ownHeartbeatBusy=true;
 try{if(await owned.call('online')!==true)throw Error('Host lease unavailable');if(g===browserCaptureGeneration)lastHostLease=Date.now();if(!captureLive()&&account.signedIn)await owned.call('offline');}catch{if(g===browserCaptureGeneration&&ownHostSession)stop();}finally{ownHeartbeatBusy=false;}
}
async function pollRequests(){
 prepareWarmHost();
 // Lease renewal is independent of request discovery; server authorization remains authoritative.
 void refreshHostLease();
 if(!account.signedIn||pc||busy||browserCapturePending||browserRequestPollBusy||!captureLive()||!browserPermissionVerified)return;
 browserRequestPollBusy=true;const g=browserCaptureGeneration;
 try{
 const [ownResult,friendResult]=await Promise.allSettled([ownReady()?owned.call('pending'):[],approvedCount?requests.list():[]]);
 if(g!==browserCaptureGeneration||pc||busy||!captureLive()||!browserPermissionVerified||!account.signedIn)return;
 if(ownResult.status==='fulfilled'&&ownReady()){const pending=ownResult.value;if(g!==browserCaptureGeneration||pc||busy||!captureLive()||!browserPermissionVerified||!account.signedIn)return;const incoming=Array.isArray(pending)&&pending[0];if(incoming){pendingHostRequest=validId(incoming.id);ownHostSession=true;ownSession=true;await run(async id=>{activeSignaling=deviceService;cloud=true;invite=pendingHostRequest;connectionState('Preparing');status('Connecting your device…');await startHost(id,true,browserCapture.clone());});return;}}
 if(!approvedCount)return;
 if(friendResult.status==='rejected')throw friendResult.reason;
 const rows=friendResult.value;for(const old of promptedRequests)if(!rows.some(r=>r.id===old))promptedRequests.delete(old);if(!account.signedIn||pc||busy||g!==browserCaptureGeneration)return;if(!captureLive()||!browserPermissionVerified)return;
 if(!rows.some(r=>r.incoming&&!r.hasOffer&&!promptedRequests.has(r.id)))return;
 const allowed=await account.rpc('confluence_contacts_v3');if(g!==browserCaptureGeneration||pc||busy||!account.signedIn)return;const incoming=rows.find(r=>r.incoming&&!r.hasOffer&&!promptedRequests.has(r.id)&&grantedContact(allowed,r.contact_id));if(!incoming)return;
 if(!account.signedIn||pc||busy||!browserPermissionVerified||g!==browserCaptureGeneration)return;
 promptedRequests.add(incoming.id);
 if(captureLive()){pendingHostRequest=incoming.id;browserSessionContact=incoming.contact_id;sessionContact=incoming.contact_id;await run(async id=>{activeSignaling=requestService;cloud=true;invite=incoming.id;connectionState('Preparing');status('Preparing your authorized browser stream for '+incoming.name+'…');await startHost(id,true,browserCapture.clone());});}
 }catch(e){if(account.signedIn&&!pc&&!busy){$('browserAccessState').textContent='Screen request check failed: '+e.message;}}finally{browserRequestPollBusy=false;}
}
window.addEventListener('confluence-account-state',()=>{if(account.signedIn&&!requestPoll){requestPoll=setInterval(pollRequests,HOST_REQUEST_POLL_MS);pollRequests();}if(!account.signedIn&&requestPoll){clearInterval(requestPoll);requestPoll=null;}});

import {FriendSignaling,RequestSignaling} from './friends.mjs?v=20261129-access2';
import {Adaptive} from './adaptive.mjs';
import {account} from './account.mjs?v=20261129-browser-access3';
import {Signaling,validId} from './signaling.mjs';
const signaling=new Signaling(account), friends=new FriendSignaling(account);let activeSignaling=signaling;
const requests=new RequestSignaling(account);let pendingHostRequest=null;
let browserCapture=null, browserCapturePending=false, browserCaptureGeneration=0, browserContact=null, browserSessionContact=null, browserRequestPollBusy=false, browserMonitor=null;
const captureLive=()=>!!browserCapture?.getVideoTracks().some(t=>t.readyState==='live');
const grantedContact=(rows,id)=>Array.isArray(rows)&&rows.some(r=>r.id===id&&r.state==='accepted'&&(r.keyboard===true||r.mouse===true||r.gamepad===true));
async function canShareWith(contact){return account.signedIn&&grantedContact(await account.rpc('confluence_contacts'),contact);}
function renderBrowserAccess(){const ready=captureLive();$('browserAccessEnable').disabled=!account.signedIn||browserCapturePending||ready||busy||!!pc;$('browserAccessDisable').disabled=!ready&&!browserCapturePending;$('browserAccessContact').disabled=ready||browserCapturePending;$('browserAccessState').textContent=ready?'Ready for one-click access from your selected friend. Keep this tab open.':'Not sharing. Choose a permitted friend and enable browser access.';}
function disarmBrowserAccess(){browserCaptureGeneration++;browserCapturePending=false;const stream=browserCapture;browserCapture=null;browserContact=null;clearInterval(browserMonitor);browserMonitor=null;stream?.getTracks().forEach(t=>t.stop());if(browserSessionContact){browserSessionContact=null;stop();}renderBrowserAccess();}
async function checkBrowserPermission(){if(!captureLive())return;const g=browserCaptureGeneration;try{const ok=await canShareWith(browserContact);if(g===browserCaptureGeneration&&!ok){disarmBrowserAccess();status('Browser access stopped: friend permission removed.');}}catch{if(g===browserCaptureGeneration){disarmBrowserAccess();status('Browser access stopped: permission could not be verified.');}}}
async function loadBrowserContacts(){if(!account.signedIn)return;try{const rows=await account.rpc('confluence_contacts');if(!account.signedIn||captureLive()||browserCapturePending)return;const select=$('browserAccessContact'),old=select.value;select.replaceChildren(new Option('Choose a permitted friend',''));for(const r of rows)if(grantedContact(rows,r.id))select.add(new Option(String(r.display_name).slice(0,80),r.id));if([...select.options].some(o=>o.value===old))select.value=old;}catch{}}
async function armBrowserAccess(){if(!account.signedIn||browserCapturePending||captureLive()||pc||busy)return;const contact=$('browserAccessContact').value;if(!contact){status('Choose a friend with access permissions in Settings.');return;}if(!navigator.mediaDevices?.getDisplayMedia){status('This browser cannot capture a screen.');return;}const g=++browserCaptureGeneration;browserCapturePending=true;renderBrowserAccess();let stream;try{stream=await navigator.mediaDevices.getDisplayMedia({video:{frameRate:{ideal:60}},audio:true});if(g!==browserCaptureGeneration||!await canShareWith(contact)||g!==browserCaptureGeneration){stream.getTracks().forEach(t=>t.stop());return;}browserCapture=stream;browserContact=contact;for(const t of stream.getVideoTracks())t.addEventListener('ended',()=>{if(g===browserCaptureGeneration)disarmBrowserAccess();},{once:true});browserMonitor=setInterval(checkBrowserPermission,4000);status('Browser access ready. Your selected friend can now connect with one click.');void pollRequests();}catch(e){stream?.getTracks().forEach(t=>t.stop());if(g===browserCaptureGeneration)status('Browser access not enabled: '+e.message);}finally{if(g===browserCaptureGeneration){browserCapturePending=false;renderBrowserAccess();}}}

const requestService={create:async(label,sdp)=>{if(!pendingHostRequest)throw Error('No screen request selected.');await requests.offer(pendingHostRequest,sdp);return pendingHostRequest;},read:id=>requests.read(id),answer:(id,sdp)=>requests.answer(id,sdp),cancel:id=>requests.cancel(id)};
import {DEFAULT_ICE_SERVERS, parseIceServers} from './ice.mjs';
const $=id=>document.getElementById(id);
const video=$('video'), incoming=$('incoming'), outgoing=$('outgoing');
let pc=null, capture=null, timer=null, epoch=0, busy=false, role=null, policy=null, previous=null, applied=null, sampling=false;
let cloud=false,invite=null,pollTimer=null,polling=false;
const ICE_KEY='confluence.iceServers.v1';
function currentIceServers(){try{const raw=sessionStorage.getItem(ICE_KEY);return raw?parseIceServers(raw):DEFAULT_ICE_SERVERS;}catch{return DEFAULT_ICE_SERVERS;}}
function loadIceSettings(){try{$('iceConfig').value=JSON.stringify(currentIceServers(),null,2);}catch{$('iceConfig').value=JSON.stringify(DEFAULT_ICE_SERVERS,null,2);}}
const status=m=>{$('status').textContent=m;};
function stop(){
 const cancelled=invite, service=activeSignaling;invite=null;cloud=false;clearInterval(pollTimer);pollTimer=null;polling=false;
 if(cancelled&&account.signedIn)service.cancel(cancelled).catch(()=>{});
 browserSessionContact=null;epoch++;clearInterval(timer);timer=null;capture?.getTracks().forEach(t=>t.stop());capture=null;
 pc?.close();pc=null;role=null;video.srcObject=null;video.muted=false;window.dispatchEvent(new Event('confluence-media'));incoming.value='';outgoing.value='';
 $('connection').textContent='Disconnected';$('stats').textContent='No metrics yet';previous=null;applied=null;sampling=false;busy=false;controls();status('Disconnected.');
}
function controls(){
 $('host').disabled=busy||!!pc;$('viewer').disabled=busy||!!pc;$('answer').disabled=busy||cloud||role!=='host'||pc?.signalingState!=='have-local-offer';
 $('cloudHost').disabled=busy||!!pc||!account.signedIn;$('cloudJoin').disabled=busy||!!pc||!account.signedIn;
 $('cloudRefresh').disabled=busy||!!pc||!account.signedIn;
 renderBrowserAccess();$('mode').disabled=busy||!!pc;$('copy').disabled=!outgoing.value;$('iceConfig').disabled=busy||!!pc;$('saveIce').disabled=busy||!!pc;$('defaultIce').disabled=busy||!!pc;
}
function makePeer(myEpoch){
 const peer=new RTCPeerConnection({iceServers:currentIceServers(),iceCandidatePoolSize:4,bundlePolicy:'max-bundle'});
 peer.onconnectionstatechange=()=>{if(epoch!==myEpoch)return;$('connection').textContent=peer.connectionState; if(peer.connectionState==='failed'){if(browserSessionContact){stop();status('Browser connection failed; ready for a new request.');}else status('Connection failed. Try a TURN relay in Connection settings, then reconnect.');}if(peer.connectionState==='closed'&&browserSessionContact)stop();};
 peer.oniceconnectionstatechange=()=>{if(epoch!==myEpoch)return;if(peer.iceConnectionState==='checking')status('Checking direct and relay routes…');if(peer.iceConnectionState==='connected'||peer.iceConnectionState==='completed')status('Network path established.');if(peer.iceConnectionState==='disconnected')status('Network path interrupted; attempting recovery.');};
 peer.ontrack=e=>{if(epoch!==myEpoch)return;const stream=e.streams[0]||new MediaStream([e.track]);if(video.srcObject!==stream){video.srcObject=stream;window.dispatchEvent(new Event('confluence-media'));video.play().catch(()=>status('Press play to start viewing.'));}};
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
  if(epoch===myEpoch)window.dispatchEvent(new CustomEvent('confluence-metrics',{detail:{rtt:rtt*1000,loss,jitter:jitter*1000,availableKbps}}));
  if(epoch===myEpoch)$('stats').textContent=route+' · RTT '+fmt(rtt*1000,' ms')+' · Loss '+fmt(loss,'%')+' · Jitter '+fmt(jitter*1000,' ms')+target;
 }catch(e){if(epoch===myEpoch)$('stats').textContent='Metrics/adaptation unavailable: '+e.message;}
 finally{if(epoch===myEpoch)sampling=false;}
}
async function run(fn){if(busy)return;busy=true;controls();const id=epoch;try{await fn(id);}catch(e){if(id===epoch){stop();status(e.message);}}finally{if(id===epoch){busy=false;controls();}}}
async function startHost(id,useCloud=false,prepared=null){const service=activeSignaling, recipient=$('shareRecipient').value;
 if(!prepared&&!navigator.mediaDevices?.getDisplayMedia)throw Error('Screen capture requires HTTPS or localhost and a supported browser.');
 const stream=prepared||await navigator.mediaDevices.getDisplayMedia({video:{frameRate:{ideal:60}},audio:true});
 if(id!==epoch){stream.getTracks().forEach(t=>t.stop());return;}
 capture=stream;role='host';policy=new Adaptive(Number($('mode').value));pc=makePeer(id);const peer=pc;
 video.muted=true;video.srcObject=stream;window.dispatchEvent(new Event('confluence-media'));for(const track of stream.getTracks()){peer.addTrack(track,stream);if(track.kind==='video')track.onended=()=>{if(id===epoch)stop();};}
 await peer.setLocalDescription(await peer.createOffer());await gather(peer);if(id!==epoch)return;
 outgoing.value=JSON.stringify(peer.localDescription);timer=setInterval(()=>sample(peer,id),1000);
 if(!useCloud){status('Send offer privately to viewer, then paste their answer.');return;}
 const created=await service.create($('cloudLabel').value,peer.localDescription.sdp,recipient);
 if(id!==epoch){if(account.signedIn)service.cancel(created).catch(()=>{});return;}
 invite=created;outgoing.value='';status('Private invitation published. Expires in thirty minutes.');
 pollTimer=setInterval(()=>pollAnswer(peer,id,created,service),1500);
}
async function startViewer(id,offer,inviteId=null){
 role='viewer';pc=makePeer(id);const peer=pc;
 await peer.setRemoteDescription(offer);await peer.setLocalDescription(await peer.createAnswer());await gather(peer);if(id!==epoch)return;
 if(inviteId){await activeSignaling.answer(inviteId,peer.localDescription.sdp);if(id!==epoch)return;status('Invitation answered; establishing encrypted connection.');}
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
   if(!browserSessionContact){invite=null;await service.cancel(code).catch(()=>{});}else{pollTimer=setInterval(async()=>{if(id!==epoch||polling)return;polling=true;try{if(!await service.read(code)&&id===epoch){stop();status('Viewer disconnected. Browser access is ready again.');}}catch{if(id===epoch){stop();status('Browser session stopped: signaling unavailable.');}}finally{if(id===epoch)polling=false;}},4000);}if(id===epoch)status('Answer applied; establishing connection.');
  }
 }catch(e){if(id===epoch){stop();status('Signaling stopped: '+e.message);}}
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
window.addEventListener('confluence-account-state',()=>{if(!account.signedIn){$('cloudInvites').replaceChildren();disarmBrowserAccess();if(cloud)stop();}else void loadBrowserContacts();controls();});
window.addEventListener('confluence-account-signout',()=>{disarmBrowserAccess();if(cloud)stop();});
$('answer').onclick=()=>run(async id=>{const peer=pc;if(!peer||role!=='host')throw Error('No active host session');await peer.setRemoteDescription(parse('answer'));if(id===epoch)status('Answer applied; establishing connection.');});
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText(outgoing.value);status('Copied. Exchange privately.');}catch{outgoing.select();status('Select and copy the message manually.');}};
$('saveIce').onclick=()=>{try{const servers=parseIceServers($('iceConfig').value);sessionStorage.setItem(ICE_KEY,JSON.stringify(servers));status('Connection settings saved. Disconnect and reconnect to apply them.');}catch(e){status('Invalid connection settings: '+e.message);}};
$('defaultIce').onclick=()=>{sessionStorage.removeItem(ICE_KEY);loadIceSettings();status('Default STUN servers restored. Add a TURN server for relay fallback.');};
$('stop').onclick=stop;$('browserAccessEnable').onclick=armBrowserAccess;$('browserAccessDisable').onclick=()=>{disarmBrowserAccess();status('Browser access disabled.');};$('browserAccessRefresh').onclick=loadBrowserContacts;window.addEventListener('pagehide',()=>{disarmBrowserAccess();stop();});loadIceSettings();controls();

// Permission-based direct access: the viewer sends a screen request; the
// host's open tab prompts once and a single Share click publishes the offer.
async function accessFriend(id,contactId,name){
 status('Requesting access to '+name+'\u2019s screen\u2026');
 const requestId=await requests.createRequest(contactId);
 if(id!==epoch){requests.cancel(requestId).catch(()=>{});return;}
 activeSignaling=requestService;cloud=true;invite=requestId;
 status('Request sent to '+name+'. Waiting for them to share their screen\u2026');
 const deadline=Date.now()+30*60*1000;
 while(id===epoch){
  const row=await requests.read(requestId);if(id!==epoch)return;
  if(!row){invite=null;status('Screen request expired.');return;}
  if(row.offer){await startViewer(id,row.offer,requestId);return;}
  if(Date.now()>deadline){stop();status('Screen request timed out. Confirm your friend has enabled browser access.');return;}
  await new Promise(r=>setTimeout(r,2000));
 }
}
window.addEventListener('confluence-access',e=>{const d=e.detail||{};if(!d.contactId||!account.signedIn)return;run(id=>accessFriend(id,d.contactId,d.name||'your friend'));});
const promptedRequests=new Set();let requestPoll=null;
function showRequestPrompt(r){
 pendingHostRequest=r.id;
 $('screenRequestText').textContent=r.name+' wants to view your screen. Sharing always includes sound.';
 const d=$('browserScreenRequestDialog');
 $('screenRequestShare').onclick=()=>{d.close();run(async id=>{activeSignaling=requestService;cloud=true;await startHost(id,true);if(id===epoch)status('Sharing your screen. Waiting for the viewer to connect\u2026');});};
 $('screenRequestDecline').onclick=()=>{d.close();requests.cancel(r.id).catch(()=>{});};
 if(!d.open)d.showModal();
}
async function pollRequests(){
 if(!account.signedIn||pc||busy||browserCapturePending||browserRequestPollBusy)return;
 browserRequestPollBusy=true;const g=browserCaptureGeneration;
 try{const rows=await requests.list();if(!account.signedIn||pc||busy||g!==browserCaptureGeneration)return;const dialog=$('browserScreenRequestDialog');if(dialog.open){if(!rows.some(r=>r.id===pendingHostRequest&&r.incoming&&!r.hasOffer))dialog.close();else return;}
 const incoming=rows.find(r=>r.incoming&&!r.hasOffer&&!promptedRequests.has(r.id)&&(captureLive()?r.contact_id===browserContact:true));if(!incoming)return;
 if(!await canShareWith(incoming.contact_id)||!account.signedIn||pc||busy||g!==browserCaptureGeneration)return;
 promptedRequests.add(incoming.id);
 if(captureLive()&&incoming.contact_id===browserContact){pendingHostRequest=incoming.id;browserSessionContact=incoming.contact_id;await run(async id=>{activeSignaling=requestService;cloud=true;await startHost(id,true,browserCapture.clone());});}else showRequestPrompt(incoming);
 }catch{}finally{browserRequestPollBusy=false;}
}
window.addEventListener('confluence-account-state',()=>{if(account.signedIn&&!requestPoll){requestPoll=setInterval(pollRequests,1500);pollRequests();}if(!account.signedIn&&requestPoll){clearInterval(requestPoll);requestPoll=null;}});

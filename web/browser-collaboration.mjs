import {FilePacer,FILE_CHUNK,FILE_STALL_MS} from './file-pacing.mjs?v=1';
// Browser-only collaboration. Devices are opened only by their local owner.
export const MAX_FILE_BYTES=64*1024*1024;
const CHUNK=FILE_CHUNK;
export function safeFileName(name){return String(name||'file').replace(/[\\/\u0000-\u001f\u007f]/g,'_').slice(0,180)||'file';}
export function validFileOffer(m){return typeof m.id==='string'&&/^[a-f0-9-]{36}$/.test(m.id)&&typeof m.name==='string'&&m.name===safeFileName(m.name)&&Number.isSafeInteger(m.size)&&m.size>=0&&m.size<=MAX_FILE_BYTES&&typeof m.sha==='string'&&/^[a-f0-9]{64}$/.test(m.sha);}
const digest=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
const $=id=>document.getElementById(id);
export class BrowserCollaboration{
 constructor(peer,notify){this.peer=peer;this.notify=notify;this.live=true;this.slots={};this.local={};this.pending=new Set();this.remote={};this.remoteEnabled={};this.events=[];this.urls=[];this.tx=null;this.rx=null;this.channel=null;this.screenTracks=[];this.legacy=false;this.permissions={mic:false,camera:false,folder:false};this.pacer=new FilePacer(performance.now());}
 updateNetwork(metrics){this.pacer.update(metrics,performance.now());}
 setPermissions(p){const next={mic:p.mic===true,camera:p.camera===true,folder:p.folder===true};this.permissions=next;for(const k of ['mic','camera'])if(!next[k]&&this.local[k])void this.disable(k);if(!next.folder&&this.rx){try{this.send({type:'cancel',id:this.rx.id});}catch{}this.rx=null;$('fileCancel').hidden=true;$('fileStatus').textContent='Incoming file authorization revoked.';this.notify('Incoming file authorization revoked.');}this.render();}
 host(){
  // Reserve separate, stable sendrecv slots before adding the desktop stream.
  // The first two m-lines are microphone and camera; no renegotiation needed.
  this.slots.mic=this.peer.addTransceiver('audio',{direction:'sendrecv'});
  this.slots.camera=this.peer.addTransceiver('video',{direction:'sendrecv'});
  this.attach(this.peer.createDataChannel('confluence-collaboration-v1',{ordered:true}));
 }
 viewer(offer){
  // Old/native peers without the collaboration m-line remain view-only.
  this.legacy=!/(?:^|\r?\n)m=application\s/.test(offer.sdp)||!/^m=audio\s/m.test(offer.sdp)||!/^m=video\s/m.test(offer.sdp);
  if(!this.legacy){const ts=this.peer.getTransceivers();if(ts[0]?.receiver.track.kind==='audio'&&ts[1]?.receiver.track.kind==='video'){this.slots.mic=ts[0];this.slots.camera=ts[1];ts[0].direction='sendrecv';ts[1].direction='sendrecv';}else this.legacy=true;}
  for(const e of this.events.splice(0))this.track(e);
 }
 track(e){
  if(!this.live)return;
  if(!this.legacy&&!this.slots.mic){this.events.push(e);return;}
  const kind=Object.keys(this.slots).find(k=>this.slots[k]===e.transceiver);
  if(!kind){this.onScreen?.(e);return;}
  this.remote[kind]=e.track;this.showRemote(kind);
 }
 showRemote(kind){
  const el=$(kind==='mic'?'remoteMic':'remoteCamera'),t=this.remote[kind];
  if(this.remoteEnabled[kind]&&t&&t.readyState==='live'){el.srcObject=new MediaStream([t]);el.hidden=false;el.play().catch(()=>{this.notify('Remote media playback blocked; use the Play remote media button.');$('playRemoteMedia').hidden=false;});}
  else{el.srcObject=null;el.hidden=true;}
 }
 attach(ch){
  if(ch.label!=='confluence-collaboration-v1'||this.channel){ch.close();return;}
  this.channel=ch;ch.binaryType='arraybuffer';
  ch.onopen=()=>this.render();ch.onclose=()=>{if(this.live){this.clearTransfers('File transfer disconnected.');for(const k of ['mic','camera']){this.remoteEnabled[k]=false;this.showRemote(k);void this.disable(k);}this.render();}};
  ch.onerror=()=>this.notify('Browser collaboration channel encountered an error.');
  ch.onmessage=e=>{try{this.receive(e.data);}catch{this.clearTransfers('Invalid transfer message; collaboration channel closed.');ch.close();}};
  this.render();
 }
 ready(){return this.live&&this.peer.connectionState==='connected'&&this.channel?.readyState==='open';}
 send(m){if(this.channel?.readyState!=='open')throw Error('Browser collaboration is not connected.');this.channel.send(JSON.stringify(m));}
 render(){
  const ready=this.ready();
  for(const [k,id] of [['mic','sessionMic'],['camera','sessionCamera']]){const b=$(id);b.disabled=!ready||!this.slots[k]||this.pending.has(k)||!this.permissions[k];b.setAttribute('aria-pressed',String(!!this.local[k]));b.title=this.local[k]?'Turn '+(k==='mic'?'microphone':'webcam')+' off':'Turn '+(k==='mic'?'microphone':'webcam')+' on';}
  $('sessionFiles').disabled=!ready;$('fileChoose').disabled=!ready||!!this.tx;
 }
 async toggle(kind){
  if(!this.ready()||!this.slots[kind]||this.pending.has(kind)||!this.permissions[kind])return;
  if(this.local[kind]){await this.disable(kind);return;}
  this.pending.add(kind);this.render();let stream;
  try{
   if(!navigator.mediaDevices?.getUserMedia)throw Error('Media devices are unavailable in this browser.');
   stream=await navigator.mediaDevices.getUserMedia(kind==='mic'?{audio:{echoCancellation:true,noiseSuppression:true},video:false}:{audio:false,video:{width:{ideal:640},height:{ideal:360},frameRate:{ideal:24}}});
   const track=kind==='mic'?stream.getAudioTracks()[0]:stream.getVideoTracks()[0];
   if(!track||!this.ready()||!this.permissions[kind]){stream.getTracks().forEach(t=>t.stop());return;}
   await this.slots[kind].sender.replaceTrack(track);
   if(!this.ready()||!this.permissions[kind]){stream.getTracks().forEach(t=>t.stop());return;}
   this.local[kind]=track;track.addEventListener('ended',()=>{if(this.local[kind]===track)void this.disable(kind);},{once:true});
   this.send({type:'media',kind,enabled:true});this.notify((kind==='mic'?'Microphone':'Webcam')+' enabled.');
  }catch(e){stream?.getTracks().forEach(t=>t.stop());if(this.local[kind])await this.disable(kind);if(this.live)this.notify((kind==='mic'?'Microphone':'Webcam')+' unavailable: '+e.message);}
  finally{this.pending.delete(kind);if(this.live)this.render();}
 }
 async disable(kind){const t=this.local[kind];delete this.local[kind];t?.stop();try{await this.slots[kind]?.sender.replaceTrack(null);}catch{}if(this.live&&this.channel?.readyState==='open')try{this.send({type:'media',kind,enabled:false});}catch{}if(this.live)this.render();}
 clearTransfers(message){this.tx=null;this.rx=null;$('fileAccept').hidden=true;$('fileDecline').hidden=true;$('fileCancel').hidden=true;$('fileStatus').textContent=message;this.render();}
 async offer(file){
  if(!file||!this.ready()||this.tx)return;
  if(file.size>MAX_FILE_BYTES){$('fileStatus').textContent='Maximum file size is 64 MiB.';return;}
  const tx={id:crypto.randomUUID(),file,phase:'hashing'};this.tx=tx;this.render();$('fileCancel').hidden=false;$('fileStatus').textContent='Preparing '+safeFileName(file.name)+'…';
  try{const sha=await digest(await file.arrayBuffer());if(this.tx!==tx||!this.ready())return;tx.phase='offered';this.send({type:'offer',id:tx.id,name:safeFileName(file.name),size:file.size,sha});$('fileStatus').textContent='Checking saved recipient authorization for '+safeFileName(file.name)+'…';}
  catch(e){if(this.tx===tx)this.clearTransfers('Could not offer file: '+e.message);}
 }
 async transmit(tx){
  try{tx.phase='sending';for(let offset=0;offset<tx.file.size;offset+=CHUNK){
   const bytes=await tx.file.slice(offset,offset+CHUNK).arrayBuffer();const waitStart=performance.now();
   while(this.tx===tx&&this.live){
    if(this.channel?.readyState!=='open')throw Error('Transfer channel closed.');
    if(this.ready()&&this.pacer.take(bytes.byteLength,performance.now(),this.channel.bufferedAmount))break;
    if(performance.now()-waitStart>FILE_STALL_MS){this.send({type:'cancel',id:tx.id});this.clearTransfers('Transfer paused too long to protect streaming. Try again when the network improves.');return;}
    $('fileStatus').textContent='Sending '+Math.floor(offset/Math.max(1,tx.file.size)*100)+'% · prioritizing live media';
    await new Promise(r=>setTimeout(r,40));
   }
   if(!this.live||this.tx!==tx)return;
   this.channel.send(bytes);$('fileStatus').textContent='Sending '+Math.round(Math.min(offset+CHUNK,tx.file.size)/tx.file.size*100)+'%';
  }if(this.tx===tx&&this.channel?.readyState==='open'){tx.phase='verifying';this.send({type:'end',id:tx.id});$('fileStatus').textContent='Waiting for recipient integrity check…';}}
  catch(e){if(this.tx===tx){this.clearTransfers('File transfer failed: '+e.message);this.channel?.close();}}
 }
 accept(){if(!this.rx||this.rx.phase!=='offered'||!this.ready()||!this.permissions.folder)return;this.rx.phase='receiving';$('fileAccept').hidden=$('fileDecline').hidden=true;$('fileCancel').hidden=false;this.send({type:'accept',id:this.rx.id});$('fileStatus').textContent='Receiving '+this.rx.name+'…';}
 decline(){if(!this.rx||this.rx.phase!=='offered')return;this.send({type:'reject',id:this.rx.id});this.rx=null;$('fileAccept').hidden=$('fileDecline').hidden=true;$('fileStatus').textContent='File declined.';}
 cancel(){if(this.tx)this.send({type:'cancel',id:this.tx.id});if(this.rx)this.send({type:'cancel',id:this.rx.id});this.clearTransfers('Transfer cancelled.');}
 receive(data){
  if(!this.live)return;
  if(typeof data!=='string'){
   const r=this.rx;if(!(data instanceof ArrayBuffer)||data.byteLength>CHUNK||!r||r.phase!=='receiving'||r.received+data.byteLength>r.size)throw Error('Invalid chunk');
   r.parts.push(data);r.received+=data.byteLength;$('fileStatus').textContent='Receiving '+Math.round(r.received/Math.max(1,r.size)*100)+'%';return;
  }
  if(data.length>2048)throw Error('Invalid message');const m=JSON.parse(data);
  if(m.type==='media'){if(!['mic','camera'].includes(m.kind)||typeof m.enabled!=='boolean')throw Error('Invalid media state');this.remoteEnabled[m.kind]=m.enabled;this.showRemote(m.kind);return;}
  if(m.type==='offer'){if(!validFileOffer(m))throw Error('Invalid offer');if(!this.permissions.folder||this.rx||this.tx){this.send({type:'reject',id:m.id});return;}this.rx={...m,phase:'offered',parts:[],received:0};$('fileStatus').textContent='Incoming file: '+m.name+' ('+m.size.toLocaleString()+' bytes)';this.accept();return;}
  if(m.type==='accept'&&this.tx?.id===m.id&&this.tx.phase==='offered'){void this.transmit(this.tx);return;}
  if(m.type==='reject'&&this.tx?.id===m.id){this.clearTransfers('Recipient has not authorized incoming files or is busy.');return;}
  if(m.type==='cancel'){if(this.rx?.id===m.id||this.tx?.id===m.id){this.clearTransfers('Peer cancelled transfer.');}return;}
  if(m.type==='end'&&this.rx?.id===m.id&&this.rx.phase==='receiving'){void this.finish(this.rx);return;}
  if(m.type==='complete'&&this.tx?.id===m.id&&this.tx.phase==='verifying'){this.clearTransfers(m.ok===true?'File delivered and integrity verified.':'Recipient reported an integrity failure.');return;}
 }
 async finish(r){
  r.phase='verifying';try{const blob=new Blob(r.parts);const ok=r.received===r.size&&await digest(await blob.arrayBuffer())===r.sha;if(this.rx!==r||!this.ready()||!this.permissions.folder)return;if(ok){for(const url of this.urls)URL.revokeObjectURL(url);this.urls=[];$('fileDownloads').replaceChildren();const url=URL.createObjectURL(blob);this.urls.push(url);const a=document.createElement('a');a.href=url;a.download=r.name;a.textContent='Download '+r.name;$('fileDownloads').append(a);this.clearTransfers('File received. SHA-256 verified.');this.send({type:'complete',id:r.id,ok:true});this.notify('File received and verified: '+r.name+'. Open File Transfer to download.');}else{this.clearTransfers('File failed integrity check; nothing saved.');this.send({type:'complete',id:r.id,ok:false});}}
  catch{if(this.rx===r){this.clearTransfers('File verification failed.');this.channel.close();}}
 }
 close(){this.live=false;for(const t of Object.values(this.local))t.stop();this.local={};this.tx=this.rx=null;try{this.channel?.close();}catch{}for(const url of this.urls)URL.revokeObjectURL(url);this.urls=[];for(const id of ['remoteMic','remoteCamera']){const el=$(id);el.srcObject=null;el.hidden=true;}$('playRemoteMedia').hidden=true;$('fileDownloads').replaceChildren();$('fileAccept').hidden=$('fileDecline').hidden=$('fileCancel').hidden=true;$('fileStatus').textContent='No active transfer.';if($('fileDialog').open)$('fileDialog').close();for(const id of ['sessionMic','sessionCamera','sessionFiles']){$(id).disabled=true;$(id).setAttribute('aria-pressed','false');}}
}

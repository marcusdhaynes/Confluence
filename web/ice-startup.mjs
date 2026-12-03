// Non-trickle signaling: publish current usable SDP rather than wait for
// a stalled ICE server. Authorization and DTLS certificates are unchanged.
export function candidateKinds(sdp=''){
 return new Set([...sdp.matchAll(/^a=candidate:[^\r\n]+\btyp\s+(host|srflx|prflx|relay)\b/gm)].map(m=>m[1]));
}
// A host-only offer contains no advertised Internet/relay route. Try its local route sooner.
export function hostOnlyOffer(sdp=''){const kinds=candidateKinds(sdp);return kinds.size===1&&kinds.has('host');}
export function gatherUsableCandidates(peer,{relay=false,localOnly=false,softMs=2500,hardMs=15000,settleMs=150,pollMs=50}={}){
 return new Promise((resolve,reject)=>{
  const started=Date.now();let firstPublic=0,lastSignature='',lastChange=started,done=false,timer;
  const finish=(error)=>{if(done)return;done=true;clearInterval(timer);peer.removeEventListener('icegatheringstatechange',check);peer.removeEventListener('icecandidate',check);error?reject(error):resolve();};
  function check(){
   if(done)return;
   if(peer.signalingState==='closed'){finish(Error('Connection cancelled'));return;}
   const sdp=peer.localDescription?.sdp||'',kinds=candidateKinds(sdp),now=Date.now(),elapsed=now-started;
   const signature=(sdp.match(/^a=candidate:.*$/gm)||[]).join('\n');
   if(signature!==lastSignature){lastSignature=signature;lastChange=now;}
   const publicRoute=kinds.has('srflx')||kinds.has('relay');
   if(publicRoute&&!firstPublic)firstPublic=now;
   if(peer.iceGatheringState==='complete'){finish(kinds.size?null:Error('ICE gathering timed out: no network candidates'));return;}
   if((!relay&&publicRoute||kinds.has('relay'))&&firstPublic&&now-firstPublic>=settleMs&&now-lastChange>=settleMs){finish();return;}
   if(!relay&&kinds.size&&elapsed>=(localOnly?Math.min(softMs,700):softMs)&&now-lastChange>=settleMs){finish();return;}
   if(elapsed>=hardMs){finish(kinds.size?null:Error('ICE gathering timed out: no network candidates'));return;}
  }
  peer.addEventListener('icegatheringstatechange',check);peer.addEventListener('icecandidate',check);timer=setInterval(check,pollMs);check();
 });
}

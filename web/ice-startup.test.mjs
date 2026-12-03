import test from 'node:test';import assert from 'node:assert/strict';import {gatherUsableCandidates,candidateKinds,hostOnlyOffer} from './ice-startup.mjs';
class Peer extends EventTarget{iceGatheringState='gathering';signalingState='stable';localDescription={sdp:'v=0\r\n'};add(kind){this.localDescription.sdp+='a=candidate:1 1 udp 123 192.0.2.1 12345 typ '+kind+'\r\n';this.dispatchEvent(new Event('icecandidate'));}}
const opts={softMs:50,hardMs:150,settleMs:10,pollMs:5};
test('stalled STUN with usable LAN candidate sends answer before hard timeout',async()=>{const p=new Peer();p.add('host');await gatherUsableCandidates(p,opts);assert.equal(p.iceGatheringState,'gathering');});
test('public candidate permits early answer',async()=>{const p=new Peer();p.add('srflx');await gatherUsableCandidates(p,opts);assert.deepEqual([...candidateKinds(p.localDescription.sdp)],['srflx']);});
test('configured relay is not skipped by host-only candidate',async()=>{const p=new Peer();p.add('host');let done=false;const wait=gatherUsableCandidates(p,{...opts,relay:true}).then(()=>done=true);await new Promise(r=>setTimeout(r,70));assert.equal(done,false);p.add('relay');await wait;assert.equal(done,true);});
test('no candidates fails instead of claiming connected',async()=>{await assert.rejects(gatherUsableCandidates(new Peer(),opts),/no network candidates/);});
test('cancellation cannot publish a stale answer',async()=>{const p=new Peer();p.signalingState='closed';await assert.rejects(gatherUsableCandidates(p,opts),/cancelled/);});

test('only host-candidate offers qualify for local fast path',()=>{const p=new Peer();assert.equal(hostOnlyOffer(p.localDescription.sdp),false);p.add('host');assert.equal(hostOnlyOffer(p.localDescription.sdp),true);p.add('srflx');assert.equal(hostOnlyOffer(p.localDescription.sdp),false);});

import {test} from 'node:test';import assert from 'node:assert/strict';import {Adaptive} from './adaptive.mjs';
const s=(availableKbps,loss=0,jitter=5,rtt=30)=>({availableKbps,loss,jitter,rtt});
test('immediate fallback',()=>{const a=new Adaptive(6);const p=a.update(s(900,9));assert.equal(p.kbps,500);assert.equal(p.fps,15);});
test('faster but guarded quality restoration',()=>{const a=new Adaptive(6);a.update(s(900,9));for(let i=0;i<3;i++)assert.equal(a.update(s(100000,0,35)).kbps,500);assert.equal(a.update(s(100000,0,35)).kbps,1000);});
test('cap',()=>{const a=new Adaptive(1);for(let i=0;i<40;i++)a.update(s(100000));assert.equal(a.profile.kbps,1000);});
test('unknown capacity',()=>{const a=new Adaptive(6);for(let i=0;i<40;i++)a.update(s(undefined));assert.equal(a.profile.kbps,5000);});
test('known bandwidth collapse reduces quality even with missing loss metrics',()=>{const a=new Adaptive(6);assert.equal(a.update(s(0,NaN)).kbps,500);});
test('missing telemetry cannot cause aggressive quality increase',()=>{const a=new Adaptive(6);for(let i=0;i<40;i++)a.update(s(100000,NaN));assert.equal(a.profile.kbps,5000);});
test('isolated moderate jitter does not force a resolution drop',()=>{const a=new Adaptive(6);for(let i=0;i<3;i++)assert.equal(a.update(s(100000,0,40)).kbps,5000);});
test('failed quality probe backs off and observes cooldown',()=>{const a=new Adaptive(6);a.update(s(900,9));for(let i=0;i<4;i++)a.update(s(100000));assert.equal(a.profile.kbps,1000);a.update(s(900,9));for(let i=0;i<7;i++)assert.equal(a.update(s(100000)).kbps,500);});
test('low tier retains motion when link is not severely impaired',()=>{const a=new Adaptive(0);assert.equal(a.update(s(1000)).fps,24);assert.equal(a.update(s(300)).fps,15);});

test('healthy saturated low tier allows a small bounded probe without changing resolution',()=>{const a=new Adaptive(2);a.update(s(900,9));for(let i=0;i<3;i++)assert.equal(a.update({...s(700),screenKbps:480}).kbps,500);const p=a.update({...s(700),screenKbps:480});assert.equal(p.kbps,625);assert.equal(p.height,360);for(let i=0;i<4;i++)a.update({...s(700),screenKbps:480});assert.equal(a.exploreKbps,0);assert.ok(a.cooldown>0);});
test('exploration advances only on measured capacity and aborts under congestion',()=>{const a=new Adaptive(2);a.update(s(900,9));for(let i=0;i<4;i++)a.update({...s(700),screenKbps:480});for(let i=0;i<4;i++)a.update({...s(1000),screenKbps:620});assert.equal(a.exploreKbps,782);const p=a.update({...s(500,6),screenKbps:600});assert.equal(p.kbps,500);assert.equal(a.exploreKbps,0);});
test('no exploration for idle content or missing capacity',()=>{const a=new Adaptive(2);a.update(s(900,9));for(let i=0;i<20;i++)assert.equal(a.update({...s(700),screenKbps:100}).kbps,500);for(let i=0;i<20;i++)assert.equal(a.update({...s(undefined),screenKbps:490}).kbps,500);});

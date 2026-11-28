import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Adaptive} from './adaptive.mjs';
const s=(availableKbps,loss=0)=>({availableKbps,loss,jitter:5,rtt:30});
test('immediate fallback',()=>{const a=new Adaptive(6);assert.equal(a.update(s(900,9)).kbps,500);});
test('slow recovery',()=>{const a=new Adaptive(6);a.update(s(900,9));for(let i=0;i<7;i++)assert.equal(a.update(s(100000)).kbps,500);assert.equal(a.update(s(100000)).kbps,1000);});
test('cap',()=>{const a=new Adaptive(1);for(let i=0;i<40;i++)a.update(s(100000));assert.equal(a.profile.kbps,1000);});
test('unknown capacity',()=>{const a=new Adaptive(6);for(let i=0;i<40;i++)a.update(s(undefined));assert.equal(a.profile.kbps,5000);});
test('invalid sample',()=>{const a=new Adaptive(6);assert.equal(a.update(s(0,NaN)).kbps,5000);});

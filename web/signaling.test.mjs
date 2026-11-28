import test from 'node:test';
import assert from 'node:assert/strict';
import {Signaling,description} from './signaling.mjs';
const id='aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee';
test('account scoped invitation lifecycle',async()=>{
 const calls=[];const responses=[id,[{id,label:'Host'}],[{offer:'v=0 offer',answer:null}],true,[{offer:'v=0 offer',answer:'v=0 answer'}],true];
 const s=new Signaling({rpc:async(n,p)=>{calls.push([n,p]);return responses.shift();}});
 assert.equal(await s.create(' Host ','v=0 offer'),id);
 assert.equal((await s.list())[0].label,'Host');
 assert.equal((await s.read(id)).offer.type,'offer');
 await s.answer(id,'v=0 answer');
 assert.equal((await s.read(id)).answer.type,'answer');
 assert.equal(await s.cancel(id),true);
 assert.deepEqual(calls[0],['confluence_create_invite',{p_label:'Host',p_offer:'v=0 offer'}]);
});
test('expired, already answered and malformed invitations fail closed',async()=>{
 const s=new Signaling({rpc:async(n)=>n==='confluence_read_invite'?[]:false});
 assert.equal(await s.read(id),null);
 await assert.rejects(s.answer(id,'v=0 answer'),/expired/);
 await assert.rejects(s.read('invalid'),/valid invitation/);
 assert.throws(()=>description('answer','not SDP'),/Invalid/);
 assert.throws(()=>description('offer','v=0'+'x'.repeat(200000)),/Invalid/);
});

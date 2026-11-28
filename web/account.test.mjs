import test from 'node:test';
import assert from 'node:assert/strict';
import {Account,certificateFingerprint,PROJECT} from './account.mjs';
import {webcrypto} from 'node:crypto';
const token={access_token:'access',refresh_token:'refresh',expires_in:60};
function mock(replies){
  const calls=[];
  return {calls,fetcher:async(url,opts)=>{calls.push({url,opts,body:JSON.parse(opts.body)});const reply=replies.shift();return {ok:reply?.ok??true,status:reply?.status??200,json:async()=>reply?.data??reply};}};
}
test('authentication, device registration and logout use scoped routes',async()=>{
 const m=mock([token,'device-id',[],true,{}]),a=new Account(m.fetcher);
 await assert.rejects(a.list(),/Sign in/);
 await a.signIn('a@example.invalid','password');
 await a.register(' Test ','AB:'.repeat(31)+'AB');
 await a.list();await a.revoke('aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee');
 await a.signOut();
 assert.equal(a.signedIn,false);
 assert.equal(m.calls[1].url,PROJECT+'/rest/v1/rpc/confluence_register_device');
 assert.deepEqual(m.calls[1].body,{p_name:'Test',p_fingerprint:'ab'.repeat(32)});
 assert.equal(m.calls[1].opts.headers.Authorization,'Bearer access');
 assert.match(m.calls[4].url,/scope=local/);
});
test('refresh before expiry and fail closed on failed refresh',async()=>{
 let now=0;const m=mock([token,{...token,access_token:'new'},[],{ok:false,status:401}]);
 const a=new Account(m.fetcher,()=>now);await a.signIn('x','y');now=40000;await a.list();
 assert.equal(m.calls[2].opts.headers.Authorization,'Bearer new');
 now=90000;await assert.rejects(a.list(),/Sign in again/);assert.equal(a.signedIn,false);
});
test('invalid inputs and only intended rpc routes',async()=>{
 const a=new Account(mock([]).fetcher);
 await assert.rejects(a.register('x','bad'),/fingerprint/);
 await assert.rejects(a.revoke('bad'),/identifier/);
 await assert.rejects(a.rpc('unrelated'),/Unsupported/);
});
test('certificate hashed locally with bounded input',async()=>{
 const data=new Uint8Array([48,2,1,0]);
 const f={size:data.length,arrayBuffer:async()=>data.buffer};
 const result=await certificateFingerprint(f,webcrypto);
 assert.equal(result.length,64);
 await assert.rejects(certificateFingerprint({size:65537},webcrypto),/maximum/);
});
test('sign-out during sign-in does not restore session',async()=>{
 let resolve;const a=new Account(()=>new Promise(r=>{resolve=r;}));
 const signing=a.signIn('x','y');a.clear();
 resolve({ok:true,json:async()=>token});await assert.rejects(signing,/cancelled/);assert.equal(a.signedIn,false);
});

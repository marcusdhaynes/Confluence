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
 assert.throws(()=>a.register('x','bad'),/fingerprint/);
 assert.throws(()=>a.revoke('bad'),/identifier/);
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

test('default fetch preserves the browser Window receiver for signup, signin and RPC',async()=>{
 const original=globalThis.fetch;
 const calls=[];
 try{
  globalThis.fetch=async function(url,opts){
   if(this!==globalThis)throw new TypeError("Failed to execute 'fetch' on 'Window': Illegal invocation");
   calls.push(url);
   return {ok:true,status:200,json:async()=>url.includes('/rest/v1/')?[]:token};
  };
  const a=new Account();
  assert.equal(await a.signUp('a@example.invalid','safe-test-password'),true);
  await a.signIn('a@example.invalid','safe-test-password');
  await a.list();
  await a.signOut();
  assert.equal(calls.length,4);
  assert.match(calls[0],/\/auth\/v1\/signup$/);
  assert.match(calls[1],/grant_type=password/);
  assert.match(calls[2],/confluence_list_devices$/);
  assert.equal(a.signedIn,false);
 }finally{globalThis.fetch=original;}
});
test('signup without an immediate session asks for confirmation',async()=>{
 const a=new Account(mock([{id:'test-user'}]).fetcher);
 assert.equal(await a.signUp('a@example.invalid','safe-test-password'),false);
 assert.equal(a.signedIn,false);
});
test('auth errors are actionable without exposing server details',async()=>{
 const a=new Account(mock([{ok:false,status:400,data:{error_code:'email_not_confirmed'}}]).fetcher);
 await assert.rejects(a.signIn('a@example.invalid','test'),/Confirm your email/);
});

test('confirmed signup code exchanges for a session and reload restores it',async()=>{const memory=new Map();const storage={getItem:k=>memory.get(k),setItem:(k,v)=>memory.set(k,v),removeItem:k=>memory.delete(k)};const m=mock([token,{...token,access_token:'new',refresh_token:'rotated'},{}]);const a=new Account(m.fetcher,Date.now,storage);await a.exchangeCode('code','verifier');assert.equal(a.signedIn,true);assert.deepEqual(m.calls[0].body,{auth_code:'code',code_verifier:'verifier'});const b=new Account(m.fetcher,Date.now,storage);assert.equal(await b.restore(),true);assert.equal(memory.get('confluence.session.v1'),'rotated');await b.signOut();assert.equal(memory.size,0);});
test('signup supplies one verification redirect and PKCE challenge',async()=>{const m=mock([{id:'new'}]);const a=new Account(m.fetcher);assert.equal(await a.signUp('x@example.invalid','long-enough',{redirectTo:'https://example.invalid/app/',challenge:'challenge',name:'Name'}),false);assert.match(m.calls[0].url,/redirect_to=/);assert.equal(m.calls[0].body.code_challenge_method,'s256');assert.equal(m.calls[0].body.data.display_name,'Name');});

test('OAuth URL is restricted to supported providers, uses PKCE and least privileges',async()=>{const {oauthURL,SOCIAL_PROVIDERS}=await import('./account.mjs');for(const p of SOCIAL_PROVIDERS){const u=new URL(oauthURL(p,'https://example.com/Confluence/','a'.repeat(43)));assert.equal(u.pathname,'/auth/v1/authorize');assert.equal(u.searchParams.get('provider'),p);assert.equal(u.searchParams.get('code_challenge_method'),'s256');assert.equal(u.searchParams.get('redirect_to'),'https://example.com/Confluence/');}assert.throws(()=>oauthURL('other','https://example.com/','a'.repeat(43)));assert.throws(()=>oauthURL('google','https://example.com/','bad'));});

test('Confluence uses the central identity authority and app-local session namespace',async()=>{const {SomnielIdentity,PROJECT:centralProject}=await import('./somniel-identity.mjs');assert.equal(PROJECT,centralProject);assert.ok(new Account() instanceof SomnielIdentity);const m=mock([token]);const a=new SomnielIdentity(m.fetcher);await a.signIn('test@example.invalid','test');await assert.rejects(a.rpc('confluence_list_devices'),/Unsupported/);});


test('all six permission-based screen request RPCs are available through canonical account',async()=>{const names=['create','list','read','offer','answer','cancel'];const m=mock([token,...names.map(()=>true)]),a=new Account(m.fetcher);await a.signIn('x','y');for(const n of names)await a.rpc('confluence_screen_request_'+n,{});assert.deepEqual(m.calls.slice(1).map(c=>c.url.split('/').pop()),names.map(n=>'confluence_screen_request_'+n));await assert.rejects(a.rpc('unrelated'),/Unsupported/);});

test('persistent access uses scoped RPCs independently of input permissions',async()=>{const m=mock([token,[],true]),a=new Account(m.fetcher);await a.signIn('x','y');await a.rpc('confluence_contacts_v2');await a.rpc('confluence_save_screen_access',{p_id:'12345678-1234-1234-1234-123456789abc',p_enabled:true});assert.equal(m.calls[2].body.p_enabled,true);});

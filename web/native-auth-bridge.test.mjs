import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {CALLBACK,LAUNCH,PROJECT,MARKER,nativeLaunch,nativeReturn} from './native-auth-bridge.mjs';
const storage=()=>{const m=new Map();return {getItem:k=>m.get(k)??null,setItem:(k,v)=>m.set(k,v),removeItem:k=>m.delete(k)}};
const n='n'.repeat(32),c='c'.repeat(43);
const request=p=>LAUNCH+'#'+new URLSearchParams({provider:p,nonce:n,challenge:c});
test('both official native providers use fixed registered exact callback and S256; no secret enters browser storage',()=>{
 for(const provider of ['google','custom:telegram']){
  const s=storage(),out=new URL(nativeLaunch(request(provider),s,1000)),marker=JSON.parse(s.getItem(MARKER));
  assert.equal(out.origin+out.pathname,PROJECT+'/auth/v1/authorize');
  assert.deepEqual(Object.fromEntries(out.searchParams),{provider,redirect_to:CALLBACK,code_challenge:c,code_challenge_method:'s256'});
  assert.deepEqual(marker,{nonce:n,provider,started:1000});
  const result=nativeReturn(CALLBACK+'?code=synthetic-code',s,1001);
  assert.equal(result.uri,'com.somniel.confluence://auth/return?nonce='+n+'&code=synthetic-code');
  assert.equal(result.error,false);assert.equal(s.getItem(MARKER),null);assert.equal(nativeReturn(CALLBACK+'?code=replay',s,1002),null);
 }
});
test('wrong origin, duplicate launch, unsupported provider, callback duplication, fragment tokens, expiry, cancellation are handled safely',()=>{
 for(const url of [request('apple'),request('google')+'&nonce='+n,request('google').replace('https://','http://'),request('google').replace('/Confluence/','/Other/'),LAUNCH+'?x=1#nonce='+n]){
  const s=storage();assert.throws(()=>nativeLaunch(url,s,100));assert.equal(s.getItem(MARKER),null);
 }
 const s=storage();nativeLaunch(request('google'),s,100);
 assert.equal(nativeReturn('https://elsewhere.invalid/?code=x',s,101),null);assert.ok(s.getItem(MARKER));
 assert.equal(nativeReturn(CALLBACK+'?code=x&code=y',s,101).uri,'com.somniel.confluence://auth/return?nonce='+n+'&error=cancelled');
 nativeLaunch(request('google'),s,100);assert.equal(nativeReturn(CALLBACK+'#access_token=private',s,101).uri,'com.somniel.confluence://auth/return?nonce='+n+'&error=cancelled');
 nativeLaunch(request('google'),s,100);assert.deepEqual(nativeReturn(CALLBACK+'?code=x',s,300101),{error:true});
 nativeLaunch(request('google'),s,100);assert.equal(nativeReturn(CALLBACK+'?error=access_denied&error_description=x',s,101).error,true);
 assert.equal(nativeReturn(CALLBACK+'?code=ordinary-web-flow',storage(),101),null);
});
test('static native presentation is canonical snapshot, only two qualified action markers, no network scripts/credential form',()=>{
 const h=readFileSync(new URL('../android/app/src/main/assets/native-somniel-login.html',import.meta.url),'utf8');
 assert.match(h,/data-somniel-panel-version="1.10.1"/);
 assert.match(h,/efc3e31bf4e39e5d5c11d12140351890f352f742/);
 assert.doesNotMatch(h,/<script|<form|<input[^>]+type="(?:email|password)"|<iframe/i);
 for(const marker of ['GOOGLE_OPEN','GOOGLE_CLOSE','TELEGRAM_OPEN','TELEGRAM_CLOSE','NATIVE_STATUS'])assert.equal(h.split('<!--'+marker+'-->').length,2);
 assert.match(h,/id="keepSignedIn" type="checkbox" disabled/);
 assert.match(h,/id="connectShellagram" type="checkbox" disabled/);
 assert.match(h,/leaving the app clears|Leaving the app clears/);
 assert.match(h,/default-src 'none'/);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import { Account, PROJECT } from './account.mjs';
import { PROVIDER_AVAILABILITY_URL } from './somniel-identity.mjs';

test('provider policy enables custom Telegram only when explicitly configured and keeps Google live', async () => {
  let policy={schemaVersion:1,disabled:[],enabledCustom:['custom:telegram']},clock=10;
  const seen=[];
  const account=new Account(async(url,options)=>{
    seen.push({url,options});
    return {ok:true,url,json:async()=>({external:{google:true,'custom:telegram':false}}),text:async()=>JSON.stringify(policy)};
  },()=>clock++);
  let flags=await account.providers();
  assert.equal(flags.google,true);assert.equal(flags['custom:telegram'],true);
  policy={schemaVersion:1,disabled:['google'],enabledCustom:[]};
  flags=await account.providers();
  assert.equal(flags.google,false);assert.equal(flags['custom:telegram'],false);
  assert.equal(seen[0].url,PROJECT+'/auth/v1/settings');
  assert.equal(seen[1].url,PROVIDER_AVAILABILITY_URL+'?v=10');
  assert.equal(seen[3].url,PROVIDER_AVAILABILITY_URL+'?v=11');
  assert.ok(seen.every(({options})=>options.cache==='no-store'&&options.credentials==='omit'&&options.redirect==='error'));
});
test('unreachable, redirected and malformed policy fail closed', async()=>{
  for(const response of [
    {ok:false}, {ok:true,url:'https://example.invalid/'},
    {ok:true,text:async()=>'{"schemaVersion":1,"disabled":[],"enabledCustom":[],"disabled":[]}'},
  ]) {
    const account=new Account(async url=>url.startsWith(PROJECT)?{ok:true,json:async()=>({external:{google:true}})}:response,()=>1);
    assert.ok(Object.values(await account.providers()).every(v=>v===false));
  }
});

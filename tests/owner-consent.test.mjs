import test from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs';import {oauthURL} from '../web/somniel-identity.mjs';
const read=p=>fs.readFileSync(new URL('../'+p,import.meta.url),'utf8');
test('optional Telegram identity scope is exact and other providers unaffected',()=>{
 const target='https://marcusdhaynes.github.io/Confluence/',c='a'.repeat(43);
 assert.equal(new URL(oauthURL('custom:telegram',target,c)).searchParams.get('scopes'),null);
 assert.equal(new URL(oauthURL('custom:telegram',target,c,{ownerConsent:true})).searchParams.get('scopes'),'openid profile');
 assert.equal(new URL(oauthURL('google',target,c,{ownerConsent:true})).searchParams.get('scopes'),null);
});
test('qualified callback, trusted click and own PKCE only',()=>{
 const b=read('web/bootstrap.mjs'),a=read('web/account-ui.mjs');
 assert.match(b,/ownerCallback='https:\/\/marcusdhaynes\.github\.io\/Confluence\/'/);
 assert.match(b,/source==='live'&&location\.origin\+location\.pathname===ownerCallback/);
 assert.match(a,/takeIntent\(b\.dataset\.provider,event\)===true/);
 assert.match(a,/await account\.exchangeCode\(code,p\.verifier\);clearPending\(\);const result=await window\.ConfluenceOwnerAdapter\?\.afterPkce/);
 assert.match(a,/if\(restored\)await window\.ConfluenceOwnerAdapter\.completeOwnerReturn\(url\.href\)/);
 assert.match(b,/i\.name='launch';i\.value=launch/);
});
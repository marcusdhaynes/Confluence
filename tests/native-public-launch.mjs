import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {randomBytes,createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
const home='https://marcusdhaynes.github.io/Confluence/', launch=home+'native-auth-launch.html', project='https://tbrqqjrzknhdnwcpkqro.supabase.co';
for(const name of ['native-auth-launch.html','native-auth-launch.mjs','native-auth-bridge.mjs','bootstrap.mjs','index.html']){
 const live=await fetch(home+name+'?qualify=87bc46de65e0',{cache:'no-store',redirect:'error'});
 assert.equal(live.status,200);assert.deepEqual(Buffer.from(await live.arrayBuffer()),await readFile(new URL('../web/'+name,import.meta.url)));
 console.log('LIVE EXACT',name);
}
const browser=await chromium.launch({headless:true});
try{
 for(const [provider,expected] of [['google','accounts.google.com'],['custom:telegram','oauth.telegram.org']]){
  const ctx=await browser.newContext({serviceWorkers:'block'});const page=await ctx.newPage();
  const nonce=randomBytes(24).toString('base64url'),challenge=createHash('sha256').update(randomBytes(32).toString('base64url')).digest('base64url');
  let start,official,status,redirect;
  page.on('request',r=>{try{const u=new URL(r.url());if(u.origin===project&&u.pathname==='/auth/v1/authorize')start=Object.fromEntries(u.searchParams);if(u.hostname===expected||provider==='custom:telegram'&&u.hostname.endsWith('.telegram.org'))official={host:u.hostname,path:u.pathname}}catch{}});
  page.on('response',async r=>{try{const u=new URL(r.url());if(u.origin===project&&u.pathname==='/auth/v1/authorize'){status=r.status();const loc=await r.headerValue('location');if(loc){const d=new URL(loc);redirect={host:d.hostname,path:d.pathname}}}}catch{}});
  try{
   await page.goto(launch+'#'+new URLSearchParams({nonce,challenge,provider}),{waitUntil:'commit',timeout:60000}).catch(e=>{if(!String(e).includes('ERR_ABORTED'))throw e});
   const deadline=Date.now()+60000;while((!official||!redirect)&&Date.now()<deadline)await new Promise(r=>setTimeout(r,250));
   assert.ok(start,'actual live authorization start not observed');assert.deepEqual(start,{provider,redirect_to:home,code_challenge:challenge,code_challenge_method:'s256'});
   assert.ok(official&&redirect&&[302,303,307].includes(status),'actual official provider redirect missing');
   assert.ok(redirect.host===expected||provider==='custom:telegram'&&redirect.host.endsWith('.telegram.org'));
   console.log('LIVE official provider launch',provider,redirect.host,redirect.path,'HTTP',status,'official navigation observed',official.host);
   // No credentials entered; return a synthetic value to the actual live app
   // boundary in the same fresh tab. The native app's verifier never exists here.
   // Real providers often redirect from authorization to a sign-in identifier
   // page. Settle those real redirects before simulating a return; no credentials.
   await page.waitForURL(u=>u.hostname===official.host,{waitUntil:'domcontentloaded',timeout:30000}).catch(()=>{});
   await page.waitForTimeout(1200);
   let returned=false;
   for(let attempt=0;attempt<4&&!returned;attempt++){
    try{
     await page.goto(home+'?code=synthetic-public-qualification',{waitUntil:'commit',timeout:60000});returned=true;
    }catch(e){
     const msg=String(e);if(msg.includes('ERR_ABORTED')){returned=true;break}
     if(!msg.includes('interrupted by another navigation'))throw Error('Public synthetic return navigation failed');
     await page.waitForTimeout(1200);
    }
   }
   assert.ok(returned,'Public provider navigation did not settle');
   const link=page.getByRole('link',{name:'Open Confluence'});await link.waitFor({timeout:20000});
   assert.equal(await link.getAttribute('href'),'com.somniel.confluence://auth/return?nonce='+nonce+'&code=synthetic-public-qualification');
   assert.equal(await page.evaluate(()=>sessionStorage.getItem('confluence.native.oauth.v1')),null);assert.equal(new URL(page.url()).search,'');assert.equal(await page.locator('#somnielLoginMount').count(),0);
   assert.equal(await page.evaluate(async url=>{const m=await import(url);return m.nativeReturn(url.replace('native-auth-bridge.mjs','')+'?code=synthetic-replay',sessionStorage)===null},home+'native-auth-bridge.mjs'),true);
   console.log('LIVE one-use app-only return',provider,'correct custom URI, marker cleared, replay denied, no normal or shared account UI');
  }finally{await ctx.close()}
 }
}finally{await browser.close()}

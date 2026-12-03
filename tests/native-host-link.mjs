import {chromium} from 'playwright';
import assert from 'node:assert/strict';
const browser=await chromium.launch({headless:true});
const base='http://localhost:8000/';
const account={access_token:'test-access',refresh_token:'test-refresh',expires_in:3600};
async function setup({failRemember=0}={}){
 const context=await browser.newContext({viewport:{width:1500,height:1000}});
 const proofs=new Set(),links=new Set(),errors=[];
 await context.route('https://*.supabase.co/**',async route=>{
  const req=route.request(),url=new URL(req.url()),headers={'access-control-allow-origin':'*','access-control-allow-headers':'apikey,authorization,content-type','access-control-allow-methods':'GET,POST,OPTIONS'};
  if(req.method()==='OPTIONS')return route.fulfill({status:204,headers});
  const action=url.pathname.split('/').pop(),body=req.method()==='POST'?req.postDataJSON():{};
  let data=[];
  if(action==='settings')data={external:{google:true}};
  else if(action==='token')data=account;
  else if(action==='user')data={id:'host-link-test-owner',email:'owner@test.invalid'};
  else if(action==='somniel_usernames')data=[{username:'host_link_owner'}];
  else if(action==='confluence_native_link'){
   if(body.p_action==='remember'){if(failRemember-->0)return route.fulfill({status:503,headers,contentType:'application/json',body:JSON.stringify({message:'temporary host-link outage'})});assert.equal(req.headers().authorization,'Bearer test-access');assert.match(body.p_proof,/^[a-f0-9]{64}$/);proofs.add(body.p_proof);data=true;}
   else if(body.p_action==='link'){assert.equal(req.headers().authorization,undefined);assert.match(body.p_challenge,/^[a-f0-9]{64}$/);data=proofs.has(body.p_proof);if(data)links.add(body.p_challenge);}
   else if(body.p_action==='forget'){proofs.delete(body.p_proof);data=true;}
   assert.ok(!JSON.stringify(body).includes('test-refresh'),'no full login credential in host-link RPC');
  }
  await route.fulfill({status:200,headers,contentType:'application/json',body:JSON.stringify(data)});
 });
 context.on('page',page=>page.on('pageerror',e=>errors.push(e.message)));
 return {context,proofs,links,errors};
}
try{
 const {context,proofs,links,errors}=await setup();
 const page=await context.newPage();await page.addInitScript(()=>sessionStorage.setItem('confluence.session.v1','test-refresh'));
 await page.goto(base+'#workspace');
 const proofDeadline=Date.now()+15000;while(!proofs.size&&Date.now()<proofDeadline)await new Promise(r=>setTimeout(r,100));assert.equal(proofs.size,1);
 await page.waitForFunction(async()=>{try{return await new Promise(resolve=>{const r=indexedDB.open('confluence-host-link-v1',1);r.onerror=()=>resolve(false);r.onsuccess=()=>{const db=r.result;if(!db.objectStoreNames.contains('records')){db.close();resolve(false);return;}const tx=db.transaction('records','readonly'),get=tx.objectStore('records').get('proof');get.onsuccess=()=>{const ok=!!get.result?.proof;db.close();resolve(ok);};get.onerror=()=>resolve(false);};});}catch{return false;}});
 assert.equal(proofs.size,1);await page.close();
 const probe=await context.newPage(),challenge='a'.repeat(64);
 await probe.goto(base+'native-link.html#'+challenge);
 await probe.waitForFunction(()=>document.documentElement.dataset.linkResult==='linked');
 assert.ok(links.has(challenge));assert.deepEqual(errors,[]);await context.close();
 console.log('PASS: existing web sign-in links native host after the app tab closes, without copying account tokens');
 const signedOut=await setup({failRemember:1}),empty=await signedOut.context.newPage();
 await empty.goto(base+'native-link.html#'+'b'.repeat(64));
 await empty.waitForFunction(()=>document.documentElement.dataset.linkResult==='login-required');
 const login=await signedOut.context.newPage(),pending='c'.repeat(64);
 await login.goto(base+'?host_link='+pending+'#account');
 await login.waitForFunction(()=>{const button=document.querySelector('#accountLogin');return !!button&&!button.disabled&&sessionStorage.getItem('confluence.native-link.pending')!==null;},{},{timeout:20000});
 await login.locator('#accountEmail').fill('owner@test.invalid');
 await login.locator('#accountPassword').fill('test-password');
 await login.locator('#accountLogin').click();
 const deadline=Date.now()+45000;while(!signedOut.links.has(pending)&&Date.now()<deadline)await new Promise(r=>setTimeout(r,100));
 if(!signedOut.links.has(pending))console.error('Host link failure',JSON.stringify({proofCount:signedOut.proofs.size,errors:signedOut.errors,member:await login.locator('#memberMessage').textContent(),account:await login.locator('#accountStatus').textContent(),hash:await login.evaluate(()=>location.hash),pending:await login.evaluate(()=>!!sessionStorage.getItem('confluence.native-link.pending'))}));
 assert.ok(signedOut.links.has(pending),'web login automatically completes pending host link after transient outage');
 assert.deepEqual(signedOut.errors,[]);await signedOut.context.close();
 console.log('PASS: signed-out probe requests login and successful web login automatically links native host');
}finally{await browser.close();}

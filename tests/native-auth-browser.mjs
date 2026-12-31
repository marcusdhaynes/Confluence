import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {readFile,mkdir} from 'node:fs/promises';
import {CALLBACK,LAUNCH,PROJECT,MARKER} from '../web/native-auth-bridge.mjs';
const origin=new URL(CALLBACK).origin;
const browser=await chromium.launch({headless:true,...(process.env.CONFLUENCE_TEST_CHROMIUM?{executablePath:process.env.CONFLUENCE_TEST_CHROMIUM,args:['--no-sandbox']}:{})});
try{
 for(const provider of ['google','custom:telegram']){
  const context=await browser.newContext({serviceWorkers:'block'});
  let official=0,shared=0;
  await context.route(origin+'/**',async route=>{
   const u=new URL(route.request().url());
   if(!u.pathname.startsWith('/Confluence/')){shared++;return route.fulfill({status:403})}
   const name=u.pathname.slice('/Confluence/'.length)||'index.html';
   try{return route.fulfill({contentType:name.endsWith('.mjs')?'text/javascript':name.endsWith('.css')?'text/css':'text/html',body:await readFile(new URL('../web/'+name,import.meta.url))})}catch{return route.fulfill({status:404})}
  });
  await context.route(PROJECT+'/**',async route=>{
   const u=new URL(route.request().url());assert.equal(u.pathname,'/auth/v1/authorize');
   assert.deepEqual(Object.fromEntries(u.searchParams),{provider,redirect_to:CALLBACK,code_challenge:'c'.repeat(43),code_challenge_method:'s256'});
   official++;
   return route.fulfill({status:200,contentType:'text/html',body:'<!doctype html><script>location.replace('+JSON.stringify(CALLBACK+'?code=synthetic-callback')+')</script>'});
  });
  try{
   const page=await context.newPage(),nonce='n'.repeat(32);
   await page.goto(LAUNCH+'#'+new URLSearchParams({nonce,challenge:'c'.repeat(43),provider}),{waitUntil:'commit'}).catch(e=>{if(!String(e).includes('ERR_ABORTED'))throw e});
   const link=page.getByRole('link',{name:'Open Confluence',exact:true});await link.waitFor({timeout:15000});
   assert.equal(await link.getAttribute('href'),'com.somniel.confluence://auth/return?nonce='+nonce+'&code=synthetic-callback');
   assert.equal(await page.evaluate(k=>sessionStorage.getItem(k),MARKER),null);
   assert.equal(new URL(page.url()).search,'');
   assert.equal(official,1);assert.equal(shared,0,'native return must not load normal account/dashboard or shared messaging consent');
   console.log('PASS actual browser '+provider+' official authorization URL + one-use app-only native return; no personal sign-in');
  }finally{await context.close()}
 }
 const raw=await readFile(new URL('../android/app/src/main/assets/native-somniel-login.html',import.meta.url),'utf8');
 let html=raw;for(const [mark,id,label] of [['GOOGLE','google','Google'],['TELEGRAM','telegram','Telegram']])html=html.replace('<!--'+mark+'_OPEN-->','<a id="oauth-'+id+'" class="social-circle" role="button" aria-label="Continue with '+label+'" href="confluence-login-action://provider/'+id+'">').replace('<!--'+mark+'_CLOSE-->','</a>');
 html=html.replace('<!--NATIVE_STATUS-->','Choose an enabled provider. Approval happens in your system browser.');
 const ctx=await browser.newContext({viewport:{width:390,height:650},serviceWorkers:'block'});
 try{
  const page=await ctx.newPage();await page.route('**/*',r=>r.abort());await page.setContent(html);
  for(const width of [240,320,390,640]){
   await page.setViewportSize({width,height:650});
   assert.equal(await page.locator('#oauth-google').isVisible(),true);assert.equal(await page.locator('#oauth-telegram').isVisible(),true);
   assert.equal(await page.locator('#keepSignedIn').isDisabled(),true);assert.equal(await page.locator('#connectShellagram').isDisabled(),true);
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
   assert.ok(await page.evaluate(()=>[...document.querySelectorAll('.sl-group,.native-note')].every(e=>e.scrollWidth<=e.clientWidth+1)));
   console.log('PASS offline native current visual at '+width+'px, controls and disclosures fit');
  }
  await page.setViewportSize({width:390,height:650});await mkdir('screenshots',{recursive:true});await page.screenshot({path:'screenshots/confluence-native-login-static-current.png',fullPage:true});
 }finally{await ctx.close()}
}finally{await browser.close()}

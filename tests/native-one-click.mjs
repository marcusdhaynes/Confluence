import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {spawn} from 'node:child_process';
import {mkdtempSync,mkdirSync,existsSync,writeFileSync,readFileSync,renameSync,rmSync} from 'node:fs';
import {join,resolve,extname,sep} from 'node:path';
import {tmpdir} from 'node:os';
const fixture=mkdtempSync(join(tmpdir(),'confluence-native-acceptance-'));
const root=resolve('web'),types={'.html':'text/html','.mjs':'text/javascript','.js':'text/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml','.png':'image/png'};
const server=createServer((req,res)=>{
 try{const path=resolve(root,'.'+new URL(req.url,'http://localhost').pathname+(req.url==='/'?'index.html':''));const file=path===root?join(root,'index.html'):path;if(!file.startsWith(root+sep))throw Error('invalid path');res.writeHead(200,{'Content-Type':types[extname(file)]||'application/octet-stream'});res.end(readFileSync(file));}catch{res.writeHead(404);res.end();}
});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const url='http://127.0.0.1:'+server.address().port+'/';
const atomic=(path,value)=>{writeFileSync(path+'.tmp',value);renameSync(path+'.tmp',path);};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(check,timeout,label){const deadline=Date.now()+timeout;for(;;){if(check())return;if(nativeExit!==null)throw Error('Native fixture exited '+nativeExit+' while '+label);if(Date.now()>=deadline)throw Error(label+' timed out');await sleep(100);}}
let nativeExit=null;
const native=spawn('cargo',['test','--release','--manifest-path','native-access-extension/host/src-tauri/Cargo.toml','native_sender_twenty_one_click','--','--ignored','--nocapture'],{env:{...process.env,CONFLUENCE_NATIVE_FIXTURE_DIR:fixture},stdio:'inherit'});
native.on('exit',code=>{nativeExit=code??-1;});native.on('error',e=>{console.error(e);nativeExit=-1;});
let browser;
try{
 await until(()=>existsSync(join(fixture,'ready')),240000,'native encoder readiness');
 browser=await chromium.launch({headless:true,args:['--autoplay-policy=no-user-gesture-required']});
 const page=await browser.newPage({viewport:{width:1500,height:1000}}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{
  sessionStorage.setItem('confluence.session.v1','viewer-refresh');
  const Native=RTCPeerConnection;window.RTCPeerConnection=class extends Native{constructor(config){super({...config,iceServers:[]});}};
  window.captureCalls=0;
  Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{configurable:true,value:()=>{window.captureCalls++;throw Error('Guest must never open a screen picker');}});
 });
 const contact='12345678-1234-1234-1234-123456789abc';let granted=false,created=0,row=null,viewerDevice=null;const hostId='33333333-3333-4333-8333-000000000001',viewerId='33333333-3333-4333-8333-000000000002';
 const hostFingerprint=await (async()=>{await until(()=>existsSync(join(fixture,'host-fingerprint')),10000,'host certificate');return readFileSync(join(fixture,'host-fingerprint'),'utf8');})();
 const fingerprint=s=>s.match(/a=fingerprint:sha-256 ([0-9A-Fa-f:]+)/)?.[1].replaceAll(':','').toLowerCase();
 function createRequest(own){assert.equal(row,null,'previous session not cancelled');const n=++created;assert.ok(n<=40);const dir=join(fixture,'pass-'+n);mkdirSync(dir);row={id:'22345678-1234-1234-1234-'+String(n).padStart(12,'0'),dir,answer:null};atomic(join(dir,'request'),own?'owned-access':'authorized-access');return row.id;}
 await page.route('https://*.supabase.co/**',async route=>{
  const req=route.request(),action=new URL(req.url()).pathname.split('/').pop();
  const headers={'access-control-allow-origin':'*','access-control-allow-headers':'apikey,authorization,content-type','access-control-allow-methods':'GET,POST,OPTIONS'};
  if(req.method()==='OPTIONS')return route.fulfill({status:204,headers});
  const body=req.method()==='POST'?req.postDataJSON()||{}:{};
  let data=[];
  if(action==='token')data={access_token:'viewer-access',refresh_token:'viewer-refresh',expires_in:3600};
  else if(action==='user')data={id:'viewer',email:'viewer@test.invalid'};
  else if(action==='settings')data={external:{google:true}};
  else if(action==='somniel_usernames')data=[{username:'fixture_viewer'}];
  else if(action==='confluence_native_link'||action==='confluence_native_link_device')data=true;
  else if(action==='confluence_quick_presence')data=[{id:contact,online:true}];
  else if(action==='confluence_owned_device'){
   const op=body.p_action;if(op==='list')data=[{id:hostId,display_name:'Saved Native Device',automatic:true,online:true,host_ready:true,public_key_fingerprint:hostFingerprint},...(viewerDevice?[viewerDevice]:[])];
   else if(op==='register'){assert.match(body.p_fingerprint,/^[a-f0-9]{64}$/);assert.match(body.p_secret,/^[a-f0-9]{64}$/);viewerDevice={id:viewerId,display_name:body.p_name,automatic:true,online:true,host_ready:false,public_key_fingerprint:body.p_fingerprint,secret:body.p_secret};data=viewerId;}
   else{assert.equal(body.p_device,viewerId);assert.equal(body.p_secret,viewerDevice.secret);if(op==='presence'||op==='leave'||op==='trace')data=true;else if(op==='create'){assert.equal(body.p_target,hostId);data=createRequest(true);}else if(op==='read'){data=row&&body.p_request===row.id?{offer:existsSync(join(row.dir,'offer'))?readFileSync(join(row.dir,'offer'),'utf8'):null,answer:row.answer}:null;if(data?.offer)assert.equal(fingerprint(data.offer),hostFingerprint);}else if(op==='answer'){assert.equal(body.p_request,row.id);assert.equal(fingerprint(body.p_sdp),viewerDevice.public_key_fingerprint);row.answer=body.p_sdp;atomic(join(row.dir,'answer'),row.answer);data=true;}else if(op==='cancel'){data=!!row&&body.p_request===row.id;if(data){atomic(join(row.dir,'cancel'),'guest disconnected');row=null;}}else throw Error('unexpected operation '+op);}
  }
  else if(action==='confluence_profile')data=[{handle:'viewer',display_name:'Viewer',discoverable:true}];
  else if(action==='confluence_contacts_v3')data=[{id:contact,state:'accepted',handle:'host',display_name:'Native Host',screen_access:false,can_access:granted}];
  else if(action==='confluence_browser_request_create'){
   assert.equal(granted,true,'unapproved request');assert.equal(body.p_contact,contact);data=createRequest(false);
  }else if(action==='confluence_screen_request_read'){
   data=row&&body.p_id===row.id?[{offer:existsSync(join(row.dir,'offer'))?readFileSync(join(row.dir,'offer'),'utf8'):null,answer:row.answer}]:[];
  }else if(action==='confluence_screen_request_answer'){
   assert.ok(row&&row.id===body.p_id);assert.ok(!row.answer);row.answer=body.p_answer;
   atomic(join(row.dir,'answer'),row.answer);data=true;
  }else if(action==='confluence_screen_request_cancel'){
   data=!!row&&body.p_id===row.id;if(data){atomic(join(row.dir,'cancel'),'guest disconnected');row=null;}
  }
  await route.fulfill({status:200,headers,contentType:'application/json',body:JSON.stringify(data)});
 });
 await page.goto(url+'#workspace');
 const access=page.locator('#dashboardContacts button:has-text("Access")');
 await access.waitFor({timeout:20000});await access.click();
 await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('has not granted you Access'));
 assert.equal(created,0);granted=true; // grant is server-side; dashboard still has old cached state
 for(let pass=1;pass<=40;pass++){
  const started=Date.now();if(pass<=20)await access.click();else await page.locator('#dashboardDevices button').filter({hasText:'Saved Native Device'}).click();
  await page.waitForFunction(()=>{const v=document.querySelector('#video');return document.querySelector('#connection').textContent==='connected'&&!v.paused&&v.readyState>=2&&v.videoWidth===1920&&v.videoHeight===1080&&v.getVideoPlaybackQuality().totalVideoFrames>=3;},{},{timeout:60000}).catch(async e=>{console.error('Native viewer failed',pass,await page.locator('#status').textContent(),errors);throw e;});
  const frames=await page.locator('#video').evaluate(v=>v.getVideoPlaybackQuality().totalVideoFrames);
  await page.waitForFunction(n=>document.querySelector('#video').getVideoPlaybackQuality().totalVideoFrames>=n+24,frames,{timeout:15000});
  assert.equal(created,pass,'exactly one guest Access request per pass');
  assert.equal(await page.evaluate(()=>window.captureCalls),0);
  await page.locator('#stop').click();
  await until(()=>existsSync(join(fixture,'pass-'+pass,'done')),20000,'native disconnect');
  await page.waitForFunction(()=>document.querySelector('#connection').textContent==='Disconnected');
  console.log('PASS '+pass+'/40: '+(pass<=20?'friend':'saved device')+' one guest click, no host UI, decoded 1920x1080 video, '+(Date.now()-started)+'ms including disconnect');
 }
 assert.deepEqual(errors,[]);
 const deadline=Date.now()+20000;while(nativeExit===null&&Date.now()<deadline)await sleep(100);
 assert.equal(nativeExit,0,'native twenty-pass sender must pass');
}finally{await browser?.close();if(nativeExit===null)native.kill();server.close();try{rmSync(fixture,{recursive:true,force:true});}catch{}}

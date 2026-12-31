import {chromium,firefox,webkit} from 'playwright';
import assert from 'node:assert/strict';
const launch=engine=>engine.launch({headless:true,...(engine===chromium?{args:['--autoplay-policy=no-user-gesture-required','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',...(process.platform==='darwin'&&process.env.CONFLUENCE_GUEST_BROWSER==='webkit'?['--disable-features=WebRtcHideLocalIpsWithMdns']:[])]}: {})});
const browser=await launch(chromium);
const guestEngine=({chromium,firefox,webkit})[process.env.CONFLUENCE_GUEST_BROWSER||'chromium'];
assert.ok(guestEngine,'Unknown guest browser');
const guestBrowser=guestEngine===chromium?browser:await launch(guestEngine);
const contact='12345678-1234-1234-1234-123456789abc';let request;
let row=null,granted=false,created=0,transientReads=0,renewals=0,hostPermissionsUnavailable=false;let nativeCalls=0;const grants={host:{mic:false,camera:false,folder:false},viewer:{mic:false,camera:false,folder:false}};
const errors=[];const trace=[];const ownMode=process.env.CONFLUENCE_OWNED_DEVICES==='1';const deviceRows=new Map();let deviceRequest=null,deviceRenewals=0;
// A pass requires actual connected video within the bounded recovery window.
const ACCESS_DEADLINE=105000;
async function setup(who){
 const context=await (who==='host'?browser:guestBrowser).newContext({viewport:{width:1500,height:1000}});
 await context.addInitScript(({who,benchmark,persistentHost})=>{
  if(who==='host'&&persistentHost)document.documentElement?.setAttribute('data-confluence-browser-access-extension','4');
  sessionStorage.setItem('confluence.session.v1',who+'-refresh');
  // Real local WebRTC with deterministic local ICE, synthetic video instead of a physical display.
  const Native=window.RTCPeerConnection;
  window.rtcDiagnostic=[];
  window.RTCPeerConnection=class extends Native{constructor(config){super({...config,iceServers:[]});window.latestPeer=this;if(window.simulateStalledIce)Object.defineProperty(this,'iceGatheringState',{get:()=>this.signalingState==='closed'?'complete':'gathering'});
   const id=window.rtcDiagnostic.length;const note=(event,details={})=>{if(window.rtcDiagnostic.length<250)window.rtcDiagnostic.push({id,event,...details});};note('new');
   for(const e of ['connectionstatechange','iceconnectionstatechange','icegatheringstatechange','signalingstatechange','negotiationneeded','track'])this.addEventListener(e,()=>note(e,{connection:this.connectionState,ice:this.iceConnectionState,gathering:this.iceGatheringState,signaling:this.signalingState}));
   this.addEventListener('icecandidate',e=>note('candidate',{candidate:e.candidate?{type:e.candidate.type||null,protocol:e.candidate.protocol||null,mdns:/\.local(?:\s|$)/i.test(e.candidate.candidate||'')}:null}));
   this.addEventListener('icecandidateerror',e=>note('candidate-error',{code:e.errorCode}));
  }};
  window.captureCalls=0;
  Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{configurable:true,value:async()=>{
   window.captureCalls++;const canvas=document.createElement('canvas');canvas.width=benchmark?1280:320;canvas.height=benchmark?720:180;const ctx=canvas.getContext('2d');let i=0;
   const tick=()=>{if(benchmark){ctx.fillStyle='#18284b';ctx.fillRect(0,0,canvas.width,canvas.height);for(let j=0;j<48;j++){ctx.fillStyle='hsl('+((j*31+i*3)%360)+' 75% 55%)';ctx.fillRect((j*83+i*11)%canvas.width,(j*37+i*5)%canvas.height,96,72);}ctx.fillStyle='white';ctx.font='30px monospace';ctx.fillText('Confluence synthetic benchmark frame '+i,20,40);i++;}else{ctx.fillStyle=i++%2?'#62aaee':'#ddaacc';ctx.fillRect(0,0,320,180);}};tick();setInterval(tick,benchmark?33:100);
   return canvas.captureStream(benchmark?30:15);
  }});
 },{who,benchmark:process.env.CONFLUENCE_NETEM==='1',persistentHost:process.env.CONFLUENCE_PERSISTENT_UI==='1'});
 await context.route('https://*.supabase.co/**',async route=>{
  const req=route.request(),url=new URL(req.url()),headers={'access-control-allow-origin':'*','access-control-allow-headers':'apikey,authorization,content-type','access-control-allow-methods':'GET,POST,OPTIONS'};
  if(req.method()==='OPTIONS')return route.fulfill({status:204,headers});
  const action=url.pathname.split('/').pop(),body=req.postDataJSON()||{};
  let data=[];
  if(['confluence_screen_request_create','confluence_screen_request_list','confluence_screen_request_offer'].includes(action)){nativeCalls++;throw Error('Browser called native request route');}
  if(action==='settings')data={external:{google:true}};
  else if(action==='token')data={access_token:who+'-access',refresh_token:who+'-refresh',expires_in:3600};
  else if(action==='user')data={id:ownMode?'same-account-owner':who,email:who+'@test.invalid'};
  else if(action==='somniel_usernames')data=[{username:ownMode?'same_owner':who}];
  else if(action==='confluence_native_link'||action==='confluence_native_link_device')data=true;
  else if(action==='confluence_owned_device'){
   const op=body.p_action,dev=deviceRows.get(body.p_device);
   if(!ownMode)data=[];
   else if(op==='list')data=[...deviceRows.values()].map(({secret,...d})=>d);
   else if(op==='register'){assert.match(body.p_fingerprint,/^[a-f0-9]{64}$/);assert.match(body.p_secret,/^[a-f0-9]{64}$/);const id='33333333-3333-4333-8333-'+String(deviceRows.size+1).padStart(12,'0');deviceRows.set(id,{id,display_name:body.p_name,public_key_fingerprint:body.p_fingerprint,secret:body.p_secret,automatic:true,online:false,revoked_at:null});data=id;}
   else{if(!dev||dev.secret!==body.p_secret||dev.revoked_at)return route.fulfill({status:403,headers,contentType:'application/json',body:JSON.stringify({code:'42501'})});
    if(op==='trace'){assert.match(body.p_name,/^(click|request-created|offer-received|answer-created|answer-sent|connected|video|failed|cancelled)$/);data=true;}
    else if(op==='presence'){dev.online=true;data=true;}
    else if(op==='leave'){dev.online=false;data=true;}
    else if(op==='online'){dev.online=true;dev.host_ready=true;data=true;}
    else if(op==='offline'){dev.host_ready=false;if(deviceRequest?.host===dev.id)deviceRequest=null;data=true;}
    else if(op==='pending')data=deviceRequest?.host===dev.id&&!deviceRequest.offer?[{id:deviceRequest.id,name:'Viewer device'}]:[];
    else if(op==='create'){const target=deviceRows.get(body.p_target);assert.ok(target?.host_ready&&target.id!==dev.id);deviceRequest={id:'44444444-4444-4444-8444-'+String(++created).padStart(12,'0'),host:target.id,requester:dev.id,offer:null,answer:null};data=deviceRequest.id;}
    else if(op==='read')data=deviceRequest?.id===body.p_request&&!deviceRows.get(deviceRequest.host).revoked_at&&!deviceRows.get(deviceRequest.requester).revoked_at?{offer:deviceRequest.offer,answer:deviceRequest.answer}:null;
    else if(op==='offer'||op==='answer'){assert.equal(deviceRequest.id,body.p_request);assert.equal(dev.id,deviceRequest[op==='offer'?'host':'requester']);assert.equal(body.p_sdp.match(/a=fingerprint:sha-256 ([0-9A-Fa-f:]+)/)?.[1].replaceAll(':','').toLowerCase(),dev.public_key_fingerprint);deviceRequest[op]=body.p_sdp;data=true;}
    else if(op==='renew'){deviceRenewals++;data=true;}
    else if(op==='cancel'){if(deviceRequest?.id===body.p_request)deviceRequest=null;data=true;}
    else throw Error('unexpected owned device operation '+op);
   }
  }
  else if(action==='confluence_revoke_device'){deviceRows.get(body.p_id).revoked_at=new Date().toISOString();data=true;}
  else if(action==='confluence_quick_presence')data=[{id:contact,online:true}];
  else if(action==='confluence_profile')data=[{handle:who,display_name:who,discoverable:true}];
  else if(action==='confluence_contacts_v3'&&who==='host'&&hostPermissionsUnavailable)return route.fulfill({status:503,headers,contentType:'application/json',body:JSON.stringify({message:'temporary permissions outage'})});
  else if(action==='confluence_contacts_v3')data=[{id:contact,state:'accepted',handle:who==='host'?'viewer':'host',display_name:who==='host'?'Viewer':'Host',keyboard:false,mouse:false,gamepad:false,screen_access:who==='host'&&granted,can_access:who==='viewer'&&granted,...grants[who]}];
  else if(action==='confluence_save_permissions_v3'){assert.equal(body.p_id,contact);if(who==='host')granted=body.p_screen;grants[who]={mic:body.p_mic,camera:body.p_camera,folder:body.p_folder};data=true;}
  else if(action==='confluence_save_screen_access'){assert.equal(who,'host');assert.equal(body.p_id,contact);granted=body.p_enabled;data=true;}
  else if(action==='confluence_browser_request_create'){assert.equal(granted,true);assert.equal(who,'viewer');assert.equal(body.p_contact,contact);created++;request='22345678-1234-1234-1234-'+String(created).padStart(12,'0');row={offer:null,answer:null};data=request;}
  else if(action==='confluence_browser_request_list')data=row&&!row.answer?[{id:request,contact_id:contact,incoming:who==='host',requester_name:'Viewer',has_offer:!!row.offer}]:[];
  else if(action==='confluence_screen_request_read'){if(who==='viewer'&&transientReads>0){transientReads--;return route.fulfill({status:503,headers,contentType:'application/json',body:JSON.stringify({message:'temporary service unavailable'})});}data=row&&body.p_id===request?[row]:[];}
  else if(action==='confluence_browser_request_offer'){assert.equal(who,'host');if(row&&body.p_id===request&&!row.offer){row.offer=body.p_offer;data=true;}else data=false;}
  else if(action==='confluence_screen_request_answer'){assert.equal(who,'viewer');if(row?.offer&&body.p_id===request&&!row.answer){row.answer=body.p_answer;data=true;}else data=false;}
  else if(action==='confluence_browser_session_renew'){assert.equal(who,'host');assert.equal(body.p_id,request);data=!!row?.answer&&granted;if(data)renewals++;}
  else if(action==='confluence_screen_request_cancel'){data=!!row&&body.p_id===request;if(data)row=null;}
  if(/request_(create|offer|answer|cancel)$/.test(action))trace.push({who,action,id:body.p_id||data,ok:typeof data==='boolean'?data:undefined});await route.fulfill({status:200,headers,contentType:'application/json',body:JSON.stringify(data)});
 });
 const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
 await page.goto('http://localhost:8000/#workspace');await page.locator('#dashboardContacts button:has-text("Access")').waitFor({timeout:15000});return page;
}
try{
 const host=await setup('host'),viewer=await setup('viewer');
 if(ownMode){
  for(const [page,name] of [[host,'Host device'],[viewer,'Viewer device']]){
   await page.evaluate(()=>location.hash='devices');
   await page.locator('#deviceName').fill(name);
   await page.locator('#deviceAdd').click();
   await page.waitForFunction(()=>document.querySelector('#deviceAdd').textContent==='This device registered');
  }
  assert.equal(deviceRows.size,2);assert.equal(granted,false);assert.equal(await host.evaluate(()=>window.captureCalls),0);
  await host.evaluate(()=>location.hash='settings');
  await host.locator('#browserAccessEnable').click();
  await host.waitForFunction(()=>document.querySelector('#browserAccessState').textContent.includes('Ready for one-click'));
  const deadline=Date.now()+12000;while(![...deviceRows.values()].some(d=>d.display_name==='Host device'&&d.host_ready)&&Date.now()<deadline)await new Promise(r=>setTimeout(r,100));
  assert.ok([...deviceRows.values()].some(d=>d.display_name==='Host device'&&d.host_ready));
  await viewer.locator('#deviceRefresh').click();
  await viewer.evaluate(()=>location.hash='workspace');await viewer.evaluate(stalled=>{window.simulateStalledIce=stalled;window.addEventListener('confluence-first-frame',e=>{window.firstFrameMs=e.detail.elapsedMs;window.firstFrameStages=e.detail.stages;},{once:true});window.addEventListener('confluence-first-presented',e=>{window.firstPresentedMs=e.detail.elapsedMs;},{once:true});},process.env.CONFLUENCE_STALLED_ICE==='1');await viewer.locator('#quickConnect').click();const accessStarted=performance.now();await viewer.locator('#quickTargets button').filter({hasText:'Host device'}).click();assert.equal(await viewer.locator('#connectionDialog').isVisible(),false);
  await viewer.waitForFunction(()=>document.querySelector('#connection').textContent==='connected'&&document.querySelector('#video').videoWidth>0,{},{timeout:105000}).catch(async error=>{
    const summary=async page=>page.evaluate(async()=>{
      const peer=window.latestPeer,v=document.querySelector('#video');
      const states=peer?{connection:peer.connectionState,ice:peer.iceConnectionState,gathering:peer.iceGatheringState,signaling:peer.signalingState}:null;
      const stats=peer?Array.from((await peer.getStats()).values()).filter(x=>['candidate-pair','inbound-rtp','outbound-rtp','transport','codec'].includes(x.type)).map(x=>Object.fromEntries(Object.entries(x).filter(([k])=>['type','state','nominated','bytesSent','bytesReceived','packetsSent','packetsReceived','framesDecoded','framesEncoded','mimeType','candidatePairState','dtlsState','iceState','kind','mediaType'].includes(k)))):[];
      return {status:document.querySelector('#status').textContent,connection:document.querySelector('#connection').textContent,width:v.videoWidth,height:v.videoHeight,ready:v.readyState,paused:v.paused,src:!!v.srcObject,states,stats,events:window.rtcDiagnostic};
    });
    console.log('OWNED ACCESS FAILURE',JSON.stringify({created,errors,deviceRenewals,hasOffer:!!deviceRequest?.offer,hasAnswer:!!deviceRequest?.answer,host:await summary(host),viewer:await summary(viewer)}));throw error;
  });
  const firstFrameMs=await viewer.evaluate(()=>window.firstFrameMs);
  if(await viewer.evaluate(()=>typeof document.querySelector('#video').requestVideoFrameCallback==='function'))await viewer.waitForFunction(()=>Number.isFinite(window.firstPresentedMs),{},{timeout:5000});assert.ok(Number.isFinite(firstFrameMs)&&firstFrameMs>=0,'must record decoded first frame latency');console.log('FIRST_FRAME',JSON.stringify({browser:process.env.CONFLUENCE_GUEST_BROWSER||'chromium',elapsedMs:firstFrameMs,stages:await viewer.evaluate(()=>window.firstFrameStages),firstPresentedMs:await viewer.evaluate(()=>window.firstPresentedMs??null),observedMs:performance.now()-accessStarted}));const budgetMs=process.env.CONFLUENCE_STALLED_ICE==='1'?5000:2500;assert.ok(firstFrameMs<budgetMs,'local synthetic first video must arrive within '+budgetMs+' ms');const presented=await viewer.evaluate(()=>window.firstPresentedMs);if(Number.isFinite(presented))assert.ok(presented<budgetMs+1000,'first rendered video exceeds startup budget');assert.equal(created,1,'speed regression must not rely on retry');
  assert.equal(granted,false);assert.equal(await host.evaluate(()=>window.captureCalls),1);assert.equal(await viewer.evaluate(()=>window.captureCalls),0);
  const leaseDeadline=Date.now()+12000;while(!deviceRenewals&&Date.now()<leaseDeadline)await new Promise(r=>setTimeout(r,100));assert.ok(deviceRenewals);
  const target=[...deviceRows.values()].find(d=>d.display_name==='Host device');target.revoked_at=new Date().toISOString();
  await host.waitForFunction(()=>document.querySelector('#connection').textContent==='Disconnected',{},{timeout:15000});
  assert.deepEqual(errors,[]);console.log('PASS: two automatically registered own-account browser devices connected using real WebRTC certificates, no friend grants, lease renewal and revocation');
 }else{
 if(process.env.CONFLUENCE_PERSISTENT_UI==='1')await host.evaluate(()=>document.documentElement.dataset.confluenceBrowserAccessExtension='4');
 await viewer.locator('#dashboardContacts button:has-text("Access")').click();await viewer.waitForFunction(()=>document.querySelector('#status').textContent.includes('has not granted you Access'));assert.equal(created,0);assert.equal(await host.evaluate(()=>window.captureCalls),0);console.log('PASS: unapproved friend cannot initiate connection');
 // Save real standing permissions using the browser UI, once for each friend.
 for(const [p,who] of [[host,'host'],[viewer,'viewer']]){
  await p.locator('#dashboardContacts button:has-text("Permissions")').click();
  await p.locator('#permissionEditor').waitFor({state:'visible'});
  for(const k of (who==='host'?['screen_access','mic','camera','folder']:['mic','camera']))await p.locator('#dashPerm-'+k).check();
  await p.locator('#dashSavePermissions').click();
  await p.waitForFunction(()=>document.querySelector('#status').textContent.includes('Permissions saved until revoked'));
 }
 assert.equal(granted,true);assert.deepEqual(grants.host,{mic:true,camera:true,folder:true});assert.deepEqual(grants.viewer,{mic:true,camera:true,folder:false});
 if(process.env.CONFLUENCE_PERSISTENT_UI==='1'){assert.equal(await host.evaluate(()=>window.captureCalls),0);await host.waitForFunction(()=>document.querySelector('#privilegeCaptureState').textContent.includes('Persistent Minternet hosting'));assert.equal(granted,true);console.log('PASS: persistent host companion saves privilege without invoking browser capture');}else{
 await host.waitForFunction(()=>document.querySelector('#browserAccessState').textContent.includes('Ready for one-click'));
 assert.equal(await host.evaluate(()=>window.captureCalls),1,'saving host privilege starts capture directly without Settings');
 assert.equal(await host.locator('#browserAccessContact').count(),0);
 console.log('PASS: host privilege save alone brings capture online');
 if(process.env.CONFLUENCE_NETEM!=='1'){
  hostPermissionsUnavailable=true;
  await host.waitForFunction(()=>document.querySelector('#browserAccessState').textContent.includes('temporarily suspended'),{},{timeout:15000});
  hostPermissionsUnavailable=false;
  await host.waitForFunction(()=>document.querySelector('#browserAccessState').textContent.includes('Ready for one-click'),{},{timeout:15000});
  assert.equal(await host.evaluate(()=>window.captureCalls),1,'revalidated host must not require another screen selection');
  console.log('PASS: browser host automatically resumed after permission-service outage, without another host action');
 }
 await viewer.evaluate(()=>location.hash='settings');await viewer.locator('#diagnosticsOpen[data-ready="true"]').click();await viewer.locator('#diagnosticsStart').click();await viewer.locator('#diagnosticsClose').click();
 const simulateInitialFailure=process.env.CONFLUENCE_NETEM!=='1';
 if(simulateInitialFailure)transientReads=1;
 if(simulateInitialFailure)await viewer.evaluate(()=>{const proto=RTCPeerConnection.prototype,original=proto.createAnswer;proto.createAnswer=async function(...args){proto.createAnswer=original;throw Error('ICE gathering timed out; simulated first handshake failure');};});
 await viewer.evaluate(()=>location.hash='workspace');await viewer.locator('#dashboardContacts button:has-text("Access")').click();
 await viewer.waitForFunction(()=>document.querySelector('#connection').textContent==='connected'&&document.querySelector('#video').videoWidth>0,{},{timeout:ACCESS_DEADLINE}).catch(async e=>{console.log('INITIAL ACCESS FAILURE',JSON.stringify({created,trace,errors,viewer:await viewer.locator('#status').textContent(),viewerConnection:await viewer.locator('#connection').textContent(),host:await host.locator('#status').textContent(),hostConnection:await host.locator('#connection').textContent(),offer:!!row?.offer,answer:!!row?.answer}));throw e;});
 const firstCreated=created;console.log('PASS: one-click connection with video after bounded initial retry');assert.ok(simulateInitialFailure?created>=2&&created<=3:created>=1&&created<=3,'one explicit Access must connect within its initial retry budget');assert.equal(transientReads,0,'temporary signaling failure was exercised');assert.equal(await host.evaluate(()=>window.captureCalls),1);assert.equal(await viewer.evaluate(()=>window.captureCalls),0);
 assert.equal(await host.locator('#browserScreenRequestDialog').count(),0);
 if(process.env.CONFLUENCE_NETEM!=='1'){const deadline=Date.now()+12000;while(!renewals&&Date.now()<deadline)await new Promise(r=>setTimeout(r,100));assert.ok(renewals>0,'established host renews its authorized lease');console.log('PASS: host renews active authorized session');}
 if(process.env.CONFLUENCE_NETEM==='1'){const {runNetworkBenchmark}=await import('./browser-network-benchmark.mjs');await runNetworkBenchmark(host,viewer);await viewer.locator('#stop').click();}else{
 await host.evaluate(()=>location.hash='workspace');await host.locator('#sessionMic').waitFor({state:'visible'});
 await viewer.locator('#sessionMic').click();await viewer.waitForFunction(()=>document.querySelector('#sessionMic').getAttribute('aria-pressed')==='true');
 await host.waitForFunction(()=>!!document.querySelector('#remoteMic').srcObject);
 await viewer.locator('#sessionCamera').click();await viewer.waitForFunction(()=>document.querySelector('#sessionCamera').getAttribute('aria-pressed')==='true');
 await host.waitForFunction(()=>document.querySelector('#remoteCamera').videoWidth>0);
 await viewer.locator('#sessionCamera').click();await host.waitForFunction(()=>!document.querySelector('#remoteCamera').srcObject);
 await viewer.locator('#sessionMic').click();await host.waitForFunction(()=>!document.querySelector('#remoteMic').srcObject);
 await host.locator('#sessionMic').click();await viewer.waitForFunction(()=>!!document.querySelector('#remoteMic').srcObject);await host.locator('#sessionMic').click();await viewer.waitForFunction(()=>!document.querySelector('#remoteMic').srcObject);
 await host.locator('#sessionCamera').click();await viewer.waitForFunction(()=>document.querySelector('#remoteCamera').videoWidth>0);assert.ok(await viewer.locator('#video').evaluate(v=>v.videoWidth>0));await host.locator('#sessionCamera').click();await viewer.waitForFunction(()=>!document.querySelector('#remoteCamera').srcObject);
 await viewer.locator('#sessionFiles').click();await viewer.locator('#fileChoose').setInputFiles({name:'browser-check.txt',mimeType:'text/plain',buffer:Buffer.from('Confluence browser file transfer')});
 await host.waitForFunction(()=>document.querySelector('#fileStatus').textContent.includes('SHA-256 verified'));
 await viewer.waitForFunction(()=>document.querySelector('#fileStatus').textContent.includes('integrity verified'));
 assert.equal(await host.locator('#fileDialog').evaluate(e=>e.open),false,'authorized transfer never opens approval modal');
 const received=await host.locator('#fileDownloads a').evaluate(async a=>await (await fetch(a.href)).text());assert.equal(received,'Confluence browser file transfer');
 // Exercise a multi-chunk transfer while actual screen frames continue.
 const payload=Buffer.alloc(512*1024,0x5a);
 const beforeFrames=await viewer.locator('#video').evaluate(v=>v.getVideoPlaybackQuality().totalVideoFrames);
 await viewer.locator('#fileChoose').setInputFiles({name:'paced.bin',mimeType:'application/octet-stream',buffer:payload});
 await viewer.waitForFunction(()=>document.querySelector('#fileStatus').textContent.includes('integrity verified'),{},{timeout:45000});
 await host.locator('#fileDownloads a[download="paced.bin"]').waitFor({state:'attached',timeout:45000});
 const verified=await host.locator('#fileDownloads a[download="paced.bin"]').evaluate(async a=>{const b=new Uint8Array(await (await fetch(a.href)).arrayBuffer());return b.length===524288&&b.every(x=>x===0x5a);});
 assert.ok(verified);await viewer.waitForFunction(n=>document.querySelector('#video').getVideoPlaybackQuality().totalVideoFrames>n,beforeFrames);
 await viewer.waitForFunction(()=>document.querySelector('#stats').textContent.includes('Playout '));console.log('PASS: paced multi-chunk file transfer with ongoing screen playback and playout telemetry',await viewer.locator('#stats').textContent());
 await host.locator('#sessionFiles').click();await host.locator('#fileChoose').setInputFiles({name:'decline-test.txt',mimeType:'text/plain',buffer:Buffer.from('decline')});await host.waitForFunction(()=>document.querySelector('#fileStatus').textContent.includes('not authorized'));
 await host.locator('#fileClose').click();await viewer.locator('#fileClose').click();console.log('PASS: browser microphone, webcam and consented SHA-256 verified file transfer');
 const recoveryStarted=Date.now();
 // Host transport loss must not masquerade as an explicit End Session.
 const interruptedRequest=request;
 await host.evaluate(()=>{const p=window.latestPeer;Object.defineProperty(p,'connectionState',{configurable:true,get:()=> 'failed'});p.onconnectionstatechange();});
 await host.waitForFunction(()=>document.querySelector('#connection').textContent==='Disconnected');
 assert.equal(request,interruptedRequest);assert.ok(row?.answer,'host transport failure must not delete the session authorization');
 assert.equal(granted,true);console.log('PASS: host transport failure preserves authorized recovery');
 await viewer.evaluate(()=>{const p=window.latestPeer;Object.defineProperty(p,'connectionState',{configurable:true,get:()=> 'failed'});p.onconnectionstatechange();});
 await viewer.waitForFunction(()=>document.querySelector('#connection').textContent.toLowerCase()==='recovering');
 await viewer.waitForFunction(()=>document.querySelector('#connection').textContent==='connected'&&document.querySelector('#video').videoWidth>0,{},{timeout:ACCESS_DEADLINE}).catch(async e=>{console.log('RECOVERY FAILURE',JSON.stringify({created,trace,errors,host:await host.locator('#status').textContent(),hostConnection:await host.locator('#connection').textContent(),hostCapture:await host.locator('#browserAccessState').textContent(),viewer:await viewer.locator('#status').textContent(),viewerConnection:await viewer.locator('#connection').textContent(),row:!!row,offer:!!row?.offer,answer:!!row?.answer}));throw e;});
 assert.ok(created>=firstCreated+1&&created<=firstCreated+3,'recovery must remain within three attempts');const recoveredAt=created;assert.equal(await host.evaluate(()=>window.captureCalls),1);console.log('PASS: bounded automatic browser reconnection',JSON.stringify({attempts:created-firstCreated,elapsedMs:Date.now()-recoveryStarted,trace}));
 await viewer.locator('#stop').click();await host.waitForFunction(()=>document.querySelector('#connection').textContent==='Disconnected',{},{timeout:15000});
 // Second one-click session must reuse the same approved capture.
 // Force the first video.play() to fail as a browser autoplay restriction.
 // Recovery must start the same media stream without another Access click.
 await viewer.evaluate(()=>{const v=document.querySelector('#video'),play=v.play.bind(v);window.screenPlayBlocked=0;v.play=function(){if(!window.screenPlayBlocked){window.screenPlayBlocked++;return Promise.reject(new DOMException('Simulated autoplay restriction','NotAllowedError'));}return play();};});
 await viewer.locator('#dashboardContacts button:has-text("Access")').click();
 await viewer.waitForFunction(()=>document.querySelector('#connection').textContent==='connected'&&document.querySelector('#video').videoWidth>0,{},{timeout:ACCESS_DEADLINE}).catch(async e=>{console.log('SECOND ACCESS FAILURE',JSON.stringify({created,trace,errors,host:await host.locator('#status').textContent(),hostConnection:await host.locator('#connection').textContent(),viewer:await viewer.locator('#status').textContent(),viewerConnection:await viewer.locator('#connection').textContent(),offer:!!row?.offer,answer:!!row?.answer}));throw e;});
 assert.ok(created>=recoveredAt+1&&created<=recoveredAt+3,'second one-click session must connect within its retry budget');assert.equal(await viewer.evaluate(()=>window.screenPlayBlocked),1);await viewer.waitForFunction(()=>!document.querySelector('#video').paused&&document.querySelector('#video').readyState>=2);console.log('PASS: screen playback recovered after simulated autoplay rejection');assert.equal(await host.evaluate(()=>window.captureCalls),1);
 await host.locator('#sessionCamera').click();await viewer.waitForFunction(()=>!!document.querySelector('#remoteCamera').srcObject&&document.querySelector('#remoteCamera').videoWidth>0);grants.host.camera=false;await viewer.waitForFunction(()=>!document.querySelector('#remoteCamera').srcObject);assert.equal(await host.locator('#sessionCamera').isDisabled(),true);
 await host.locator('#dashboardContacts button:has-text("Permissions")').click();await host.locator('#permissionEditor').waitFor({state:'visible'});await host.locator('#dashPerm-screen_access').uncheck();assert.equal(await host.locator('#dashPerm-screen_access').isChecked(),false);await host.locator('#dashSavePermissions').click();await host.waitForFunction(()=>document.querySelector('#browserAccessState').textContent.includes('Browser capture is off'),{},{timeout:15000});
 assert.equal(await host.locator('#connection').textContent(),'Disconnected');assert.equal(granted,false);
 await viewer.evaluate(()=>location.hash='settings');await viewer.locator('#diagnosticsOpen[data-ready="true"]').click();await viewer.locator('#diagnosticsStop').click();const [download]=await Promise.all([viewer.waitForEvent('download'),viewer.locator('#diagnosticsExport').click()]);const {readFile}=await import('node:fs/promises');const diagnostic=JSON.parse(await readFile(await download.path(),'utf8'));assert.ok(diagnostic.sampleCount>0);assert.ok(diagnostic.metrics.viewer.fps.n>0);assert.ok(diagnostic.recoveryMs.length>0);assert.equal(diagnostic.schema,'confluence-browser-diagnostics-v1');assert.ok(!JSON.stringify(diagnostic).includes('viewer-access'));console.log('PASS: local diagnostics export',JSON.stringify({samples:diagnostic.sampleCount,recoveries:diagnostic.recoveryMs}));await viewer.locator('#diagnosticsClear').click();assert.equal(await viewer.locator('#diagnosticsExport').isDisabled(),true);await viewer.locator('#diagnosticsClose').click();
 assert.equal(nativeCalls,0);assert.deepEqual(errors,[]);
 console.log('PASS: two one-click browser sessions, real WebRTC video, one host capture, no second prompt, permission revocation stops sharing.');
 }
 }
 }
}finally{if(guestBrowser!==browser)await guestBrowser.close();await browser.close();}

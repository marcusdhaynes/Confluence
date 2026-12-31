import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {mkdirSync} from 'node:fs';
mkdirSync('screenshots',{recursive:true});
const browser=await chromium.launch({headless:true});
try{
 const page=await browser.newPage({viewport:{width:1648,height:928},reducedMotion:'reduce'});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('https://marcusdhaynes.github.io/Somniel/somniel-login/provider-availability.json*',route=>route.fulfill({headers:{'access-control-allow-origin':'*'},json:{schemaVersion:1,disabled:[],enabledCustom:['custom:telegram']}}));
 const calls=[];const session={access_token:'test-access',refresh_token:'test-refresh',expires_in:3600};
 await page.route('https://*.supabase.co/**',async route=>{
  const req=route.request(),url=new URL(req.url()),headers={'access-control-allow-origin':'*','access-control-allow-headers':'apikey,authorization,content-type','access-control-allow-methods':'GET,POST,OPTIONS'};
  if(req.method()==='OPTIONS')return route.fulfill({status:204,headers});
  const body=req.method()==='POST'?req.postDataJSON():null;calls.push({path:url.pathname,grant:url.searchParams.get('grant_type'),body});
  let result=[];
  if(url.pathname==='/auth/v1/settings')result={external:{google:true,github:true,discord:false,facebook:true,'custom:snapchat':false}};
  else if(url.pathname==='/auth/v1/signup')result={id:'test-user'};
  else if(url.pathname==='/auth/v1/token')result=session;
  else if(url.pathname==='/auth/v1/logout')result={};
  else if(url.pathname==='/auth/v1/user')result={id:'test-user',email:'test@example.com',identities:[{provider:'email'}]};
  else if(url.pathname==='/rest/v1/somniel_usernames')result=[{username:'test_user'}];
  else if(url.pathname.endsWith('/confluence_native_link'))result=true;
  await route.fulfill({status:200,headers,contentType:'application/json',body:JSON.stringify(result)});
 });
 await page.goto('http://localhost:8000/');
 await page.locator('#oauth-google').waitFor({state:'visible'});
 await page.waitForFunction(()=>!document.querySelector('#oauth-google').disabled);
 assert.equal(await page.locator('#somnielLoginMount .social-circle').count(),18);
 assert.equal(await page.locator('#somnielLoginMount').getAttribute('data-somniel-version'),'1.3.1');
 assert.equal(await page.locator('#oauth-meta').isEnabled(),true);
 assert.equal(await page.locator('#oauth-telegram').isEnabled(),true);
 assert.equal(await page.locator('#oauth-instagram').isDisabled(),true);
 assert.equal(await page.locator('#oauth-snapchat').isDisabled(),true);
 assert.equal(await page.locator('#oauth-discord').isDisabled(),true);
 await page.setViewportSize({width:1101,height:1376});
 assert.deepEqual(await page.locator('.sl-group').evaluateAll(groups=>groups.map(g=>[...g.querySelectorAll('[data-provider-id]')].map(b=>b.dataset.providerId))),[['google','apple','microsoft','amazon','github','linkedin'],['meta','x','instagram','snapchat','tiktok','reddit'],['whatsapp','telegram','line'],['discord','twitch','steam']]);
 assert.equal(await page.locator('#oauth-steam').isDisabled(),true);assert.equal(await page.locator('#oauth-whatsapp').isDisabled(),true);
 assert.equal(await page.locator('.topbar').isVisible(),true,'original header restored');
 assert.equal(await page.locator('.sidebar').isVisible(),true,'original sidebar restored');
 assert.equal(await page.locator('#authGuest .auth-intro').isVisible(),true,'original account introduction restored');
 assert.equal(await page.locator('#authGuest').getAttribute('data-somniel-login-stage'),null);
 const assertGeometry=async()=>{const dimensions=await page.locator('#somnielLoginMount .social-circle').evaluateAll(buttons=>buttons.map(b=>{const r=b.getBoundingClientRect();return [Math.round(r.width*100),Math.round(r.height*100)];}));assert.equal(new Set(dimensions.map(JSON.stringify)).size,1,'all social buttons have equal dimensions');assert.equal(dimensions[0][0],dimensions[0][1],'social buttons are circular');const groups=await page.locator('.sl-communication,.sl-gaming').evaluateAll(items=>items.map(el=>el.getBoundingClientRect().width));assert.ok(Math.abs(groups[0]-groups[1])<1,'communication and gaming have equal widths');};
 await assertGeometry();
 const assertFits=async(width,height)=>{await page.setViewportSize({width,height});await page.waitForFunction(()=>{const r=document.getElementById('somnielLoginMount').getBoundingClientRect();const main=document.getElementById('somnielLoginMount').closest('main'),right=main.getBoundingClientRect().right-parseFloat(getComputedStyle(main).paddingRight);return r.top>=0&&r.bottom<=innerHeight-5&&document.documentElement.scrollWidth<=innerWidth&&Math.abs(r.right-right)<=2&&innerWidth-r.right<=24;},{},{timeout:5000}).catch(async e=>{console.log('Viewport geometry',await page.evaluate(()=>{const m=document.getElementById('somnielLoginMount'),r=m.getBoundingClientRect(),p=m.closest('main'),g=document.getElementById('authGuest');return {viewport:[innerWidth,innerHeight],panel:[r.x,r.y,r.width,r.height],main:[p.getBoundingClientRect().right,parseFloat(getComputedStyle(p).paddingRight)],guestHeight:g.offsetHeight,scale:getComputedStyle(m).zoom,scroll:[document.documentElement.scrollWidth,document.documentElement.scrollHeight]};}));await page.screenshot({path:'screenshots/login-fit-failure.png',fullPage:true});throw e;});await assertGeometry();};
 await assertFits(1642,896);
 await page.screenshot({path:'screenshots/somniel-login-fit-1642x896.png',fullPage:false});
 await assertFits(1366,768);
 await page.screenshot({path:'screenshots/somniel-login-fit-1366x768.png',fullPage:false});
 await assertFits(1101,1376);
 await page.screenshot({path:'screenshots/somniel-login.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});await page.waitForFunction(()=>document.getElementById('somnielLoginMount').getBoundingClientRect().bottom<=innerHeight);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'login mobile overflow');
 await assertGeometry();await page.screenshot({path:'screenshots/somniel-login-mobile.png',fullPage:true});await page.setViewportSize({width:1648,height:928});
 await page.locator('#showSignup').click();
 await page.locator('#signupName').fill('Test Person');
 await page.locator('#accountEmail').fill('test@example.com');
 await page.locator('#confirmEmail').fill('wrong@example.com');
 await page.locator('#accountPassword').fill('a-strong-password');
 await page.locator('#confirmPassword').fill('a-strong-password');
 await page.locator('#accountSignup').click();
 await page.waitForFunction(()=>document.querySelector('#accountInlineStatus').textContent.includes('do not match'));
 assert.equal(calls.filter(c=>c.path.endsWith('/signup')).length,0);
 await page.locator('#confirmEmail').fill('test@example.com');
 await page.locator('#accountSignup').click();
 await page.locator('#verificationPanel').waitFor({state:'visible'});
 const signup=calls.find(c=>c.path.endsWith('/signup'));assert.ok(signup.body.code_challenge);
 await page.goto('http://localhost:8000/?code=verification-code');
 await page.waitForURL('**/#workspace');await page.locator('#workspace').waitFor({state:'visible'});
 await page.locator('#dashboardContacts').waitFor({state:'visible'});await page.screenshot({path:'screenshots/workspace-desktop.png',fullPage:true});
 await page.locator('#quickConnect').click();await page.locator('#connectionDialog').waitFor({state:'visible'});await page.locator('#closeConnectionDialog').click();
 await page.locator('#quickShare').click();await page.locator('#connectionDialog').waitFor({state:'visible'});await page.locator('#closeConnectionDialog').click();
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:'screenshots/workspace-mobile.png',fullPage:true});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true,'mobile overflow');await page.setViewportSize({width:1648,height:928});
 assert.ok(calls.find(c=>c.grant==='pkce'&&c.body.auth_code==='verification-code'));
 await page.reload();await page.waitForFunction(()=>document.querySelector('#identityLabel').textContent!=='Sign in ↗');
 assert.ok(calls.find(c=>c.grant==='refresh_token'));
 await page.locator('nav a[href="#account"]').click();
 await page.locator('#accountLogout').click();
 await page.locator('#authGuest').waitFor({state:'visible'});
 await page.locator('#accountEmail').fill('test@example.com');
 await page.locator('#accountPassword').fill('a-strong-password');
 await page.locator('#accountLogin').click();
 await page.waitForURL('**/#workspace');
 await page.locator('#workspace').waitFor({state:'visible'});
 assert.ok(calls.find(c=>c.grant==='password'));
 // Every route uses the same left navigation and compact canvas.
 const fitVisible=async()=>{await page.waitForFunction(()=>{const p=document.querySelector('main>.page:not([hidden])');if(!p)return false;const r=p.getBoundingClientRect(),side=document.querySelector('.sidebar').getBoundingClientRect(),body=document.querySelector('.body').getBoundingClientRect();return r.width>0&&r.right<=innerWidth+1&&side.width>0&&body.left>=side.right-1&&document.documentElement.scrollWidth<=innerWidth+1;},{},{timeout:6000});};
 for(const size of [{width:1642,height:896},{width:1366,height:768},{width:390,height:844}]){
  await page.setViewportSize(size);
  for(const route of ['workspace','people','devices','permissions','sessions','settings','account']){await page.evaluate(route=>location.hash=route,route);await page.waitForFunction(route=>document.querySelector('nav a[aria-current=page]')?.hash==='#'+route,route);await fitVisible();}
 }
 // Every workspace section stays visible; shortcuts scroll instead of hiding.
 for(const [width,height] of [[957,511],[1100,620],[768,432],[1366,768],[390,844],[320,568],[844,390],[1920,1080]]){
  await page.setViewportSize({width,height});await page.evaluate(()=>location.hash='workspace');
  await page.locator('#workspaceViews button[data-view="session"]').click();
  await fitVisible();
  await page.waitForFunction(()=>{const r=document.getElementById('sessionViewport').getBoundingClientRect();return r.width>0&&Math.abs(r.width-r.height*16/9)<1.5;},{},{timeout:6000});
  const panels=['.session-frame','.quick-actions','.people-panel','.permission-panel','.devices-panel','.profile-panel'];
  for(const selector of panels)assert.equal(await page.locator('#workspace '+selector).isVisible(),true,'all workspace panels stay visible: '+selector);
  for(const view of ['people','permissions','devices','profile','session']){
   await page.locator('#workspaceViews button[data-view="'+view+'"]').click();
   for(const selector of panels)assert.equal(await page.locator('#workspace '+selector).isVisible(),true,'shortcut does not hide '+selector);
  }
  await page.evaluate(()=>window.scrollTo(0,0));
  const strip=await page.locator('main>.bottom-strip').evaluate(el=>{const r=el.getBoundingClientRect();return {height:r.height,bottom:r.bottom,children:[...el.children].map(c=>({top:c.getBoundingClientRect().top,bottom:c.getBoundingClientRect().bottom}))};});
  assert.ok(strip.height<=19,'single compact footer');assert.ok(strip.children.every(c=>c.top>=strip.bottom-strip.height-1&&c.bottom<=strip.bottom+1),'all footer items share one line');
  assert.equal(await page.locator('#manualPairing').isVisible(),true);
  await page.screenshot({path:'screenshots/fluid-'+width+'x'+height+'.png',fullPage:true});
 }
 // Simulate a large list as rendered DOM, and verify every entry stays reachable through pagination.
 await page.setViewportSize({width:1366,height:768});await page.evaluate(()=>{location.hash='devices';const list=document.getElementById('deviceList');list.replaceChildren(...Array.from({length:25},(_,i)=>{const row=document.createElement('li');row.textContent='Device '+(i+1);return row;}));});
 await page.waitForFunction(()=>document.querySelector('#deviceList+.viewport-pager')?.textContent.includes('1 / 3'));
 await fitVisible();for(let i=0;i<2;i++){await page.locator('#deviceList+.viewport-pager button').last().click();await page.waitForFunction(i=>document.querySelector('#deviceList+.viewport-pager span').textContent===(i+2)+' / 3',i);await fitVisible();}
 assert.equal(await page.locator('#deviceList li').last().isVisible(),true);
 assert.deepEqual(errors,[]);
 console.log('PASS: mismatched email rejected, signup, one verification callback, workspace navigation, refresh, signout, sign-in.');
}finally{await browser.close();}

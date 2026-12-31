import {readUsername} from './account-manager.mjs?v=20261202-shared-view1';
import {account,oauthURL,SOCIAL_PROVIDERS} from './account.mjs?v=20261202-quick-connect';
import {owned} from './owned-devices.mjs?v=6';
import {completeHostLink,forgetHostLink,pendingHostLink,clearPendingHostLink} from './native-host-link.mjs?v=3';
const $=id=>document.getElementById(id);
const buttons=['accountLogin','accountSignup','accountLogout','deviceAdd','deviceRefresh','resendEmail','showLogin','showSignup','backToLogin'];
let providerStatus=null,sharedUser=null,sharedName=null,sharedRevision=0;
let hostLinkBusy=null,hostLinkWanted=false,hostLinkSigningOut=false,hostLinkChallenge=null,hostLinkDeadline=0;
function syncNativeLink(challenge){
 const pending=pendingHostLink(challenge);
 if(pending&&pending!==hostLinkChallenge){hostLinkChallenge=pending;hostLinkDeadline=Date.now()+300000;}
 if(pending&&Date.now()>=hostLinkDeadline){clearPendingHostLink(pending);return;}
 if(!account.signedIn||hostLinkSigningOut)return;
 if(hostLinkBusy){hostLinkWanted=true;return;}
 hostLinkWanted=false;
 hostLinkBusy=completeHostLink(account,undefined,owned.local).catch(()=>false).finally(()=>{hostLinkBusy=null;if(hostLinkWanted&&!hostLinkSigningOut&&account.signedIn)syncNativeLink();});
}
// Retry only an explicitly requested native Connect, never an unsolicited guest.
setInterval(()=>{if(pendingHostLink()&&!hostLinkBusy)syncNativeLink();},2500);
let busy=false,mode='login',pendingEmail='',pendingName='',booting=true;
const KEY='confluence.signup.pkce.v1';
function message(text){$('accountStatus').textContent=text;$('accountInlineStatus').textContent=text;}
function controls(){for(const id of buttons)$(id).disabled=busy||booting;
for(const b of document.querySelectorAll('#somnielLoginMount [data-provider-id]')){const p=b.dataset.provider,available=!!p&&providerStatus?.[p]===true;b.disabled=busy||booting||!available;b.dataset.available=String(available);b.title=available?b.getAttribute('aria-label'):b.dataset.providerId==='instagram'?'Instagram personal-account login is unavailable':b.dataset.providerId==='steam'?'Steam requires a verified OpenID identity broker':b.dataset.providerId==='whatsapp'?'WhatsApp requires a separately verified phone authentication integration':b.getAttribute('aria-label')+' — provider not configured yet';}
for(const id of ['accountLogout','deviceAdd','deviceRefresh'])$(id).disabled=busy||booting||!account.signedIn;
for(const id of ['accountEmail','accountPassword','confirmEmail','confirmPassword','signupName'])$(id).disabled=busy||booting;
$('authGuest').hidden=account.signedIn;$('authMember').hidden=!account.signedIn;const root=$('somnielLoginMount');if(account.signedIn){if(root.parentNode!==$('somnielMemberMount'))$('somnielMemberMount').append(root);}else{if(root.parentNode!==$('authGuest'))$('authGuest').append(root);window.ConfluenceSomnielPanel.showSomnielSignIn(root);if(window.ConfluenceOwnerAdapter)window.ConfluenceSomnielPanel.applyProviderAvailability?.(root,providerStatus||{},busy||booting);sharedUser=null;sharedName=null;sharedRevision++;}
$('deviceAdd').disabled=busy||booting||!account.signedIn||!!owned.local;$('deviceList').querySelectorAll('button').forEach(b=>{b.disabled=busy||!account.signedIn||b.dataset.offline==='true';});
window.dispatchEvent(new Event('confluence-account-state'));}
function screen(next){mode=next;const signup=next==='signup',verify=next==='verify';$('authForm').hidden=verify;$('socialLogin').hidden=false;$('verificationPanel').hidden=!verify;for(const id of ['signupNameRow','signupEmailRow','signupPasswordRow','accountSignup'])$(id).hidden=!signup;$('accountLogin').hidden=signup;$('confirmEmail').required=signup;$('confirmPassword').required=signup;$('signupName').required=signup;$('accountPassword').autocomplete=signup?'new-password':'current-password';$('authTitle').textContent=verify?'Verify your email':signup?'Create your account':'Welcome back';$('authSubtitle').textContent=verify?'One quick step to get started.':signup?'Join Confluence in seconds.':'Sign in with your Somniel account to continue.';$('showLogin').setAttribute('aria-pressed',String(!signup&&!verify));$('showSignup').setAttribute('aria-pressed',String(signup||verify));$('accountPassword').value='';$('confirmPassword').value='';message('');}
async function run(fn){if(busy||booting)return;busy=true;controls();try{await fn();}catch(e){message(e.message);}finally{busy=false;if(!account.signedIn)$('deviceList').replaceChildren();controls();}}
let refreshBusy=false;
async function refresh(){
 if(refreshBusy||!account.signedIn)return;refreshBusy=true;
 try{
 if(owned.local)await owned.call('presence').catch(()=>{});
 const rows=await owned.list();
 if(!account.signedIn)return;
 if(owned.local&&!rows.some(r=>r.id===owned.local.id&&!r.revoked_at)){window.dispatchEvent(new Event('confluence-device-revoked'));await owned.forget();}
 const active=rows.filter(r=>!r.revoked_at).map(r=>({...r,current:r.id===owned.local?.id}));
 window.dispatchEvent(new CustomEvent('confluence-devices',{detail:active}));
 const list=$('deviceList');$('deviceCount').textContent=String(active.length);
 const signature=JSON.stringify(active.map(r=>[r.id,r.display_name,r.online,r.host_ready,r.current,r.automatic,!!owned.local]));
 if(list.dataset.signature!==signature){
  list.dataset.signature=signature;list.replaceChildren();
  for(const row of active){
   const li=document.createElement('li'),b=document.createElement('button'),name=document.createElement('span'),dot=document.createElement('span');
   b.type='button';b.className='device-compact';b.dataset.deviceId=row.id;name.textContent=row.display_name;dot.className='device-presence';dot.dataset.online=String(!!row.online);dot.setAttribute('aria-hidden','true');b.append(name,dot);
   b.setAttribute('aria-label',row.display_name+' · '+(row.online?'Online':'Offline'));
   b.title=row.current?'This device · '+(row.online?'Online':'Click to enable hosting'):row.online?'Access '+row.display_name:'Offline · enable hosting on this device';
   b.onclick=()=>{if(row.current){if(!row.host_ready)window.dispatchEvent(new Event('confluence-local-host-enable'));else location.hash='settings';return;}if(!row.online||row.host_ready===false){message(row.display_name+' is not hosting. Open Confluence on that device and bring its host online.');return;}window.dispatchEvent(new CustomEvent('confluence-own-access',{detail:{deviceId:row.id,name:row.display_name}}));location.hash='workspace';};
   const revoke=()=>run(async()=>{if(!confirm('Revoke '+row.display_name+'?'))return;await account.revoke(row.id);if(row.current){window.dispatchEvent(new Event('confluence-device-revoked'));await owned.forget();}await refresh();message('Device revoked.');});
   b.addEventListener('contextmenu',e=>{e.preventDefault();void revoke();});b.addEventListener('keydown',e=>{if(e.key==='Delete'){e.preventDefault();void revoke();}});
   li.append(b);list.append(li);
  }
  if(!active.length){const li=document.createElement('li');li.textContent='No registered devices.';list.append(li);}
 }
 $('deviceAdd').textContent=owned.local?'This device registered':'Register this device';$('deviceAdd').disabled=!!owned.local||busy;window.dispatchEvent(new Event('confluence-local-device'));
 }finally{refreshBusy=false;}
}
function rememberPending(p){try{localStorage.setItem(KEY,JSON.stringify(p));}catch{}}
function getPending(){try{const p=JSON.parse(localStorage.getItem(KEY));return p&&Date.now()-p.time<86400000?p:null;}catch{return null;}}
function clearPending(){try{localStorage.removeItem(KEY);}catch{}}
function base64url(bytes){return btoa(String.fromCharCode(...bytes)).replaceAll('+','-').replaceAll('/','_').replace(/=+$/,'');}
async function createChallenge(email,name,provider=null){const verifier=base64url(crypto.getRandomValues(new Uint8Array(32)));const challenge=base64url(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(verifier))));rememberPending({verifier,email,name,provider,time:Date.now()});return challenge;}
function redirectTo(){return location.origin+location.pathname;}
for(const b of document.querySelectorAll('#somnielLoginMount [data-provider-id]')){b.onclick=event=>{const requested=window.ConfluenceOwnerConsent?.takeIntent(b.dataset.provider,event)===true;return run(async()=>{const provider=b.dataset.provider;providerStatus=await account.providers();controls();if(!provider||providerStatus?.[provider]!==true)throw Error('This provider is not configured yet.');message('Opening secure sign-in…');const challenge=await createChallenge('','',provider);const optedIn=window.ConfluenceOwnerAdapter?.capture({requested,provider,challenge})===true;location.assign(oauthURL(provider,redirectTo(),challenge,{ownerConsent:optedIn}));});};}
account.providers().then(status=>{providerStatus=status;controls();}).catch(()=>{});
async function refreshSharedAccount(force=false){if(!account.signedIn)return;const n=++sharedRevision,verified=await account.getUser(),value=await readUsername(account,verified.id);if(n!==sharedRevision||!account.signedIn)return;if(force||sharedUser!==verified.id||sharedName!==value){sharedUser=verified.id;sharedName=value;window.ConfluenceSomnielPanel.showSomnielAccount($('somnielLoginMount'),{identity:account,user:verified,username:value,providers:providerStatus||{},onSignOut:()=>$('accountLogout').click(),onSaved:v=>{sharedName=v;$('memberMessage').textContent='@'+v;}});}$('memberMessage').textContent=value?'@'+value:'Choose your Somniel username.';if(!value&&location.hash!=='#account')location.hash='account';}
window.addEventListener('hashchange',()=>{if(location.hash==='#account'&&account.signedIn)void refreshSharedAccount().catch(e=>message(e.message));});
window.addEventListener('focus',()=>{if(location.hash==='#account'&&account.signedIn)void refreshSharedAccount().catch(e=>message(e.message));});
async function enterWorkspace({navigate=true,name=''}={}){
 $('accountPassword').value='';$('confirmPassword').value='';$('memberMessage').textContent='You are signed in.';if(name)$('profileName').value=name;message('');hostLinkSigningOut=false;controls();
 // Native connection is independent of the username panel and device-list
 // request. Load the local identity first; do not gate the handoff on UI calls.
 try{await owned.load();}catch(e){message('Signed in. Local device could not be loaded: '+e.message);}
 syncNativeLink();
 try{await refreshSharedAccount(true);}catch(e){message(e.message);location.hash='account';}
 if(navigate&&sharedName)location.hash='workspace';
 try{await refresh();}catch(e){message('Signed in. Devices could not be loaded: '+e.message);}void refreshPresence();
}

$('showLogin').onclick=()=>screen('login');$('showSignup').onclick=()=>screen('signup');$('backToLogin').onclick=()=>{screen('login');$('accountEmail').value=pendingEmail;};
$('togglePassword').onclick=()=>{const p=$('accountPassword'),show=p.type==='password';p.type=show?'text':'password';$('togglePassword').textContent=show?'Hide':'Show';$('togglePassword').setAttribute('aria-label',show?'Hide password':'Show password');};
$('authForm').onsubmit=e=>{e.preventDefault();if(mode==='verify')return;run(async()=>{const email=$('accountEmail').value.trim().toLowerCase(),password=$('accountPassword').value;if(mode==='signup'){const name=$('signupName').value.trim();if(email!==$('confirmEmail').value.trim().toLowerCase())throw Error('Email addresses do not match.');if(password!==$('confirmPassword').value)throw Error('Passwords do not match.');if(password.length<8)throw Error('Use at least 8 characters.');if(!name)throw Error('Enter your display name.');pendingEmail=email;pendingName=name;message('Creating your account…');const challenge=await createChallenge(email,name);const signed=await account.signUp(email,password,{redirectTo:redirectTo(),challenge,name});if(signed){clearPending();await enterWorkspace({name});}else{screen('verify');$('verificationText').textContent='We sent a verification link to '+email+'. Open it to finish registration.';}}else{message('Signing in…');await account.signIn(email,password);const p=getPending();clearPending();await enterWorkspace({name:p?.email===email?p.name:''});}});};
$('resendEmail').onclick=()=>run(async()=>{const p=getPending();if(!pendingEmail&&!p?.email)throw Error('Return to registration and enter your email.');const email=pendingEmail||p.email;await account.request('/auth/v1/resend?redirect_to='+encodeURIComponent(redirectTo()),{type:'signup',email});message('Verification email requested. Check your inbox and spam folder.');});
$('accountLogout').onclick=()=>run(async()=>{window.ConfluenceOwnerAdapter?.clear();hostLinkSigningOut=true;hostLinkWanted=false;clearPendingHostLink();window.dispatchEvent(new Event('confluence-account-signout'));try{await hostLinkBusy;if(owned.local)await owned.call('leave').catch(()=>{});await forgetHostLink(account).catch(()=>{});await account.signOut();}finally{owned.clear();clearPending();screen('login');$('deviceList').replaceChildren();delete $('deviceList').dataset.signature;$('deviceCount').textContent='—';window.dispatchEvent(new CustomEvent('confluence-devices',{detail:[]}));location.hash='account';message('Signed out.');}});
$('deviceAdd').onclick=()=>run(async()=>{const name=$('deviceName').value.trim()||((navigator.userAgentData?.platform||navigator.platform||'Browser')+' device');await owned.register(name);syncNativeLink();await refresh();message('This device is registered. Bring it online in Settings to allow Access from your other devices.');});
$('deviceRefresh').onclick=()=>run(refresh);
let presenceBusy=false;
async function refreshPresence(){
 if(!account.signedIn||presenceBusy)return;presenceBusy=true;
 try{const rows=await account.rpc('confluence_quick_presence',{});if(account.signedIn&&Array.isArray(rows))window.dispatchEvent(new CustomEvent('confluence-presence',{detail:rows}));}catch{}finally{presenceBusy=false;}
}
window.addEventListener('confluence-refresh-presence',()=>{void refreshPresence();if(account.signedIn&&!booting)void refresh().catch(()=>{});});
setInterval(()=>{if(account.signedIn&&!busy&&!booting){void refresh().catch(()=>{});void refreshPresence();}},5000);
window.addEventListener('focus',()=>{if(account.signedIn&&!booting)void refresh().catch(()=>{});});
$('deviceName').placeholder=(navigator.userAgentData?.platform||navigator.platform||'Browser')+' device';
async function boot(){controls();let notice='';const url=new URL(location.href);if(url.searchParams.has('host_link')){pendingHostLink(url.searchParams.get('host_link'));url.searchParams.delete('host_link');history.replaceState(null,'',url.pathname+url.search+url.hash);}const code=url.searchParams.get('code'),fragment=new URLSearchParams(url.hash.slice(1)),callback=!!code||url.searchParams.has('error')||fragment.has('access_token')||fragment.has('error');try{if(window.ConfluenceOwnerAdapter&&url.searchParams.has('shellagram_result')&&url.searchParams.has('shellagram_state')){
 const restored=await account.restore();
 if(restored)await window.ConfluenceOwnerAdapter.completeOwnerReturn(url.href);
 for(const key of ['shellagram_result','shellagram_state'])url.searchParams.delete(key);
 history.replaceState(null,'',url.pathname+url.search+url.hash);
 if(restored){booting=false;await enterWorkspace();return;}
 }
 if(callback){history.replaceState(null,'',url.pathname+'#account');const p=getPending();if(code&&p?.verifier){await account.exchangeCode(code,p.verifier);clearPending();const result=await window.ConfluenceOwnerAdapter?.afterPkce({provider:p.provider,verifier:p.verifier,verifiedSignIn:true});if(result?.kind==='approval-pending')return;booting=false;await enterWorkspace({name:p.name});return;}notice=url.searchParams.has('error')||fragment.has('error')?'Social sign-in could not be completed. Please try again.':'Verification link opened. Sign in to continue.';}if(await account.restore()){booting=false;await enterWorkspace({navigate:callback||!location.hash});return;}}catch(e){window.ConfluenceOwnerAdapter?.clear();notice=callback?'Your sign-in link could not be completed. Please try again.': 'Your session expired. Please sign in again.';}finally{booting=false;controls();}screen('login');const p=getPending();if(p?.email)$('accountEmail').value=p.email;if(callback||!location.hash)location.hash='account';if(notice)message(notice);}
window.addEventListener('confluence-native-connect',e=>{if(account.signedIn)syncNativeLink(e.detail);});
boot();
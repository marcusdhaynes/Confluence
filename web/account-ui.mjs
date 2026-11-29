import {account,certificateFingerprint} from './account.mjs?v=20261128-auth2';
const $=id=>document.getElementById(id);
const buttons=['accountLogin','accountSignup','accountLogout','deviceAdd','deviceRefresh'];
let busy=false;
function controls(){
  for(const id of buttons)$(id).disabled=busy;
  $('accountLogin').disabled=busy||account.signedIn;
  $('accountSignup').disabled=busy||account.signedIn;
  for(const id of ['accountLogout','deviceAdd','deviceRefresh','deviceCert'])$(id).disabled=busy||!account.signedIn;
  $('accountEmail').disabled=busy||account.signedIn;$('accountPassword').disabled=busy||account.signedIn;
  window.dispatchEvent(new Event('confluence-account-state'));
  $('deviceList').querySelectorAll('button').forEach(b=>{b.disabled=busy||!account.signedIn;});
}
function message(text){$('accountStatus').textContent=text;$('accountInlineStatus').textContent=text;}
async function run(action){
  if(busy)return;busy=true;message('Contacting account server…');controls();
  try{await action();}catch(e){message(e.message);}
  finally{busy=false;if(!account.signedIn)$('deviceList').replaceChildren();controls();}
}
async function refresh(){
  const rows=await account.list();
  if(!Array.isArray(rows))throw Error('Invalid device list.');
  const list=$('deviceList');list.replaceChildren();$('deviceCount').textContent=String(rows.filter(r=>!r.revoked_at).length);
  for(const row of rows){
    const item=document.createElement('li'),name=document.createElement('strong'),meta=document.createElement('p');
    name.textContent=row.display_name;meta.textContent=row.public_key_fingerprint+' · '+(row.revoked_at?'Revoked':'Registered (unverified)');
    meta.style.overflowWrap='anywhere';item.append(name,meta);
    if(!row.revoked_at){
      const revoke=document.createElement('button');revoke.textContent='Revoke';
      revoke.onclick=()=>run(async()=>{if(!confirm('Revoke this device registration?'))return;const changed=await account.revoke(row.id);await refresh();message(changed?'Device revoked.':'Device already revoked or unavailable.');});
      item.append(revoke);
    }
    list.append(item);
  }
  if(!rows.length){const item=document.createElement('li');item.textContent='No registered devices.';list.append(item);}
}
$('accountLogin').onclick=()=>run(async()=>{const password=$('accountPassword').value;await account.signIn($('accountEmail').value.trim(),password);$('accountPassword').value='';await refresh();message('Signed in.');});
$('accountSignup').onclick=()=>run(async()=>{if(!$('accountEmail').checkValidity()||!$('accountEmail').value.trim())throw Error('Enter a valid email address.');const password=$('accountPassword').value;const signed=await account.signUp($('accountEmail').value.trim(),password);$('accountPassword').value='';if(signed){await refresh();message('Signed in.');}else message('Registration submitted. Check your email (including spam) for confirmation, then sign in.');});
$('accountLogout').onclick=()=>run(async()=>{window.dispatchEvent(new Event('confluence-account-signout'));try{await account.signOut();message('Signed out.');}finally{$('deviceList').replaceChildren();$('accountPassword').value='';$('deviceFingerprint').value='';$('deviceName').value='';$('deviceCert').value='';}});
$('deviceAdd').onclick=()=>run(async()=>{await account.register($('deviceName').value,$('deviceFingerprint').value);$('deviceFingerprint').value='';$('deviceName').value='';$('deviceCert').value='';await refresh();message('Device registered. Private-key verification is not enabled yet.');});
$('deviceRefresh').onclick=()=>run(async()=>{await refresh();message('Device list updated.');});
$('deviceCert').onchange=()=>run(async()=>{$('deviceFingerprint').value=await certificateFingerprint($('deviceCert').files[0]);$('deviceCert').value='';});
window.addEventListener('pagehide',()=>{account.clear();$('accountPassword').value='';$('deviceList').replaceChildren();});
window.addEventListener('pageshow',controls);controls();

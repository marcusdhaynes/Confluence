function saveWithAccess(screen,save){if(!screen)return save();return new Promise((resolve,reject)=>{let handled=false;window.dispatchEvent(new CustomEvent('confluence-save-access',{detail:{save,complete:p=>{handled=true;Promise.resolve(p).then(resolve,reject);}}}));if(!handled)Promise.resolve().then(save).then(resolve,reject);});}
import {account} from './account.mjs?v=20261202-quick-connect';
const $=id=>document.getElementById(id), rpc=(n,a)=>account.rpc('confluence_'+n,a);
let permissionScope='devices',editingFriend=null,permissionDirty=new Set();
let contacts=[],devices=[],presence=new Map(),profile=null,history=[],current=null,latency=[],saving=false;
const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n;};
function initials(name){return String(name||'C').trim().split(/\s+/).slice(0,2).map(x=>x[0]?.toUpperCase()||'').join('')||'C';}
function action(text,fn,cls='mini-button'){const b=node('button',text,cls);b.onclick=fn;return b;}
function go(id){if(location.hash==='#'+id){if(id==='workspace')window.scrollTo({top:0,behavior:'instant'});return;}location.hash=id;}
function openDialog(kind){if(!account.signedIn){go('account');return;}const d=$('connectionDialog');$('connectionDialogTitle').textContent=kind==='connect'?'Quick Connect':'Share Screen';d.dataset.mode=kind;if(kind==='share'){const rec=$('shareRecipient');if(!rec.value&&rec.options.length===2)rec.selectedIndex=1;}if(!d.open)d.showModal();if(kind==='connect'&&!$('cloudRefresh').disabled)$('cloudRefresh').click();(kind==='connect'?$('cloudInvites'):$('shareRecipient')).focus();}
$('quickConnect').onclick=()=>{
 if(!account.signedIn){go('account');return;}
 const d=$('connectionDialog');d.dataset.mode='connect';$('connectionDialogTitle').textContent='Quick Connect';drawQuickConnect();if(!d.open)d.showModal();
 window.dispatchEvent(new Event('confluence-refresh-presence'));if(!$('contactsRefresh').disabled)$('contactsRefresh').click();
};$('quickShare').onclick=()=>openDialog('share');
$('manualPairing').onclick=()=>{const d=$('connectionDialog');d.dataset.mode='manual';$('connectionDialogTitle').textContent='Manual pairing';if(!d.open)d.showModal();const details=d.querySelector('details');details.open=true;$('incoming').focus();};
$('closeConnectionDialog').onclick=()=>$('connectionDialog').close();
$('connectionDialog').addEventListener('click',e=>{if(e.target===$('connectionDialog'))$('connectionDialog').close();});
$('dashboardPeopleSearch').onclick=()=>{go('people');$('findHandle').focus();};
$('dashboardPeopleRefresh').onclick=()=>$('contactsRefresh').click();
$('notifications').onclick=()=>go('people');
$('globalSearchForm').onsubmit=e=>{e.preventDefault();const q=$('globalSearch').value.trim();go('people');$('findHandle').value=q;$('findHandle').focus();if(q&&account.signedIn)$('findFriend').click();};
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();$('globalSearch').focus();}});
for(const id of ['sessionPermissions','sessionKeyboard','sessionGamepad'])$(id).onclick=()=>go('permissions');
$('sessionDisplay').onclick=()=>go('settings');
$('fullscreenSession').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await $('sessionViewport').requestFullscreen();}catch(e){$('status').textContent='Fullscreen unavailable.';}};
$('sessionMute').onclick=()=>{const v=$('video');v.muted=!v.muted;updateMedia();};
function updateMedia(){const v=$('video'),active=!!v.srcObject;$('sessionViewport').classList.toggle('has-media',active);$('idleMessage').hidden=active;$('sessionMute').setAttribute('aria-pressed',String(v.muted));$('sessionMute').title=v.muted?'Unmute playback':'Mute playback';$('sessionMute').disabled=!active;}
window.addEventListener('confluence-media',updateMedia);$('video').addEventListener('volumechange',updateMedia);updateMedia();
$('mode').onchange=()=>{$('qualityLabel').textContent=$('mode').selectedOptions[0]?.textContent||'Gaming';};
function drawContacts(){const root=$('dashboardContacts');root.replaceChildren();const count=contacts.filter(r=>r.state==='accepted').length;$('profileFriendCount').textContent=account.signedIn?String(count):'—';$('notificationDot').hidden=!contacts.some(r=>r.incoming&&r.state==='pending');const sel=$('dashContact');sel.replaceChildren();for(const r of contacts){const row=node('div',null,'person-row'),avatar=node('span',initials(r.display_name),'person-avatar'),text=node('span',null,'person-text');text.append(node('strong',r.display_name),node('small',r.state==='accepted'?'@'+r.handle:r.incoming?'Incoming request':'Request sent'));row.append(avatar,text);if(r.state==='accepted'){const access=action('Access',()=>{window.dispatchEvent(new CustomEvent('confluence-access',{detail:{contactId:r.id,name:r.display_name}}));go('workspace');});access.title=r.can_access?'Connect directly using saved privilege':'Access has not been granted by this friend';row.append(access);row.append(action('Permissions',()=>editFriend(r.id)));}else row.append(action(r.incoming?'Review':'View',()=>go('people')));root.append(row);}
if(!contacts.length){const empty=node('div',null,'empty-state');empty.append(node('strong',account.signedIn?'No friends yet':'Your people live here'),node('small',account.signedIn?'Add someone by their username.':'Sign in to connect with friends.'),action(account.signedIn?'Find a friend':'Sign in',()=>go(account.signedIn?'people':'account')));root.append(empty);}
syncPermissions();}
const permissionKeys=['screen_access','keyboard','mouse','gamepad','mic','camera','folder'];
function editFriend(id){const r=contacts.find(x=>x.id===id&&x.state==='accepted');if(!r)return;editingFriend=id;permissionScope='friend';permissionDirty.clear();go('permissions');syncPermissions();requestAnimationFrame(()=>$('permissionPanel').scrollIntoView({block:'start'}));}
window.addEventListener('confluence-edit-permissions',e=>editFriend(e.detail?.contactId));
function chooseScope(scope){permissionScope=scope;editingFriend=null;permissionDirty.clear();syncPermissions();}
$('permissionsDevices').onclick=()=>chooseScope('devices');$('permissionsUniversal').onclick=()=>chooseScope('universal');$('permissionsBack').onclick=()=>chooseScope('devices');
document.querySelector('nav a[href="#permissions"]')?.addEventListener('click',()=>chooseScope('devices'));
function syncPermissions(){
 const r=contacts.find(r=>r.id===editingFriend&&r.state==='accepted'),accepted=contacts.filter(r=>r.state==='accepted');
 if(permissionScope==='friend'&&!r){permissionScope='devices';editingFriend=null;permissionDirty.clear();}
 const individual=permissionScope==='friend',universal=permissionScope==='universal';
 $('permissionScopeTabs').hidden=individual;$('permissionsBack').hidden=!individual;
 $('permissionTitle').textContent=individual?'Permissions · '+r.display_name:'Permissions';
 $('permissionSubtitle').textContent=individual?'Edit this friend’s standing permissions':universal?'Apply changes to all currently accepted friends':'Manage access to your own devices';
 $('permissionsDevices').setAttribute('aria-pressed',String(!universal));$('permissionsUniversal').setAttribute('aria-pressed',String(universal));
 $('devicePermissionScope').hidden=individual||universal;$('permissionEditor').hidden=!individual&&!universal;
 $('dashSavePermissions').textContent=universal?'Apply to All Friends':'Save';
 for(const k of permissionKeys){const e=$('dashPerm-'+k);if(!permissionDirty.has(k)){const values=universal?accepted.map(x=>x[k]===true):[r?.[k]===true];e.checked=values.length>0&&values.every(Boolean);e.indeterminate=universal&&values.some(Boolean)&&!values.every(Boolean);}e.disabled=saving||!account.signedIn||(!r&&!accepted.length);}
 $('dashSavePermissions').disabled=saving||!account.signedIn||(!individual&&!accepted.length)||(universal&&!permissionDirty.size);
}
for(const k of permissionKeys)$('dashPerm-'+k).addEventListener('change',()=>{permissionDirty.add(k);$('dashSavePermissions').disabled=saving||!account.signedIn;});
$('dashSavePermissions').onclick=async()=>{
 const universal=permissionScope==='universal',targets=contacts.filter(r=>r.state==='accepted'&&(universal||r.id===editingFriend));if(!targets.length||saving)return;
 const keys=universal?[...permissionDirty]:permissionKeys;if(!keys.length)return;
 if(universal&&keys.includes('screen_access')&&$('dashPerm-screen_access').checked&&!confirm('Grant standing screen access to all '+targets.length+' accepted friends?'))return;
 saving=true;$('dashSavePermissions').disabled=true;
 const plans=targets.map(r=>({r,values:Object.fromEntries(permissionKeys.map(k=>[k,keys.includes(k)?$('dashPerm-'+k).checked:r[k]===true]))}));
 try{
  await saveWithAccess(plans.some(p=>p.values.screen_access&&!p.r.screen_access),async()=>{
   const results=await Promise.allSettled(plans.map(async({r,values})=>{const ok=await rpc('save_permissions_v3',{p_id:r.id,p_screen:values.screen_access,...Object.fromEntries(permissionKeys.slice(1).map(k=>['p_'+k,values[k]]))});if(ok!==true)throw Error('Save rejected');Object.assign(r,values);}));
   const failed=results.filter(x=>x.status==='rejected').length;if(failed)throw Error(failed+' of '+plans.length+' permission updates failed; refresh before retrying.');
  });
  permissionDirty.clear();window.dispatchEvent(new CustomEvent('confluence-contacts',{detail:contacts}));$('status').textContent='Permissions saved until revoked.';$('contactsRefresh').click();
 }catch(e){$('status').textContent=e.message;$('contactsRefresh').click();}finally{saving=false;syncPermissions();}
};
window.addEventListener('confluence-contacts',e=>{contacts=e.detail||[];drawContacts();drawQuickConnect();});
function directDevice(d){if($('connectionDialog').open)$('connectionDialog').close();go('workspace');window.dispatchEvent(new CustomEvent('confluence-own-access',{detail:{deviceId:d.id,name:d.display_name}}));}
function drawQuickConnect(){
 const root=$('quickTargets');if(!root)return;
 const visibleDevices=devices.filter(d=>!d.revoked_at&&!d.current&&d.online&&d.host_ready!==false);
 const visibleFriends=contacts.filter(r=>r.state==='accepted'&&presence.get(r.id)===true);
 const signature=JSON.stringify([visibleDevices.map(d=>[d.id,d.display_name,d.host_ready]),visibleFriends.map(r=>[r.id,r.display_name,r.can_access])]);
 if(root.dataset.signature===signature&&root.childElementCount)return;
 root.dataset.signature=signature;root.replaceChildren();
 const add=(label,rows,kind)=>{root.append(node('h3',label));if(!rows.length){root.append(node('p','None online.','quick-empty'));return;}for(const r of rows){const b=node('button',null,'device-compact quick-target'),dot=node('span',null,'device-presence');dot.dataset.online='true';dot.setAttribute('aria-hidden','true');b.type='button';b.append(node('span',r.display_name),dot);b.dataset.targetId=r.id;b.title=kind==='device'?(r.host_ready===false?'Signed in; screen hosting is not active':'Connect to '+r.display_name):(r.can_access?'Connect to '+r.display_name:'Standing permission required');if(kind==='friend'&&!r.can_access)b.disabled=true;b.onclick=()=>{if(kind==='device'){directDevice(r);return;}if($('connectionDialog').open)$('connectionDialog').close();go('workspace');window.dispatchEvent(new CustomEvent('confluence-access',{detail:{contactId:r.id,name:r.display_name}}));};root.append(b);}};
 add('My Devices',visibleDevices,'device');add('Friends',visibleFriends,'friend');
}
window.addEventListener('confluence-presence',e=>{presence=new Map((e.detail||[]).map(r=>[r.id,r.online]));drawQuickConnect();});
function drawDevices(){
 const root=$('dashboardDevices'),active=devices.filter(d=>!d.revoked_at);
 $('profileDeviceCount').textContent=account.signedIn?String(active.length):'—';
 const signature=JSON.stringify(active.map(d=>[d.id,d.display_name,d.current,d.online,d.host_ready]));
 if(root.dataset.signature===signature&&root.childElementCount)return;
 root.dataset.signature=signature;root.replaceChildren();
 for(const d of active){
  const card=node('button',null,'device-card device-compact');card.type='button';card.dataset.deviceId=d.id;const dot=node('span',null,'device-presence');dot.dataset.online=String(!!d.online);dot.setAttribute('aria-hidden','true');card.append(node('span',d.display_name),dot);
  card.title=d.display_name+' · '+(d.online?'Online':'Offline');card.setAttribute('aria-label',card.title);
  card.onclick=()=>{if(d.current){if(!d.host_ready)window.dispatchEvent(new Event('confluence-local-host-enable'));else go('settings');return;}if(!d.online||d.host_ready===false){$('status').textContent=d.display_name+' is not hosting. Open Confluence on that device and bring its host online.';return;}directDevice(d);};
  root.append(card);
 }
 if(!active.length)root.append(node('div',account.signedIn?'No registered devices.':'Sign in to see your devices.','device-empty'));
}
window.addEventListener('confluence-devices',e=>{devices=e.detail||[];drawDevices();drawQuickConnect();const local=devices.find(d=>d.current);$('devicePermissionStatus').textContent=local?(local.host_ready?'This device is ready for direct access.':'This device is signed in; hosting is not active.'):'Register this device to enable hosting.';});
function drawProfile(){const name=profile?.display_name||(account.signedIn?'My account':'Welcome to Confluence');$('dashboardName').textContent=name;$('dashboardHandle').textContent=profile?.handle?'@'+profile.handle:account.signedIn?'Choose your username':'Sign in to personalize';$('dashboardAvatar').textContent=initials(name);$('topAvatar').textContent=initials(name);$('dashboardAccountAction').textContent=account.signedIn?'Manage account':'Sign in / Create account';}
window.addEventListener('confluence-profile',e=>{profile=e.detail;drawProfile();});
window.addEventListener('confluence-account-state',()=>{if(!account.signedIn){contacts=[];devices=[];presence.clear();profile=null;editingFriend=null;permissionScope='devices';permissionDirty.clear();drawContacts();drawDevices();drawQuickConnect();drawProfile();}else{drawProfile();}});
function drawHistory(){const el=$('dashboardSessions');el.replaceChildren();$('profileSessionCount').textContent=String(history.length+(current?1:0));for(const item of [...(current?[current]:[]),...history].slice(0,4)){const row=node('div',null,'session-row'),txt=node('span',null,'person-text');txt.append(node('strong','Remote screen session'),node('small',new Date(item.start).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})+(item.end?' · '+Math.max(0,Math.round((item.end-item.start)/1000))+'s':'')));row.append(node('span','▣','device-symbol'),txt,node('span',item.end?'Completed':'Active',item.end?'tiny-pill':'live-pill'));el.append(row);}if(!el.children.length)el.append(node('div','No sessions yet.','session-empty'));}
$('clearSessionHistory').onclick=()=>{history=[];drawHistory();};
function connection(){const s=$('connection').textContent.toLowerCase(),connected=s==='connected';$('topConnection').replaceChildren(node('i'),document.createTextNode(s[0].toUpperCase()+s.slice(1)));$('topConnection').classList.toggle('live',connected);$('connection').classList.toggle('live',connected);$('sessionTitle').textContent=connected?'REMOTE DESKTOP':'REMOTE DESKTOP';if(connected&&!current){current={start:Date.now()};if($('connectionDialog').open)$('connectionDialog').close();}else if(!connected&&current&&['disconnected','failed','closed'].includes(s)){history.unshift({...current,end:Date.now()});current=null;}drawHistory();if(!connected){latency=[];$('latencyValue').textContent='— ms';$('topLatency').querySelector('span').textContent='— ms';$('latencyChart').setAttribute('points','');}}
new MutationObserver(connection).observe($('connection'),{childList:true,characterData:true,subtree:true});connection();
new MutationObserver(()=>{$('dialogStatus').textContent=$('status').textContent;}).observe($('status'),{childList:true,subtree:true,characterData:true});
window.addEventListener('confluence-metrics',e=>{const r=e.detail.rtt;if(!Number.isFinite(r))return;latency.push(r);if(latency.length>36)latency.shift();const max=Math.max(30,...latency);$('latencyValue').textContent=Math.round(r)+' ms';$('topLatency').querySelector('span').textContent=Math.round(r)+' ms';$('latencyChart').setAttribute('points',latency.map((v,i)=>(i*220/Math.max(1,latency.length-1)).toFixed(1)+','+(50-45*v/max).toFixed(1)).join(' '));});
drawContacts();drawDevices();drawProfile();drawHistory();

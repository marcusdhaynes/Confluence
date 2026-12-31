import {nativeLaunch} from './native-auth-bridge.mjs';
const status=document.getElementById('status'),link=document.getElementById('continue');
try{
 const target=nativeLaunch(location.href,sessionStorage);
 history.replaceState(null,'',location.pathname);link.href=target;link.hidden=false;
 status.textContent='Opening official sign-in…';location.replace(target);
}catch{status.textContent='Sign-in request unavailable. Return to Confluence and try again.'}

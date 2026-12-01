import {authorizeHostLink} from './native-host-link.mjs?v=2';
const challenge=location.hash.slice(1);history.replaceState(null,'',location.pathname);try{document.documentElement.dataset.linkResult=await authorizeHostLink(challenge)?'linked':'login-required';}catch{document.documentElement.dataset.linkResult='unavailable';}

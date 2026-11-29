import {PROJECT,PUBLIC_KEY,SOCIAL_PROVIDERS,oauthURL} from './account.mjs';
import {randomBytes,createHash} from 'node:crypto';
const res=await fetch(PROJECT+'/auth/v1/settings',{headers:{apikey:PUBLIC_KEY},signal:AbortSignal.timeout(15000)});
if(!res.ok)throw Error('Auth settings request failed: '+res.status);
const settings=await res.json(),enabled=Object.fromEntries(SOCIAL_PROVIDERS.map(p=>[p,settings.external?.[p]===true]));
console.log('Live OAuth provider availability:',JSON.stringify(enabled));
const challenge=createHash('sha256').update(randomBytes(32)).digest('base64url');
for(const provider of SOCIAL_PROVIDERS){if(!enabled[provider])continue;const response=await fetch(oauthURL(provider,'https://marcusdhaynes.github.io/Confluence/',challenge),{redirect:'manual',signal:AbortSignal.timeout(15000)});console.log(provider,'authorize HTTP',response.status);if(response.status<300||response.status>=400)throw Error(provider+' did not initiate OAuth');}
if(Object.values(enabled).some(v=>!v))throw Error('One or more providers still require server-side configuration.');

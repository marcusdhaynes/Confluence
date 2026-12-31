// Somniel Identity v1. One Supabase Auth user across applications. Per-client session storage, no cross-app token handoff.
export const PROJECT='https://tbrqqjrzknhdnwcpkqro.supabase.co';
export const PUBLIC_KEY="sb_publishable_BlALANbrrBPf_0IHiuL7HQ_55P6XiTS";
export const SOCIAL_PROVIDERS=Object.freeze(['apple','google','azure','github','custom:amazon','facebook','twitter','linkedin_oidc','custom:tiktok','custom:reddit','custom:snapchat','custom:telegram','custom:line','discord','twitch']);
export const PROVIDER_AVAILABILITY_URL='https://marcusdhaynes.github.io/Somniel/somniel-login/provider-availability.json';
const unavailableProviders=()=>Object.fromEntries(SOCIAL_PROVIDERS.map(p=>[p,false]));
export function parseProviderAvailability(raw){
 if(typeof raw!=='string'||raw.length>8192)throw Error('Invalid sign-in policy.');
 const p=JSON.parse(raw);
 // This schema is a flat object of a version and two arrays of known strings.
 // Counting property tokens also rejects duplicate keys that JSON.parse collapses.
 if(!p||typeof p!=='object'||Array.isArray(p)||Object.keys(p).sort().join(',')!=='disabled,enabledCustom,schemaVersion'||(raw.match(/"(?:[^"\\]|\\.)*"\s*:/g)||[]).length!==3||p.schemaVersion!==1)throw Error('Invalid sign-in policy.');
 // Syntactically valid future IDs are ignored by older clients, not a reason to disable all their known providers.
 const valid=(values,custom)=>Array.isArray(values)&&values.length<=64&&new Set(values).size===values.length&&values.every(id=>typeof id==='string'&&/^(?:custom:)?[a-z][a-z0-9_-]{0,47}$/.test(id)&&(!custom||id.startsWith('custom:')));
 if(!valid(p.disabled,false)||!valid(p.enabledCustom,true))throw Error('Invalid sign-in policy.');
 return p;
}
export function oauthURL(provider,redirectTo,challenge,{ownerConsent=false}={}){
 if(!SOCIAL_PROVIDERS.includes(provider))throw Error('Unsupported sign-in provider.');
 if(typeof challenge!=='string'||!/^[A-Za-z0-9_-]{43}$/.test(challenge))throw Error('Invalid authentication challenge.');
 const target=new URL(redirectTo);
 if(target.protocol!=='https:'&&!(target.protocol==='http:'&&['localhost','127.0.0.1'].includes(target.hostname)))throw Error('Secure redirect required.');
 const url=new URL(PROJECT+'/auth/v1/authorize');
 const params={provider,redirect_to:target.href,code_challenge:challenge,code_challenge_method:'s256'};
 for(const [key,value] of Object.entries(params))url.searchParams.set(key,value);
 if(provider==='github')url.searchParams.set('scopes','user:email');
 if(provider==='custom:telegram'&&ownerConsent===true)url.searchParams.set('scopes','openid profile');
 return url.href;
}
export class SomnielIdentity {
  #token=null; #refresh=null; #expires=0; #generation=0; #refreshing=null;
  constructor(fetcher=(...args)=>globalThis.fetch(...args),clock=Date.now,storage=null,{sessionKey='somniel.identity.v1',rpcNames=[]}={}){this.fetcher=fetcher;this.clock=clock;this.storage=storage;this.sessionKey=sessionKey;this.rpcNames=new Set(rpcNames);}
  store(){try{if(this.#refresh)this.storage?.setItem(this.sessionKey,this.#refresh);}catch{}}
  async restore(){let refresh;try{refresh=this.storage?.getItem(this.sessionKey);}catch{}if(!refresh)return false;return this.restoreWith(refresh);}
  async restoreWith(refresh){const gen=this.#generation;try{const data=await this.request('/auth/v1/token?grant_type=refresh_token',{refresh_token:refresh});if(gen!==this.#generation)return false;this.#set(data);return true;}catch(e){if(gen===this.#generation)this.clear();throw e;}}
  async exchangeCode(code,verifier){this.clear();const gen=this.#generation;const data=await this.request('/auth/v1/token?grant_type=pkce',{auth_code:code,code_verifier:verifier});if(gen!==this.#generation)throw Error('Sign-in cancelled.');this.#set(data);}
  get signedIn(){return !!this.#token;}
  async providers(){
    // No persistent, in-memory or browser-cached positive result: a policy edit applies on the next panel open or authorization preflight.
    try{
      const stamp=this.clock();if(!Number.isSafeInteger(stamp)||stamp<0)throw Error('Invalid clock.');
      const policyURL=PROVIDER_AVAILABILITY_URL+'?v='+String(stamp);
      const options={cache:'no-store',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(10000)};
      const [settings,policy]=await Promise.all([this.fetcher(PROJECT+'/auth/v1/settings',{...options,headers:{apikey:PUBLIC_KEY}}),this.fetcher(policyURL,options)]);
      if(!settings.ok||!policy.ok||(settings.url&&settings.url!==PROJECT+'/auth/v1/settings')||(policy.url&&policy.url!==policyURL))throw Error('Sign-in options could not be loaded.');
      const data=await settings.json(),p=parseProviderAvailability(await policy.text());
      if(!data?.external||typeof data.external!=='object'||Array.isArray(data.external))throw Error('Invalid authentication settings.');
      return Object.fromEntries(SOCIAL_PROVIDERS.map(id=>[id,!p.disabled.includes(id)&&(id.startsWith('custom:')?p.enabledCustom.includes(id):data.external[id]===true)]));
    }catch{return unavailableProviders();}
  }
  async request(path,body,token=null){
    const headers={apikey:PUBLIC_KEY,'Content-Type':'application/json'};
    if(token)headers.Authorization='Bearer '+token;
    let response;try{response=await this.fetcher(PROJECT+path,{method:'POST',headers,body:JSON.stringify(body),cache:'no-store',redirect:'error',credentials:'omit',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(15000)});}catch(e){throw Error(e.name==='TimeoutError'?'Authentication server timed out. Try again.':'Cannot reach the authentication server. Check your connection and retry.');}
    let data=null;
    try{data=await response.json();}catch{}
    if(!response.ok){
      const messages={invalid_credentials:'Incorrect email or password.',email_not_confirmed:'Confirm your email before signing in.',weak_password:'Choose a stronger password.',user_already_exists:'Account already exists. Try signing in.',email_exists:'Account already exists. Try signing in.',signup_disabled:'Account creation is currently disabled.',email_address_invalid:'Enter a valid email address.',email_address_not_authorized:'The authentication server does not permit confirmation emails to this address. The administrator must configure public signup email delivery.',email_provider_disabled:'Email signup is disabled on the authentication server.',over_request_rate_limit:'Too many attempts. Try again later.',captcha_failed:'The authentication server requires a CAPTCHA. Contact the administrator.',unexpected_failure:'Authentication service failed. Contact the administrator.',over_email_send_rate_limit:'Email registration is temporarily limited. Use an available social sign-in option instead.'};
      const code=data?.error_code??data?.code;
      throw Error(Object.hasOwn(messages,code)?messages[code]:response.status===401?'Sign in again.':response.status===409?'This record already exists.':response.status===429?'Too many requests. Try again later.':'Account request failed (HTTP '+response.status+(typeof code==='string'&&/^[a-z_]{1,60}$/.test(code)?', '+code:'')+').');
    }
    return data;
  }
  #set(data){
    if(!data?.access_token||!data?.refresh_token||!Number.isFinite(data.expires_in)||data.expires_in<=0)throw Error('Invalid authentication response.');
    this.#token=data.access_token;this.#refresh=data.refresh_token;this.#expires=this.clock()+data.expires_in*1000;this.store();
  }
  async signIn(email,password){
    if(!email||!password)throw Error('Email and password required.');
    this.clear();const gen=this.#generation;
    const data=await this.request('/auth/v1/token?grant_type=password',{email,password});
    if(gen!==this.#generation)throw Error('Sign-in cancelled.');
    this.#set(data);
  }
  async signUp(email,password,options={}){
    if(!email||password.length<8)throw Error('Enter a valid email and a password of at least 8 characters.');
    this.clear();const gen=this.#generation;
    const redirect=options.redirectTo?'?redirect_to='+encodeURIComponent(options.redirectTo):'';
    const body={email,password};if(options.challenge){body.code_challenge=options.challenge;body.code_challenge_method='s256';}if(options.name)body.data={display_name:options.name};
    const data=await this.request('/auth/v1/signup'+redirect,body);
    if(gen!==this.#generation)throw Error('Registration cancelled.');
    if(data?.access_token){this.#set(data);return true;}return false;
  }
  clear(){try{this.storage?.removeItem(this.sessionKey);}catch{}this.#generation++;this.#token=null;this.#refresh=null;this.#expires=0;this.#refreshing=null;}
  async signOut({everywhere=false}={}){
    const token=this.#token;this.clear();
    if(token)await this.request('/auth/v1/logout?scope='+(everywhere?'global':'local'),{},token);
  }
  async authenticatedToken({forceRefresh=false}={}){
    if(!this.#token)throw Error('Sign in first.');
    const gen=this.#generation;
    if(forceRefresh||this.clock()+30000>=this.#expires){
      if(!this.#refreshing){
        const refresh=this.#refresh;
        this.#refreshing=(async()=>{
          try{
            const data=await this.request('/auth/v1/token?grant_type=refresh_token',{refresh_token:refresh});
            if(gen!==this.#generation)throw Error('Session ended.');
            this.#set(data);
          }catch(e){if(gen===this.#generation)this.clear();throw e;}
          finally{if(gen===this.#generation)this.#refreshing=null;}
        })();
      }
      await this.#refreshing;
      if(gen!==this.#generation)throw Error('Session ended.');
    }
    return this.#token;
  }
  async rpc(name,args={}){
    if(!this.rpcNames.has(name))throw Error('Unsupported operation.');
    const gen=this.#generation,token=await this.authenticatedToken();
    const result=await this.request('/rest/v1/rpc/'+name,args,token);
    if(gen!==this.#generation)throw Error('Session ended.');
    return result;
  }
  async getUser(){
    const gen=this.#generation,token=await this.authenticatedToken();
    const response=await this.fetcher(PROJECT+'/auth/v1/user',{headers:{apikey:PUBLIC_KEY,Authorization:'Bearer '+token},cache:'no-store',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(15000)});
    if(!response.ok||gen!==this.#generation)throw Error('Identity could not be verified. Sign in again.');
    const user=await response.json();
    if(!user?.id||typeof user.id!=='string'||user.is_anonymous===true)throw Error('Verified Somniel account required.');
    return user;
  }
}

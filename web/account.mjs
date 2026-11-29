// Public client configuration. Session refresh tokens are scoped to browser-tab storage.
export const PROJECT='https://tbrqqjrzknhdnwcpkqro.supabase.co';
export const PUBLIC_KEY="sb_publishable_BlALANbrrBPf_0IHiuL7HQ_55P6XiTS";
const RPC=new Set(['confluence_profile','confluence_save_profile','confluence_find_contact','confluence_contacts','confluence_request_contact','confluence_accept_contact','confluence_remove_contact','confluence_save_permissions','confluence_friend_invite_create','confluence_friend_invite_list','confluence_friend_invite_read','confluence_friend_invite_answer','confluence_friend_invite_cancel','confluence_list_devices','confluence_register_device','confluence_revoke_device','confluence_create_invite','confluence_list_invites','confluence_read_invite','confluence_answer_invite','confluence_cancel_invite']);
export const SOCIAL_PROVIDERS=Object.freeze(['apple','google','azure','github','custom:amazon','facebook','twitter','linkedin_oidc','custom:tiktok','custom:reddit','custom:snapchat','custom:telegram','custom:line','discord','twitch']);
export function oauthURL(provider,redirectTo,challenge){
 if(!SOCIAL_PROVIDERS.includes(provider))throw Error('Unsupported sign-in provider.');
 if(typeof challenge!=='string'||!/^[A-Za-z0-9_-]{43}$/.test(challenge))throw Error('Invalid authentication challenge.');
 const target=new URL(redirectTo);
 if(target.protocol!=='https:'&&!(target.protocol==='http:'&&['localhost','127.0.0.1'].includes(target.hostname)))throw Error('Secure redirect required.');
 const url=new URL(PROJECT+'/auth/v1/authorize');
 const params={provider,redirect_to:target.href,code_challenge:challenge,code_challenge_method:'s256'};
 for(const [key,value] of Object.entries(params))url.searchParams.set(key,value);
 if(provider==='github')url.searchParams.set('scopes','user:email');
 return url.href;
}
export class Account {
  #token=null; #refresh=null; #expires=0; #generation=0; #refreshing=null;
  constructor(fetcher=(...args)=>globalThis.fetch(...args),clock=Date.now,storage=null){this.fetcher=fetcher;this.clock=clock;this.storage=storage;}
  store(){try{if(this.#refresh)this.storage?.setItem('confluence.session.v1',this.#refresh);}catch{}}
  async restore(){let refresh;try{refresh=this.storage?.getItem('confluence.session.v1');}catch{}if(!refresh)return false;return this.restoreWith(refresh);}
  async restoreWith(refresh){const gen=this.#generation;try{const data=await this.request('/auth/v1/token?grant_type=refresh_token',{refresh_token:refresh});if(gen!==this.#generation)return false;this.#set(data);return true;}catch(e){if(gen===this.#generation)this.clear();throw e;}}
  async exchangeCode(code,verifier){this.clear();const gen=this.#generation;const data=await this.request('/auth/v1/token?grant_type=pkce',{auth_code:code,code_verifier:verifier});if(gen!==this.#generation)throw Error('Sign-in cancelled.');this.#set(data);}
  get signedIn(){return !!this.#token;}
  async providers(){const response=await this.fetcher(PROJECT+'/auth/v1/settings',{headers:{apikey:PUBLIC_KEY},cache:'no-store',credentials:'omit',signal:AbortSignal.timeout(10000)});if(!response.ok)throw Error('Sign-in options could not be loaded.');const data=await response.json();return Object.fromEntries(SOCIAL_PROVIDERS.map(p=>[p,data.external?.[p]===true]));}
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
  clear(){try{this.storage?.removeItem('confluence.session.v1');}catch{}this.#generation++;this.#token=null;this.#refresh=null;this.#expires=0;this.#refreshing=null;}
  async signOut(){
    const token=this.#token;this.clear();
    if(token)await this.request('/auth/v1/logout?scope=local',{},token);
  }
  async rpc(name,args={}){
    if(!RPC.has(name))throw Error('Unsupported operation.');
    if(!this.#token)throw Error('Sign in first.');
    const gen=this.#generation;
    if(this.clock()+30000>=this.#expires){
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
    const result=await this.request('/rest/v1/rpc/'+name,args,this.#token);
    if(gen!==this.#generation)throw Error('Session ended.');
    return result;
  }
  list(){return this.rpc('confluence_list_devices');}
  register(name,fingerprint){
    name=name.trim();fingerprint=fingerprint.trim().toLowerCase().replaceAll(':','');
    if(!name||name.length>120||!/^[0-9a-f]{64}$/.test(fingerprint))throw Error('Enter a device name and SHA-256 certificate fingerprint.');
    return this.rpc('confluence_register_device',{p_name:name,p_fingerprint:fingerprint});
  }
  revoke(id){
    if(!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id))throw Error('Invalid device identifier.');
    return this.rpc('confluence_revoke_device',{p_id:id});
  }
}
export async function certificateFingerprint(file,crypto=globalThis.crypto){
  if(!file||file.size<1||file.size>65536)throw Error('Choose a DER public certificate (maximum 64 KiB).');
  const data=await file.arrayBuffer();
  // Native identities are DER certificates, not PEM keys. This is a fingerprint,
  // not certificate validation or cryptographic proof of possession.
  if(new Uint8Array(data)[0]!==0x30)throw Error('Expected a DER-encoded public certificate.');
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),x=>x.toString(16).padStart(2,'0')).join('');
}

let storage=null;try{storage=globalThis.sessionStorage;}catch{}
export const account=new Account(undefined,undefined,storage);

// Native Confluence identity bridge. No credentials, verifier, account storage,
// messaging permission, or remote device state ever enters the browser relay.
export const CALLBACK='https://marcusdhaynes.github.io/Confluence/';
export const LAUNCH=CALLBACK+'native-auth-launch.html';
export const PROJECT='https://tbrqqjrzknhdnwcpkqro.supabase.co';
export const MARKER='confluence.native.oauth.v1';
const AGE=300000;
const validNonce=s=>typeof s==='string'&&/^[A-Za-z0-9_-]{32}$/.test(s);
const validChallenge=s=>typeof s==='string'&&/^[A-Za-z0-9_-]{43}$/.test(s);
const validProvider=s=>s==='google'||s==='custom:telegram';
const validCode=s=>typeof s==='string'&&/^[A-Za-z0-9._~+/=-]{1,2048}$/.test(s);
const single=(p,k)=>p.getAll(k).length===1?p.get(k):null;
export function nativeLaunch(raw,storage,now=Date.now()){
 const u=new URL(raw),p=new URLSearchParams(u.hash.slice(1));
 if(u.origin+u.pathname!==LAUNCH||u.search||[...p].length!==3)throw Error('Invalid sign-in request.');
 const nonce=single(p,'nonce'),challenge=single(p,'challenge'),provider=single(p,'provider');
 if(!validNonce(nonce)||!validChallenge(challenge)||!validProvider(provider))throw Error('Invalid sign-in request.');
 storage.setItem(MARKER,JSON.stringify({nonce,provider,started:now}));
 const out=new URL(PROJECT+'/auth/v1/authorize');out.search=new URLSearchParams({provider,redirect_to:CALLBACK,code_challenge:challenge,code_challenge_method:'s256'});
 return out.href;
}
export function nativeReturn(raw,storage,now=Date.now()){
 const u=new URL(raw);
 if(u.origin+u.pathname!==CALLBACK)return null;
 const saved=storage.getItem(MARKER);if(saved===null)return null;
 storage.removeItem(MARKER);
 let marker;try{marker=JSON.parse(saved)}catch{return {error:true}};
 if(!validNonce(marker?.nonce)||!validProvider(marker?.provider)||!Number.isFinite(marker?.started)||now<marker.started||now-marker.started>AGE)return {error:true};
 const code=single(u.searchParams,'code'),error=single(u.searchParams,'error');
 const good=validCode(code)&&!error&&!u.searchParams.has('error')&&!u.hash&&[...u.searchParams].length===1;
 const q=new URLSearchParams(good?{nonce:marker.nonce,code}:{nonce:marker.nonce,error:'cancelled'});
 return {uri:'com.somniel.confluence://auth/return?'+q,error:!good};
}
export function handleNativeReturn(win){
 let result;try{result=nativeReturn(win.location.href,win.sessionStorage)}catch{return false}
 if(!result)return false;
 win.history.replaceState(null,'',win.location.pathname);
 const d=win.document,p=d.createElement('main'),h=d.createElement('h1'),msg=d.createElement('p');
 h.textContent=result.error?'Sign-in did not complete':'Return to Confluence';
 msg.textContent=result.error?'Return to the app to retry sign-in.':'Complete the secure return to the native app.';
 p.append(h,msg);
 if(result.uri){const button=d.createElement('a');button.href=result.uri;button.textContent='Open Confluence';button.rel='noreferrer';button.className='button primary';p.append(button)}
 d.body.replaceChildren(p);
 if(result.uri)try{win.location.replace(result.uri)}catch{}
 return true;
}

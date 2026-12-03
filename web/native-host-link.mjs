// Durable, narrowly scoped host-link proof. Never persist an access or refresh token here.
import {PROJECT,PUBLIC_KEY} from './somniel-identity.mjs';
const DB='confluence-host-link-v1',KEY='proof',PENDING='confluence.native-link.pending';
const valid=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const random=()=>Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>b.toString(16).padStart(2,'0')).join('');
async function storage(value){
 const db=await new Promise((resolve,reject)=>{const r=indexedDB.open(DB,1);r.onupgradeneeded=()=>r.result.createObjectStore('records');r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);});
 try{return await new Promise((resolve,reject)=>{const tx=db.transaction('records',value===undefined?'readonly':'readwrite'),s=tx.objectStore('records'),r=value===undefined?s.get(KEY):value===null?s.delete(KEY):s.put(value,KEY);let result;r.onsuccess=()=>result=r.result;tx.oncomplete=()=>resolve(result);tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error);});}finally{db.close();}
}
export async function rememberHostLink(account,device=null){
 if(!account.signedIn)return false;
 const user=await account.getUser();const old=await storage();
 let proof=old?.owner===user.id&&old.deviceId===(device?.id||null)&&valid(old.proof)?old.proof:random();
 if(await account.rpc('confluence_native_link',{p_action:'remember',p_proof:proof})!==true){
  proof=random();if(await account.rpc('confluence_native_link',{p_action:'remember',p_proof:proof})!==true)return false;
 }
 if(device?.id&&valid(device.secret)){if(await account.rpc('confluence_native_link_device',{p_proof:proof,p_device:device.id,p_device_secret:device.secret})!==true)return false;}
 await storage({owner:user.id,proof,deviceId:device?.id||null});return true;
}
export async function forgetHostLink(account){
 clearPendingHostLink();
 const record=await storage();await storage(null);
 if(valid(record?.proof)&&account.signedIn)await account.rpc('confluence_native_link',{p_action:'forget',p_proof:record.proof}).catch(()=>{});
}
export async function authorizeHostLink(challenge){
 if(!valid(challenge))return false;
 const record=await storage();if(!valid(record?.proof))return false;
 const response=await fetch(PROJECT+'/rest/v1/rpc/confluence_native_link',{method:'POST',headers:{apikey:PUBLIC_KEY,'Content-Type':'application/json'},body:JSON.stringify({p_action:'link',p_proof:record.proof,p_challenge:challenge}),cache:'no-store',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(8000)});
 return response.ok&&await response.json()===true;
}
export function pendingHostLink(challenge){
 try{if(valid(challenge))sessionStorage.setItem(PENDING,challenge);const p=sessionStorage.getItem(PENDING);return valid(p)?p:null;}catch{return null;}
}
export function clearPendingHostLink(expected=null){try{if(!expected||sessionStorage.getItem(PENDING)===expected)sessionStorage.removeItem(PENDING);}catch{}}
export async function completeHostLink(account,challenge,device=null){
 // Remember the native Connect challenge before any network operation.
 // A temporary error must not lose the user's explicit pending request.
 const p=pendingHostLink(challenge);
 if(!await rememberHostLink(account,device)||!account.signedIn||!p)return false;
 if(await authorizeHostLink(p)){clearPendingHostLink(p);return true;}return false;
}

import {account} from './account.mjs?v=20261202-quick-connect';
import {validId,description} from './signaling.mjs';
const DB='confluence-device-identity-v1';
async function storage(owner,value){
 const db=await new Promise((resolve,reject)=>{const r=indexedDB.open(DB,1);r.onupgradeneeded=()=>r.result.createObjectStore('identities');r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);});
 try{return await new Promise((resolve,reject)=>{const tx=db.transaction('identities',value===undefined?'readonly':'readwrite'),store=tx.objectStore('identities'),r=value===undefined?store.get(owner):value===null?store.delete(owner):store.put(value,owner);let result;r.onsuccess=()=>{result=r.result;};tx.oncomplete=()=>resolve(result);tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error);});}finally{db.close();}
}
const hex=bytes=>Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
// Older WebRTC engines expose the fingerprint in the SDP but not on RTCCertificate.
export async function certificateFingerprint(certificate){
 const normalize=v=>String(v||'').replace(/:/g,'').toLowerCase();
 const direct=normalize(certificate.getFingerprints?.().find(x=>x.algorithm.toLowerCase()==='sha-256')?.value);
 if(/^[a-f0-9]{64}$/.test(direct))return direct;
 const peer=new RTCPeerConnection({certificates:[certificate],iceServers:[]});
 try{
  peer.createDataChannel('identity-probe');
  const offer=await peer.createOffer();
  const fingerprint=normalize(offer.sdp.match(/^a=fingerprint:sha-256 ([0-9a-f:]+)\r?$/im)?.[1]);
  if(!/^[a-f0-9]{64}$/.test(fingerprint))throw Error('This browser cannot generate a secure device certificate.');
  return fingerprint;
 }finally{peer.close();}
}
export class OwnedDevices{
 constructor(){this.local=null;this.owner=null;this.generation=0;this.registering=null;}
 async load(){const gen=++this.generation;this.local=null;this.owner=null;if(!account.signedIn)return;const user=await account.getUser();const record=await storage(user.id);if(gen!==this.generation||!account.signedIn)return;this.owner=user.id;this.local=record?.id&&record.certificate?.expires>Date.now()?record:null;}
 clear(){this.generation++;this.local=null;this.owner=null;this.registering=null;}
 async list(){const rows=[];for(let offset=0;;offset+=200){const page=await account.rpc('confluence_owned_device',{p_action:'list',p_offset:offset});if(!Array.isArray(page))throw Error('Invalid device list');rows.push(...page);if(page.length<200)return rows;}}
 async register(name){
  if(this.registering)return this.registering;
  const job=this.registerOnce(name);this.registering=job;
  try{return await job;}finally{if(this.registering===job)this.registering=null;}
 }
 async registerOnce(name){
  if(!this.owner)await this.load();if(!this.owner||!account.signedIn)throw Error('Sign in first.');
  if(this.local)return this.local.id;
  const owner=this.owner,gen=this.generation;
  let record=await storage(owner);
  if(!record?.certificate||record.certificate.expires<=Date.now()){
   const certificate=await RTCPeerConnection.generateCertificate({name:'ECDSA',namedCurve:'P-256',expires:31536000000});
   const fingerprint=await certificateFingerprint(certificate);
   if(!/^[a-f0-9]{64}$/.test(fingerprint||''))throw Error('This browser cannot generate a device certificate.');
   record={certificate,fingerprint,secret:hex(crypto.getRandomValues(new Uint8Array(32)))};
   await storage(owner,record);
  }
  if(gen!==this.generation||!account.signedIn)throw Error('Account changed.');
  const id=validId(await account.rpc('confluence_owned_device',{p_action:'register',p_name:name.trim(),p_fingerprint:record.fingerprint,p_secret:record.secret}));
  record.id=id;await storage(owner,record);if(gen!==this.generation||!account.signedIn)throw Error('Account changed.');this.local=record;return id;
 }
 async forget(){const owner=this.owner;this.clear();if(owner)await storage(owner,null);}
 async call(action,args={}){const device=this.local;if(!device||!account.signedIn)throw Error('Register this device first.');return account.rpc('confluence_owned_device',{p_action:action,p_device:device.id,p_secret:device.secret,...args});}
 async read(id){const row=await this.call('read',{p_request:validId(id)});return row?{offer:row.offer===null?null:description('offer',row.offer),answer:row.answer===null?null:description('answer',row.answer)}:null;}
 async write(action,id,sdp){if(await this.call(action,{p_request:validId(id),p_sdp:description(action,sdp).sdp})!==true)throw Error('Device session expired or revoked.');}
}
export const owned=new OwnedDevices();

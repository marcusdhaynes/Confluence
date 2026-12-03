// Canonical Somniel Identity client, pinned recovery source. Confluence adds only its app-scoped RPC adapter.
import {SomnielIdentity} from './somniel-identity.mjs';
export {PROJECT,PUBLIC_KEY,SOCIAL_PROVIDERS,oauthURL} from './somniel-identity.mjs';
const RPC=['confluence_profile','confluence_save_profile','confluence_find_contact','confluence_contacts','confluence_contacts_v2','confluence_contacts_v3','confluence_save_permissions_v3','confluence_save_screen_access','confluence_request_contact','confluence_accept_contact','confluence_remove_contact','confluence_save_permissions','confluence_friend_invite_create','confluence_friend_invite_list','confluence_friend_invite_read','confluence_friend_invite_answer','confluence_friend_invite_cancel','confluence_list_devices','confluence_register_device','confluence_owned_device','confluence_quick_presence','confluence_native_link','confluence_native_link_device','confluence_revoke_device','confluence_create_invite','confluence_list_invites','confluence_read_invite','confluence_answer_invite','confluence_cancel_invite','confluence_browser_request_create','confluence_browser_request_list','confluence_browser_request_offer','confluence_browser_session_renew','confluence_screen_request_create','confluence_screen_request_list','confluence_screen_request_read','confluence_screen_request_offer','confluence_screen_request_answer','confluence_screen_request_cancel'];
export class Account extends SomnielIdentity {
 constructor(fetcher,clock,storage){super(fetcher,clock,storage,{sessionKey:'confluence.session.v1',rpcNames:RPC});}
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

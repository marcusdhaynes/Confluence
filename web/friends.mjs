import {validId,description} from './signaling.mjs';
export class FriendSignaling{
 constructor(account){this.account=account;}
 async create(label,sdp,contact){label=label.trim();if(!label||label.length>80)throw Error('Enter a screen name.');return validId(await this.account.rpc('confluence_friend_invite_create',{p_contact:validId(contact),p_label:label,p_offer:description('offer',sdp).sdp}));}
 async list(){const rows=await this.account.rpc('confluence_friend_invite_list');if(!Array.isArray(rows)||rows.length>20)throw Error('Invalid invitations');return rows.map(r=>({id:validId(r.id),label:String(r.label).slice(0,110)}));}
 async read(id){const rows=await this.account.rpc('confluence_friend_invite_read',{p_id:validId(id)});if(!Array.isArray(rows)||rows.length>1)throw Error('Invalid invitation');return rows.length?{offer:description('offer',rows[0].offer),answer:rows[0].answer===null?null:description('answer',rows[0].answer)}:null;}
 async answer(id,sdp){if(await this.account.rpc('confluence_friend_invite_answer',{p_id:validId(id),p_answer:description('answer',sdp).sdp})!==true)throw Error('Invitation expired or already answered.');}
 cancel(id){return this.account.rpc('confluence_friend_invite_cancel',{p_id:validId(id)});}
}
export class RequestSignaling{
 constructor(account){this.account=account;}
 async createRequest(contact){return validId(await this.account.rpc('confluence_browser_request_create',{p_contact:validId(contact)}));}
 async list(){const rows=await this.account.rpc('confluence_browser_request_list');if(!Array.isArray(rows)||rows.length>20)throw Error('Invalid screen requests');return rows.map(r=>({id:validId(r.id),contact_id:validId(r.contact_id),incoming:!!r.incoming,name:String(r.requester_name).slice(0,110),hasOffer:!!r.has_offer}));}
 async read(id){const rows=await this.account.rpc('confluence_screen_request_read',{p_id:validId(id)});if(!Array.isArray(rows)||rows.length>1)throw Error('Invalid screen request');return rows.length?{offer:rows[0].offer===null?null:description('offer',rows[0].offer),answer:rows[0].answer===null?null:description('answer',rows[0].answer)}:null;}
 async offer(id,sdp){if(await this.account.rpc('confluence_browser_request_offer',{p_id:validId(id),p_offer:description('offer',sdp).sdp})!==true)throw Error('Screen request expired.');}
 async answer(id,sdp){if(await this.account.rpc('confluence_screen_request_answer',{p_id:validId(id),p_answer:description('answer',sdp).sdp})!==true)throw Error('Screen request expired or already answered.');}
 cancel(id){return this.account.rpc('confluence_screen_request_cancel',{p_id:validId(id)});}
}

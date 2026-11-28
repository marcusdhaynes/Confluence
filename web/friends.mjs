import {validId,description} from './signaling.mjs';
export class FriendSignaling{
 constructor(account){this.account=account;}
 async create(label,sdp,contact){label=label.trim();if(!label||label.length>80)throw Error('Enter a screen name.');return validId(await this.account.rpc('confluence_friend_invite_create',{p_contact:validId(contact),p_label:label,p_offer:description('offer',sdp).sdp}));}
 async list(){const rows=await this.account.rpc('confluence_friend_invite_list');if(!Array.isArray(rows)||rows.length>20)throw Error('Invalid invitations');return rows.map(r=>({id:validId(r.id),label:String(r.label).slice(0,110)}));}
 async read(id){const rows=await this.account.rpc('confluence_friend_invite_read',{p_id:validId(id)});if(!Array.isArray(rows)||rows.length>1)throw Error('Invalid invitation');return rows.length?{offer:description('offer',rows[0].offer),answer:rows[0].answer===null?null:description('answer',rows[0].answer)}:null;}
 async answer(id,sdp){if(await this.account.rpc('confluence_friend_invite_answer',{p_id:validId(id),p_answer:description('answer',sdp).sdp})!==true)throw Error('Invitation expired or already answered.');}
 cancel(id){return this.account.rpc('confluence_friend_invite_cancel',{p_id:validId(id)});}
}
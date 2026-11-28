// Same-account invitations only. An invitation is not an unattended-access grant.
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export function validId(id){if(typeof id!=='string'||!UUID.test(id))throw Error('Choose a valid invitation.');return id;}
export function description(type,sdp){
 if(!['offer','answer'].includes(type)||typeof sdp!=='string'||!sdp.startsWith('v=0')||new TextEncoder().encode(sdp).length>200000)throw Error('Invalid signaling description.');
 return {type,sdp};
}
export class Signaling{
 constructor(account){this.account=account;}
 async create(label,sdp){
  label=label.trim();if(!label||label.length>80)throw Error('Enter a device label of 1–80 characters.');
  return validId(await this.account.rpc('confluence_create_invite',{p_label:label,p_offer:description('offer',sdp).sdp}));
 }
 async list(){
  const rows=await this.account.rpc('confluence_list_invites');
  if(!Array.isArray(rows)||rows.length>5)throw Error('Invalid invitation list.');
  return rows.map(r=>({id:validId(r.id),label:String(r.label).slice(0,80),expires_at:r.expires_at}));
 }
 async read(id){
  const rows=await this.account.rpc('confluence_read_invite',{p_id:validId(id)});
  if(!Array.isArray(rows)||rows.length>1)throw Error('Invalid invitation response.');
  if(!rows.length)return null;
  return {offer:description('offer',rows[0].offer),answer:rows[0].answer===null?null:description('answer',rows[0].answer)};
 }
 async answer(id,sdp){
  const ok=await this.account.rpc('confluence_answer_invite',{p_id:validId(id),p_answer:description('answer',sdp).sdp});
  if(ok!==true)throw Error('Invitation expired, cancelled or already answered.');
 }
 cancel(id){return this.account.rpc('confluence_cancel_invite',{p_id:validId(id)});}
}

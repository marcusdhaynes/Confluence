// Only an explicitly started browser-friend session may be recovered.
export const RECOVERY_DELAYS=Object.freeze([5000,8000,12000]);
export const INITIAL_RETRY_DELAYS=Object.freeze([3000,8000]);
export const DISCONNECT_GRACE=8000;
export const STABLE_RESET=30000;
export class RecoveryBudget{
 constructor({allowInitial=false}={}){this.attempts=0;this.initialAttempts=0;this.allowInitial=allowInitial;this.connectedAt=null;this.everConnected=false;}
 connected(now){this.everConnected=true;this.connectedAt=now;}
 next(now){if(!this.everConnected)return this.allowInitial?(INITIAL_RETRY_DELAYS[this.initialAttempts++]??null):null;if(this.connectedAt!==null&&now-this.connectedAt>=STABLE_RESET)this.attempts=0;this.connectedAt=null;return RECOVERY_DELAYS[this.attempts++]??null;}
}

// Only retry known transient errors on idempotent signaling reads.
// Never retry authorization failures, malformed data or signaling writes.
export function transientReadError(error){
 const message=String(error?.message??error);
 return /^(Authentication server timed out\. Try again\.|Cannot reach the authentication server\. Check your connection and retry\.|Too many requests\. Try again later\.)$/.test(message)||/^Account request failed \(HTTP (?:408|429|500|502|503|504)(?:, [a-z_]{1,60})?\)\.$/.test(message);
}
export async function retrySignalingRead(read,{active=()=>true,wait=ms=>new Promise(r=>setTimeout(r,ms)),onRetry=()=>{},delays=[1500,3500]}={}){
 for(let attempt=0;;attempt++){
  if(!active())throw Error('Connection cancelled.');
  try{const result=await read();if(!active())throw Error('Connection cancelled.');return result;}
  catch(error){
   if(!active()||!transientReadError(error)||attempt>=delays.length)throw error;
   onRetry(attempt+1);await wait(delays[attempt]);
  }
 }
}

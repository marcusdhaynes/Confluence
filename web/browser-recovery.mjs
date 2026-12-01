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

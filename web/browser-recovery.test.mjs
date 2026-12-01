import test from 'node:test';import assert from 'node:assert/strict';import {RecoveryBudget,RECOVERY_DELAYS,INITIAL_RETRY_DELAYS,STABLE_RESET,retrySignalingRead,transientReadError} from './browser-recovery.mjs';
test('never automatically retries an unestablished connection',()=>{assert.equal(new RecoveryBudget().next(0),null)});
test('bounded retry delays, stable session resets the budget',()=>{const b=new RecoveryBudget();b.connected(0);for(const delay of RECOVERY_DELAYS)assert.equal(b.next(1000),delay);assert.equal(b.next(1000),null);b.connected(2000);assert.equal(b.next(2000+STABLE_RESET),RECOVERY_DELAYS[0]);});
test('explicit Access gets bounded initial retries without consuming post-connect budget',()=>{const b=new RecoveryBudget({allowInitial:true});for(const delay of INITIAL_RETRY_DELAYS)assert.equal(b.next(0),delay);assert.equal(b.next(0),null);b.connected(1000);assert.equal(b.next(1100),RECOVERY_DELAYS[0]);});

test('temporary signaling errors are retried, permission errors are not',async()=>{
 const delays=[];let calls=0;
 assert.equal(await retrySignalingRead(async()=>{if(++calls<3)throw Error('Account request failed (HTTP 503).');return 'offer';},{wait:async ms=>delays.push(ms)}),'offer');
 assert.deepEqual(delays,[1500,3500]);
 calls=0;await assert.rejects(retrySignalingRead(async()=>{calls++;throw Error('Account request failed (HTTP 403).');},{wait:async()=>{}}),/403/);assert.equal(calls,1);
 assert.equal(transientReadError(Error('Sign in again.')),false);
 assert.equal(transientReadError(Error('Invalid screen request')),false);
});
test('cancellation stops retry before another read, budget is bounded',async()=>{
 let active=true,calls=0;const read=async()=>{calls++;throw Error('Cannot reach the authentication server. Check your connection and retry.');};
 await assert.rejects(retrySignalingRead(read,{active:()=>active,wait:async()=>{active=false;}}),/cancelled/);assert.equal(calls,1);
 calls=0;await assert.rejects(retrySignalingRead(read,{wait:async()=>{}}),/Cannot reach/);assert.equal(calls,3);
});

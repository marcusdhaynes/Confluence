import test from 'node:test';import assert from 'node:assert/strict';import {RecoveryBudget,RECOVERY_DELAYS,STABLE_RESET} from './browser-recovery.mjs';
test('never automatically retries an unestablished connection',()=>{assert.equal(new RecoveryBudget().next(0),null)});
test('bounded retry delays, stable session resets the budget',()=>{const b=new RecoveryBudget();b.connected(0);for(const delay of RECOVERY_DELAYS)assert.equal(b.next(1000),delay);assert.equal(b.next(1000),null);b.connected(2000);assert.equal(b.next(2000+STABLE_RESET),RECOVERY_DELAYS[0]);});

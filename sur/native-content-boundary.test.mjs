// Standalone design qualification, not production update code.
// Run: node --test sur/native-content-boundary.test.mjs
import assert from 'node:assert/strict';
import test from 'node:test';
import { generateKeyPairSync, sign, verify } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { TextDecoder } from 'node:util';

const {publicKey,privateKey}=generateKeyPairSync('ec',{namedCurve:'prime256v1'});
const wrong=generateKeyPairSync('ec',{namedCurve:'prime256v1'});
const candidate={schema:1,audience:'confluence-native-help',keyId:'synthetic-fixture-only',
 revision:2,minNativeVersion:233,maxNativeVersion:233,locale:'en',text:'Confluence release notes. Screen sharing documentation.'};
const payload=o=>Buffer.from(JSON.stringify(o));
const signature=(b,key=privateKey)=>sign('sha256',b,key);
function verifyFixture(bytes,sig,{revision=1,nativeVersion=233}={}){
 assert(bytes.length>0&&bytes.length<=8192,'bounded payload');
 assert(verify('sha256',bytes,publicKey,sig),'untrusted signature');
 const text=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
 const v=JSON.parse(text);
 const required=Object.keys(candidate).sort();
 assert.deepEqual(Object.keys(v).sort(),required,'closed schema');
 // Only canonical fixture serialization accepted. This also rejects duplicate keys.
 assert.equal(JSON.stringify(v),text,'canonical bytes');
 assert.equal(v.schema,1);assert.equal(v.audience,'confluence-native-help');assert.equal(v.keyId,'synthetic-fixture-only');
 assert(Number.isSafeInteger(v.revision)&&v.revision>revision,'rollback');
 assert(Number.isSafeInteger(v.minNativeVersion)&&Number.isSafeInteger(v.maxNativeVersion)&&v.minNativeVersion<=nativeVersion&&nativeVersion<=v.maxNativeVersion,'native mismatch');
 assert.equal(v.locale,'en');
 assert(typeof v.text==='string'&&v.text.length>0&&v.text.length<=4096);
 // Only simple printable informational text; no active content/URLs/escape characters.
 assert(/^[A-Za-z0-9 .,!?'":;()\-\n]+$/.test(v.text),'active or malformed text');
 assert(!/https?:|www\.|javascript:|data:|file:|intent:|\blink\b/i.test(v.text),'links prohibited');
 return Object.freeze({revision:v.revision,text:v.text});
}
function signed(o){const b=payload(o);return [b,signature(b)]}

test('verified informational text only',()=>assert.deepEqual(verifyFixture(...signed(candidate)),{revision:2,text:candidate.text}));
test('refuse altered, foreign-key, oversized, stale, incompatible, or executable data',()=>{
 const b=payload(candidate),s=signature(b); assert.throws(()=>verifyFixture(Buffer.from(b.toString().replace('release notes','silent control')),s));
 assert.throws(()=>verifyFixture(b,signature(b,wrong.privateKey)));
 assert.throws(()=>verifyFixture(Buffer.alloc(8193),s));
 for(const o of [{...candidate,revision:1},{...candidate,maxNativeVersion:232},{...candidate,appCommand:'x'},
   {...candidate,text:'<script>alert(1)</script>'},{...candidate,text:'https://example.com'},{...candidate,text:'data:text/html'}]){
   assert.throws(()=>verifyFixture(...signed(o)));
 }
 const duplicate=Buffer.from(b.toString().replace('"revision":2','"revision":3,"revision":2'));
 assert.throws(()=>verifyFixture(duplicate,signature(duplicate)));
});
const read=p=>readFileSync(new URL('../'+p,import.meta.url),'utf8');
test('baseline native consent and revocation invariant markers remain present (source check, not device proof)',()=>{
 const m=read('android/app/src/main/AndroidManifest.xml');
 assert.match(m,/android:name="\.HostActivity" android:exported="false"/);
 assert.match(m,/android:name="\.ScreenHostService" android:exported="false" android:foregroundServiceType="mediaProjection"/);
 assert.doesNotMatch(m,/AccessibilityService|BIND_ACCESSIBILITY_SERVICE/);
 const src='android/app/src/main/java/com/somniel/confluence/';
 const host=read(src+'HostActivity.java');
 assert.match(host,/Approve this viewer/);assert.match(host,/Share screen without audio or remote control/);
 assert.match(host,/createScreenCaptureIntent\(\),CONSENT/);
 assert.match(host,/result!=RESULT_OK\|\|data==null/);assert.match(host,/request==CONSENT&&approvedBind!=null&&approvedViewer!=null/);
 const service=read(src+'ScreenHostService.java');
 assert.match(service,/Confluence is sharing your screen/);assert.match(service,/Action\.Builder\(null,"Stop",halt\)/);
 assert.match(service,/MediaProjection\.Callback\(\)\{public void onStop\(\)\{stopSelf\(\);\}\}/);
 assert.match(service,/onTaskRemoved\(Intent root\)\{stopSelf\(\)/);
 const main=read(src+'MainActivity.java');
 assert.match(main,/s\.fresh\(\)&&s\.input\.arm\(\)/);
 assert.match(main,/onControl\(boolean granted\)\{s\.input\.grant\(granted\)/);
 assert.match(main,/onWindowFocusChanged\(boolean focused\).*?active\.input\.release\(\)/);
 assert.match(main,/onStop\(\)\{foreground=false;.*?stop\(\);/);
 const existing=read('android/app/src/androidTest/java/com/somniel/confluence/NativeSessionTest.java');
 assert.match(existing,/androidHostAuthenticatesAndStreams/);assert.match(existing,/onControl\(boolean granted\)\{assertFalse\(granted\);\}/);
});

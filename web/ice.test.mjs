import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DEFAULT_ICE_SERVERS,parseIceServers} from './ice.mjs';

test('default STUN servers are present',()=>{
  assert.equal(DEFAULT_ICE_SERVERS.length,2);
  assert.ok(DEFAULT_ICE_SERVERS.every(x=>String(x.urls).startsWith('stun:')));
});
test('accepts a STUN URL',()=>{
  assert.equal(parseIceServers('[{"urls":"stun:example.org:3478"}]')[0].urls,'stun:example.org:3478');
});
test('accepts authenticated TURN relay',()=>{
  const v=parseIceServers([{urls:['turn:relay.example.org:3478?transport=udp'],username:'u',credential:'p'}]);
  assert.equal(v[0].username,'u');
  assert.equal(v[0].credential,'p');
});
test('rejects TURN without credentials',()=>{
  assert.throws(()=>parseIceServers([{urls:'turn:relay.example.org:3478'}]),/username and credential/);
});
test('rejects unsupported URLs and malformed arrays',()=>{
  assert.throws(()=>parseIceServers([{urls:'https://example.org'}]),/invalid URL/);
  assert.throws(()=>parseIceServers([]),/1–8/);
  assert.throws(()=>parseIceServers([{urls:'stun:a'},{urls:'stun:b'},{urls:'stun:c'},{urls:'stun:d'},{urls:'stun:e'},{urls:'stun:f'},{urls:'stun:g'},{urls:'stun:h'},{urls:'stun:i'}]),/1–8/);
});

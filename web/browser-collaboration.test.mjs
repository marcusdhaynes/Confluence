import test from 'node:test';import assert from 'node:assert/strict';import {validFileOffer,safeFileName,MAX_FILE_BYTES} from './browser-collaboration.mjs';
const offer={id:'12345678-1234-1234-1234-123456789abc',name:'test.txt',size:64,sha:'a'.repeat(64)};
test('file metadata and size bounded; unsafe paths rejected',()=>{assert.equal(validFileOffer(offer),true);for(const m of [{...offer,size:MAX_FILE_BYTES+1},{...offer,size:-1},{...offer,name:'../secret'},{...offer,sha:'bad'},{...offer,id:'bad'}])assert.equal(validFileOffer(m),false);assert.equal(safeFileName('a/b\\c'),'a_b_c');});

import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {explicitMemoryWrite} from '../lib/write-intent.mjs';
test('new explicit-write gate rejects ordinary facts, quotes, negation and hypotheticals',()=>{
 for(const [message,expected] of JSON.parse(readFileSync('tests/write-intent-vectors.json','utf8')))assert.equal(explicitMemoryWrite(message),expected,message);
});

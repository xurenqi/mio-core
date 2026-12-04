import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash, webcrypto} from 'node:crypto';
import {nativeProbeTool, verifyNativeProbe} from '../lib/starport-native-probe.mjs';
if (!globalThis.crypto) globalThis.crypto = webcrypto;
const bytes = new TextEncoder().encode('Starport native file probe v1\n');
const args = {file:{file_id:'fixture-1',download_url:'https://example.invalid/not-used'}};
const host = {ownerVerified:true,designatedId:'fixture-1',readAuthorizedFixture:async(id,max)=>{
  assert.equal(id,'fixture-1'); assert.equal(max,bytes.length+1); return bytes;
}};
test('descriptor marks the native file input',()=>{
  assert.deepEqual(nativeProbeTool._meta['openai/fileParams'],['file']);
  assert.deepEqual(nativeProbeTool.inputSchema.properties.file.required,['file_id','download_url']);
});
test('exact synthetic bytes and checksum; URL is not passed to reader',async()=>{
  assert.deepEqual(await verifyNativeProbe(args,host),{ok:true,bytes:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')});
});
test('owner and host unavailable fail closed',async()=>{
  const reader=()=>assert.fail('must not read');
  assert.equal((await verifyNativeProbe(args,{...host,ownerVerified:false,readAuthorizedFixture:reader})).code,'owner_required');
  assert.equal((await verifyNativeProbe(args,{ownerVerified:true})).code,'host_unavailable');
});
test('invalid fields and foreign fixture rejected before read',async()=>{
  const h={...host,readAuthorizedFixture:()=>assert.fail('must not read')};
  for(const a of [{}, {...args,extra:1}, {file:{...args.file,path:'/tmp/test'}},{file:{file_id:'fixture-1'}},{file:{...args.file,mime_type:7}}])
    assert.equal((await verifyNativeProbe(a,h)).code,'invalid_arguments');
  assert.equal((await verifyNativeProbe({file:{...args.file,file_id:'foreign'}},h)).code,'fixture_not_designated');
});
test('wrong, oversized and nonbinary fixtures rejected',async()=>{
  for(const b of [new Uint8Array(bytes.length),new Uint8Array(bytes.length+1),'not bytes'])
    assert.equal((await verifyNativeProbe(args,{...host,readAuthorizedFixture:async()=>b})).code,'fixture_mismatch');
});
test('host errors sanitized',async()=>{
  assert.deepEqual(await verifyNativeProbe(args,{...host,readAuthorizedFixture:async()=>{throw Error('internal details');}}),{ok:false,code:'host_read_failed'});
});

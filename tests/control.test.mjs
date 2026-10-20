import test from 'node:test';
import assert from 'node:assert/strict';
import {normalize,canonical,sha,sign,verify,validateResult} from '../lib/control-protocol.mjs';
const access_token='a'.repeat(64);
test('default commands cannot silently request root; unknown fields rejected',()=>{
  assert.deepEqual(normalize('execute_server_command',{access_token,command:'id',request_key:'a'.repeat(16)}).payload,{command:'id',cwd:'/home/admin',timeout_seconds:30,as_root:false});
  for(const extra of [{as_root:'true'},{sudo:true},{timeout_seconds:121},{cwd:'relative'},{command:'\0'}])assert.throws(()=>normalize('execute_server_command',{access_token,command:'id',request_key:'a'.repeat(16),...extra}));
});
test('write requires optimistic hash and bounded UTF-8',()=>{
  const a={access_token,path:'/tmp/test',request_key:'b'.repeat(16),content:'中文',expected_sha256:'absent'};
  assert.equal(normalize('write_server_file',a).payload.as_root,false);
  for(const extra of [{content:'中'.repeat(12000)},{expected_sha256:'bad'},{content:'\ud800'},{mode:'0777'}])assert.throws(()=>normalize('write_server_file',{...a,...extra}));
});
test('canonical protocol digest stable across key order and Unicode',async()=>{
  assert.equal(canonical({z:'中文',a:{b:1,a:false}}),'{"a":{"a":false,"b":1},"z":"中文"}');
  assert.equal(await sha('abc'),'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
  const key='a'.repeat(64),s=await sign(key,'payload');
  assert.equal(await verify(key,'payload',s),true);assert.equal(await verify(key,'other',s),false);
});
test('invalid result and combined output limit rejected',()=>{
  const r={status:'succeeded',exit_code:0,stdout:'ok',stderr:'',truncated:false,started_at:1,finished_at:2,data:null};
  validateResult(r);assert.throws(()=>validateResult({...r,stdout:'x'.repeat(32768),stderr:'x'}));assert.throws(()=>validateResult({...r,status:'pending'}));
});

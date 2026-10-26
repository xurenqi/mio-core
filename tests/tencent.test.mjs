import {test} from 'node:test';
import assert from 'node:assert/strict';
import {tencentArgs} from '../lib/tencent-protocol.mjs';
const args={request_key:'test_tencent_123456',command:'uptime'};
test('exact read list cannot be widened by shell syntax or privilege',()=>{
 assert.equal(tencentArgs('execute_tencent_server_command',args).needsApproval,false);
 for(const command of ['uptime; touch /tmp/test','uptime\nwhoami','sudo uptime','cat /etc/shadow'])assert.equal(tencentArgs('execute_tencent_server_command',{...args,command}).needsApproval,true);
 assert.equal(tencentArgs('execute_tencent_server_command',{...args,as_root:true}).needsApproval,true);
});
test('reject unknown fields invalid types and job identifiers',()=>{
 for(const change of [{server_id:'singapore-cloud'},{as_root:'false'},{command:''},{command:'a\0b'},{request_key:'short'}])assert.throws(()=>tencentArgs('execute_tencent_server_command',{...args,...change}));
 assert.throws(()=>tencentArgs('get_tencent_server_status',{as_root:true}));
 assert.throws(()=>tencentArgs('get_tencent_server_job_result',{job_id:'bad'}));
});

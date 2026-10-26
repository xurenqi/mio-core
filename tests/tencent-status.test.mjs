import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fetchTencentStatus} from '../lib/tencent-status-client.mjs';
import {sign,verify} from '../lib/control-protocol.mjs';
const key='test-key-123456789012345678901234567890';
function upstream(change={},badSignature=false){return async(url,opts)=>{
 assert.equal(url,'https://control.clemio.top/status');assert.equal(opts.redirect,'manual');
 const h=opts.headers;assert.ok(await verify(key,'tencent-status-request-v1\nGET\n/status\n'+h['x-control-timestamp']+'\n'+h['x-control-nonce'],h['x-control-signature']));
 const raw=JSON.stringify({server_id:'tencent-43.142.144.10',collected_at:Math.floor(Date.now()/1000),uptime_seconds:10,memory_total_bytes:4000,memory_available_bytes:3000,disk_total_bytes:60000,disk_free_bytes:50000,services:{'memory-core':'active','cloudflared':'active','tencent-control-readonly':'active'},...change});
 return new Response(raw,{headers:{'x-control-signature':badSignature?'0'.repeat(64):await sign(key,'tencent-status-response-v1\n'+h['x-control-nonce']+'\n'+raw)}});
};}
test('fixed HTTPS target and signed fresh response',async()=>assert.equal((await fetchTencentStatus(key,upstream())).server_id,'tencent-43.142.144.10'));
test('reject invalid identity timestamps contents signatures redirects and oversized responses',async()=>{
 for(const change of [{server_id:'singapore-cloud'},{collected_at:1},{memory_available_bytes:9000},{services:{}},{extra:'unexpected'}])await assert.rejects(fetchTencentStatus(key,upstream(change)));
 await assert.rejects(fetchTencentStatus(key,upstream({},true)));
 await assert.rejects(fetchTencentStatus(key,async()=>new Response(null,{status:302,headers:{location:'https://other.test'}})));
 await assert.rejects(fetchTencentStatus(key,async()=>new Response('a'.repeat(20001))));
});

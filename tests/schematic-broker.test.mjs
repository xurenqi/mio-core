import assert from 'node:assert/strict';
import {createHmac} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';
import {createBroker, schemaInfo, SCHEMATIC_TOOLS, validateRequest} from '../lib/schematic-broker.mjs';

// Exercise the production SQL against SQLite, rather than mirroring SQL in mocks.
class D1 {
  constructor() { this.sqlite = new DatabaseSync(':memory:'); }
  prepare(sql) {
    const database=this.sqlite;
    const make=args=>({bind:(...next)=>make(next),run:async()=>database.prepare(sql).run(...args),first:async()=>database.prepare(sql).get(...args)??null});
    return make([]);
  }
  close(){this.sqlite.close();}
}
const secret='test-only-secret-'.repeat(3);
const hmac=text=>createHmac('sha256',secret).update(text).digest('hex');
const example=schemaInfo().example;
const clone=value=>JSON.parse(JSON.stringify(value));
const key=i=>'test-request-key-'+i;
const args=i=>({request_key:key(i),operation:'simulate',model:clone(example),events:[{time_us:1000,device:'SB1',pressed:true}],time_us:50000,include_svg:true});
const valid=i=>({request_key:key(i),operation:'validate',model:clone(example)});
let time=1793500000, counter=1;
const uuid=()=>`00000000-0000-4000-8000-${String(counter++).padStart(12,'0')}`;
function setup(){const db=new D1();return {db,broker:createBroker({db,secret,now:()=>time,uuid,randomToken:()=> 'a'.repeat(64)})};}
async function call(broker,body,alter={}){
  const raw=JSON.stringify(body),timestamp=String(time);
  const headers={'content-type':'application/json','x-mio-schematic-time':timestamp,'x-mio-schematic-signature':hmac('mio-schematic-request-v1\n'+timestamp+'\nPOST\n/api/schematic-agent\n'+raw),...alter};
  const response=await broker.machine(new Request('https://test.invalid/api/schematic-agent',{method:'POST',headers,body:raw}));
  const text=await response.text();
  if(response.status===200)assert.equal(response.headers.get('x-mio-schematic-signature'),hmac('mio-schematic-response-v1\n'+body.nonce+'\n'+text));
  return {status:response.status,body:JSON.parse(text)};
}
assert.deepEqual(SCHEMATIC_TOOLS.map(t=>t.name),['schematic_schema','schematic_submit','schematic_result']);
assert.equal(validateRequest(args(1)).include_trace,true);
assert.throws(()=>validateRequest({...valid(1),extra:1}),/invalid fields/);
assert.throws(()=>validateRequest({...args(1),time_us:true}),/expected integer/);
assert.throws(()=>validateRequest({...args(1),time_us:60000001}),/expected integer/);
assert.throws(()=>validateRequest({...args(1),include_svg:'yes'}),/boolean/);
assert.throws(()=>validateRequest({...args(1),events:[{time_us:50001,device:'SB1',pressed:true}]}),/expected integer/);
assert.throws(()=>validateRequest({...args(1),events:[{time_us:1,device:'SB1',pressed:1}]}),/boolean/);
assert.throws(()=>validateRequest({...valid(1),events:[]}),/validate: only/);
assert.throws(()=>validateRequest({...valid(1),model:{...example,_grid:{}}}),/compile the edited wiring/);
assert.throws(()=>validateRequest({...valid(1),model:{...example,rungs:[{coil:'KA1',logic:{series:[{contact:'SB'}]}}]}}),/model.rungs\[0\].logic.*at least two/);
assert.throws(()=>validateRequest({...valid(1),model:{...example,devices:Array(129).fill({})}}),/at most 128/);
assert.throws(()=>validateRequest({...valid(1),model:{...example,note:'x'.repeat(131072)}}),/maximum 128 KiB/);
let nested={contact:'SB'};for(let i=0;i<66;i++)nested={series:[nested,{contact:'SB'}]};
assert.throws(()=>validateRequest({...valid(1),model:{...example,rungs:[{coil:'KA1',logic:nested}]}}),/depth exceeds/);

{
  const {db,broker}=setup();
  try {
    const user=await broker.submit('owner-A',valid('private'));
    assert.equal((await call(broker,{action:'probe',nonce:uuid(),model:example})).status,400);
    const probe=(await call(broker,{action:'probe',nonce:uuid()})).body.probe;
    assert.equal(probe.status,'pending');
    const stored=JSON.parse(db.sqlite.prepare('SELECT request_json FROM schematic_jobs WHERE request_id=?').get(probe.request_id).request_json);
    assert.equal(stored.operation,'simulate');assert.equal(stored.include_svg,true);assert.equal(stored.time_us,50000);
    assert.deepEqual(stored.model.rungs[0].logic,{parallel:[{contact:'SB'},{contact:'KA_NO'}]});
    assert.equal((await call(broker,{action:'probe_result',nonce:uuid(),request_id:user.request_id})).status,404);
    assert.equal((await call(broker,{action:'probe_result',nonce:uuid(),request_id:probe.request_id})).body.probe.status,'pending');
    await assert.rejects(()=>broker.result('owner-A',probe.request_id),/not_found/);
  } finally {db.close();}
}
{
  const {db,broker}=setup();
  try {
    const submitted=await broker.submit('owner-A',args(1));assert.equal(submitted.status,'pending');
    assert.equal((await broker.submit('owner-A',{...args(1),model:{rungs:example.rungs,contacts:example.contacts,devices:example.devices,voltage:'DC24V'}})).request_id,submitted.request_id);
    await assert.rejects(()=>broker.submit('owner-A',{...args(1),time_us:49999}),/request_key_conflict/);
    await assert.rejects(()=>broker.result('owner-B',submitted.request_id),/not_found/);
    assert.equal((await broker.result('owner-A',submitted.request_id)).status,'pending');
    assert.equal((await call(broker,{action:'poll',nonce:uuid()},{'x-mio-schematic-signature':'b'.repeat(64)})).status,401);
    assert.equal((await call(broker,{action:'poll',nonce:uuid()},{Origin:'https://other.invalid'})).status,403);
    assert.equal((await call(broker,{action:'poll',nonce:uuid(),extra:1})).status,400);
    const polled=await call(broker,{action:'poll',nonce:uuid()});assert.equal(polled.status,200);
    assert.equal(polled.body.job.request_id,submitted.request_id);
    assert.equal(polled.body.job.request.request_key,undefined);
    assert.equal(polled.body.job.request.model.voltage,'DC24V');
    assert.equal((await call(broker,{action:'poll',nonce:uuid()})).body.job,null);
    assert.equal((await broker.result('owner-A',submitted.request_id)).status,'running');
    const result={ok:true,result:{engine:'relay-v3.1',snapshot:{},trace:[],svg:'<svg/>'}};
    const ack={action:'ack',nonce:uuid(),request_id:submitted.request_id,lease_token:polled.body.job.lease_token,result};
    assert.equal((await call(broker,{...ack,lease_token:'b'.repeat(64)})).status,409);
    assert.equal((await call(broker,ack)).status,200);
    assert.equal((await call(broker,{...ack,nonce:uuid()})).body.accepted,true);
    assert.equal((await call(broker,{...ack,nonce:uuid(),result:{ok:false,error:'different result'}})).status,409);
    assert.equal((await call(broker,{...ack,nonce:uuid(),result:{ok:true,result:{},unexpected:1}})).status,400);
    const loaded=await broker.result('owner-A',submitted.request_id);assert.equal(loaded.status,'completed');assert.equal(loaded.ok,true);assert.equal(loaded.result.svg,'<svg/>');
    assert.equal(db.sqlite.prepare('SELECT request_json FROM schematic_jobs WHERE request_id=?').get(submitted.request_id).request_json,'{}');
  } finally { db.close(); }
}
{
  const {db,broker}=setup();
  try {
    const requests=[];for(let i=1;i<=4;i++)requests.push(await broker.submit('A',valid(i)));
    await assert.rejects(()=>broker.submit('A',valid(5)),/queue_full/);
    assert.equal((await broker.submit('B',valid(5))).status,'pending');
    time+=121;
    assert.equal((await broker.result('A',requests[0].request_id)).status,'expired');
    assert.equal((await call(broker,{action:'poll',nonce:uuid()})).body.job,null);
    assert.equal((await broker.submit('A',valid(6))).status,'pending');
    const job=(await call(broker,{action:'poll',nonce:uuid()})).body.job;
    const failure={action:'ack',nonce:uuid(),request_id:job.request_id,lease_token:job.lease_token,result:{ok:false,error:'invalid composition'}};
    assert.equal((await call(broker,failure)).status,200);
    assert.equal((await broker.result('A',job.request_id)).status,'failed');
    time+=86521;await broker.submit('A',valid(7));
    await assert.rejects(()=>broker.result('A',requests[0].request_id),/not_found/);
  } finally { db.close(); }
}
{
  const {db,broker}=setup();
  try {
    const raw='x'.repeat(1048577), timestamp=String(time);
    const response=await broker.machine(new Request('https://test.invalid/api/schematic-agent',{method:'POST',headers:{'content-type':'application/json','x-mio-schematic-time':timestamp},body:raw}));
    assert.equal(response.status,413);
    const disabled=createBroker({db,secret:''});
    assert.equal((await disabled.machine(new Request('https://test.invalid/api/schematic-agent',{method:'POST'}))).status,503);
  } finally { db.close(); }
}
console.log('Broker passed: model format/limits, singleton rejection, real SQLite queue/CAS/idempotency/scoping/expiry, HMAC request and response, no-replay claim, acknowledgement/failure and request-size guards.');

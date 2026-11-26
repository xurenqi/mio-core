import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {sign,verify,sha} from '../lib/control-protocol.mjs';
import {registerYuexiDispatch,freshYuexiDecision} from '../lib/yuexi-dispatch.mjs';
import {setYuexiGrant,callYuexi} from '../lib/yuexi-client.mjs';

const secret='fictional-test-key-only-000000000000000000';
const owner='a'.repeat(64), nonce='9b027270-355c-4356-8a16-2ff75689828c';
function fixture(){
 const sql=new DatabaseSync(':memory:');
 for(const f of ['0006_yuexi_grants','0007_yuexi_authorization','0008_yuexi_dispatch'])
  sql.exec(readFileSync(`drizzle/${f}.sql`,'utf8'));
 const db={prepare(q){return {bind(...args){return {async run(){return sql.prepare(q).run(...args)},async first(){return sql.prepare(q).get(...args)}}}}}};
 return {sql,db};
}
async function setup(limited=true){
 const f=fixture();await setYuexiGrant(f.db,owner,{action:'authorize',limited,minutes:60},1000);
 assert.equal(await registerYuexiDispatch(f.db,owner,'synthetic-request', 'fictional-envelope',nonce,1000),true);
 return f;
}
async function decision(db,overrides={},signatureValid=true){
 const raw=JSON.stringify({owner,request_key:'synthetic-request',envelope_sha256:await sha('fictional-envelope'),nonce,
  challenge:crypto.randomUUID(),phase:'context',timestamp:1001,...overrides});
 const result=await freshYuexiDecision({db,secret,raw,signature:signatureValid?await sign(secret,'mio-yuexi-fresh-v1\n'+raw):'0'.repeat(64),now:1001});
 assert.equal(await verify(secret,'mio-yuexi-fresh-reply-v1\n'+result.body,result.signature),true);
 return JSON.parse(result.body).allowed;
}
test('real SQL: fresh context, one dispatch, replay denied, exact principal and envelope',async()=>{
 const {db}=await setup();
 assert.equal(await decision(db,{owner:'b'.repeat(64)}),false);
 assert.equal(await decision(db,{envelope_sha256:'c'.repeat(64)}),false);
 assert.equal(await decision(db,{request_key:'another-request'}),false);
 await assert.rejects(decision(db,{},false),/unauthorized/);
 assert.equal(await decision(db),true);
 assert.equal(await decision(db,{phase:'dispatch'}),true);
 assert.equal(await decision(db,{phase:'dispatch'}),false);
 assert.equal(await decision(db),false);
});
test('real SQL: revocation, expiration and revoke/regrant invalidate old requests',async()=>{
 for(const limited of [true,false]){
  const {db}=await setup(limited);
  assert.equal(await decision(db),true);
  await setYuexiGrant(db,owner,{action:'save',limited:!limited,minutes:240},1001);
  assert.equal(await decision(db),true);
  await setYuexiGrant(db,owner,{action:'revoke'},1001);
  assert.equal(await decision(db,{phase:'dispatch'}),false);
  await setYuexiGrant(db,owner,{action:'authorize',limited,minutes:60},1001);
  assert.equal(await decision(db),false);
 }
 const {db,sql}=await setup();sql.exec('UPDATE yuexi_grants SET expires=1001');
 assert.equal(await decision(db),false);
});
test('registration fails closed, callback expires and unregistered requests cannot dispatch',async()=>{
 const {db,sql}=await setup();
 assert.equal(await registerYuexiDispatch(db,'b'.repeat(64),'synthetic-request','x',crypto.randomUUID(),1001),false);
 assert.equal(await decision(db,{nonce:crypto.randomUUID()}),false);
 sql.exec('UPDATE yuexi_dispatch SET expires=1001');assert.equal(await decision(db),false);
 await assert.rejects(decision(db,{timestamp:900}),/unauthorized/);
});
test('real forwarding preserves signed envelope and reply, registration is opt-in',async()=>{
 const {db,sql}=await setup();
 const args={action:'chat',message:'虚构项目的代号是什么？',conversation_id:'memory_v2_synthetic_20261126',request_key:'forward-request'};
 let forwarded=0;
 const fetcher=async(url,options)=>{
  forwarded++;
  const b=JSON.parse(options.body);assert.equal(b.owner,owner);
  assert.equal(b.request.message,args.message);
  assert.equal(await verify(secret,'mio-yuexi-task-v1\n'+options.body,options.headers['x-mio-yuexi-signature']),true);
  const raw=JSON.stringify({state:'done',answer:'fictional-answer'});
  return new Response(raw,{headers:{'x-mio-yuexi-response':await sign(secret,'mio-yuexi-reply-v1\n'+options.headers['x-mio-yuexi-nonce']+'\n'+raw)}});
 };
 await callYuexi({db,owner,secret,tool:'yuexi_chat',args,fetcher,now:1001});
 assert.equal(sql.prepare('SELECT count(*) n FROM yuexi_dispatch').get().n,1);
 await callYuexi({db,owner,secret,tool:'yuexi_chat',args,fetcher,now:1001,freshAuthorization:true});
 assert.equal(sql.prepare('SELECT count(*) n FROM yuexi_dispatch').get().n,2);
 assert.equal(forwarded,2);
});

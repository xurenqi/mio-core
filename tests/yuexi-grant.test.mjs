import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {getYuexiGrant,setYuexiGrant,yuexiGrantActive,parseYuexiGrantForm,callYuexi,YUEXI_DURATIONS} from '../lib/yuexi-client.mjs';
function fixture(){
 const sql=new DatabaseSync(':memory:');
 sql.exec(readFileSync('drizzle/0006_yuexi_grants.sql','utf8'));
 sql.exec("INSERT INTO yuexi_grants VALUES ('legacy',2000)");
 sql.exec(readFileSync('drizzle/0007_yuexi_authorization.sql','utf8'));
 sql.exec(readFileSync('drizzle/0008_yuexi_dispatch.sql','utf8'));
 return {prepare(q){return {bind(...args){return {async run(){return sql.prepare(q).run(...args)},async first(){return sql.prepare(q).get(...args)}}}}}};
}
test('migration preserves legacy authorization, new defaults and expiry boundary',async()=>{
 const db=fixture();assert.equal(yuexiGrantActive(await getYuexiGrant(db,'legacy'),1999),true);
 assert.equal(yuexiGrantActive(await getYuexiGrant(db,'legacy'),2000),false);
 assert.deepEqual(await getYuexiGrant(db,'new'),{expires:0,limited:0,minutes:480,enabled:0,preference_limited:0});
 for(const minutes of YUEXI_DURATIONS){
  await setYuexiGrant(db,'owner',{action:'authorize',limited:true,minutes},1000);
  const row=await getYuexiGrant(db,'owner');
  assert.equal(yuexiGrantActive(row,1000),minutes!==0);
  assert.equal(yuexiGrantActive(row,1000+minutes*60),false);
 }
});
test('long-term, saved preferences, independent revocation, zero in both modes',async()=>{
 const db=fixture();
 await setYuexiGrant(db,'owner',{action:'authorize',limited:false,minutes:480},1000);
 assert.equal(yuexiGrantActive(await getYuexiGrant(db,'owner'),1e12),true);
 await setYuexiGrant(db,'owner',{action:'save',limited:true,minutes:60},1001);
 let row=await getYuexiGrant(db,'owner');assert.equal(row.preference_limited,1);assert.equal(row.minutes,60);
 assert.equal(yuexiGrantActive(row,1e12),true);
 await setYuexiGrant(db,'owner',{action:'revoke'},1002);
 row=await getYuexiGrant(db,'owner');assert.equal(row.minutes,60);assert.equal(row.preference_limited,1);
 assert.equal(yuexiGrantActive(row,1002),false);assert.equal(yuexiGrantActive(await getYuexiGrant(db,'legacy'),1002),true);
 for(const limited of [true,false]){
  await setYuexiGrant(db,'owner',{action:'authorize',limited,minutes:0},1003);
  assert.equal(yuexiGrantActive(await getYuexiGrant(db,'owner'),1003),false);
 }
});
test('strict forms and expired/revoked users never reach upstream',async()=>{
 assert.deepEqual(parseYuexiGrantForm('action=authorize&limited=on&minutes=480'),{action:'authorize',limited:true,minutes:480});
 assert.equal(parseYuexiGrantForm('action=authorize&minutes=480').limited,false);
 for(const s of ['action=authorize','action=authorize&minutes=-1','action=authorize&minutes=60&minutes=480','action=revoke&minutes=60','action=save&minutes=60&other=x'])assert.throws(()=>parseYuexiGrantForm(s));
 const db=fixture();let called=false;
 const result=await callYuexi({db,owner:'legacy',secret:'unused',tool:'yuexi_status',args:{request_key:'test-expired-001'},now:2000,fetcher:()=>{called=true;throw Error('unexpected')}});
 assert.equal(result.state,'authorization_required');assert.equal(called,false);
});

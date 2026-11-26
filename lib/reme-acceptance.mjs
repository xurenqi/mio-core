// Explicit synthetic-only lifecycle test; never grants more than its snapshot.
import {exact} from './control-protocol.mjs';
import {callRemeTask,invalidateReme} from './reme-task-client.mjs';
export async function testRemeAuthorization({db,owner,secret,args,enabled,fetcher=fetch,clock=()=>Date.now()/1000}){
 exact(args,['task_id','mode']);
 if(!enabled||!['revoke','expire'].includes(args.mode)||!/^[a-f0-9]{32}$/.test(args.task_id))throw Error('acceptance_disabled');
 const task=await db.prepare('SELECT scope FROM reme_tasks WHERE owner=? AND job_id=?').bind(owner,args.task_id).first();
 if(!task)throw Error('reme_not_found');
 const before=await db.prepare('SELECT * FROM yuexi_grants WHERE owner=?').bind(owner).first();
 if(!before||before.enabled!==1||(before.limited!==0&&before.expires<=clock()))throw Error('authorization_required');
 let restored=false,denied=false,changed=false;
 const expectedExpires=args.mode==='revoke'?0:Math.floor(clock())-1;
 const expectedLimited=args.mode==='revoke'?before.limited:1;
 const expectedEnabled=args.mode==='revoke'?0:before.enabled;
 try{
  // Same authoritative grant row and revocation hook as the authorization page.
  const update=await db.prepare('UPDATE yuexi_grants SET enabled=?,expires=?,limited=?,revision=revision+1 WHERE owner=? AND revision=? RETURNING revision')
   .bind(expectedEnabled,expectedExpires,expectedLimited,owner,before.revision).first();
  if(!update)throw Error('concurrent_grant_change');changed=true;
  await invalidateReme({db,owner,secret,fetcher,clock});
  const result=await callRemeTask({db,owner,secret,enabled:true,name:'yuexi_task_run',args:{task_id:args.task_id,request_key:'acceptance-denied-'+crypto.randomUUID()},fetcher,clock});
  denied=result.state==='authorization_required';
 }finally{
  if(changed){
   // Do not undo concurrent owner revoke/reauthorize OR a preference save.
   // Preserve the exact absolute expiry: this test never extends authorization.
   const row=await db.prepare(`UPDATE yuexi_grants SET enabled=?,expires=?,limited=?,minutes=?,preference_limited=?,revision=revision+1
    WHERE owner=? AND revision=? AND enabled=? AND expires=? AND limited=? AND minutes=? AND preference_limited=? RETURNING revision`)
    .bind(before.enabled,before.expires,before.limited,before.minutes,before.preference_limited,
     owner,before.revision+1,expectedEnabled,expectedExpires,expectedLimited,before.minutes,before.preference_limited).first();
   restored=Boolean(row);
   if(restored)await invalidateReme({db,owner,secret,fetcher,clock});
  }
 }
 return {state:denied&&restored?'done':'failed',authorization_denied:denied,original_grant_restored:restored,
  original_deadline_not_extended:true,mode:args.mode,task_id:args.task_id};
}

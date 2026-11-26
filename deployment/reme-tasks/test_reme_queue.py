import hashlib,hmac,json,os,subprocess,sys,tempfile,time,unittest,uuid
from pathlib import Path
import reme_runtime as rt
from reme_runtime import Tasks
from reme_gateway import verify
from reme_execution import execute,LIMIT
from reme_schema import SYSTEM,model_result
from queue_guard import Denied

OWNER='a'*64
VALUE='synthetic-protocol-value'


class Tests(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
  self.old=rt.ROOT;rt.ROOT=self.root;self.addCleanup(setattr,rt,'ROOT',self.old)
  self.path=self.root/'q.sqlite';self.q=Tasks(self.path);self.addCleanup(self.q.db.close)
  self.q.synchronize(OWNER,dict(epoch=1,active=True,expires=time.time()+5))
  self.job=self.q.submit(OWNER,'synthetic-request','查询虚构灯塔编号','read')
  self.q.save_data(self.job,dict(kind='model',messages=[dict(role='system',content=SYSTEM),dict(role='user',content='查询虚构灯塔编号')],seen=[],fetched={},calls=[]))

 def permit(self,**kw):
  p=dict(owner=OWNER,job=self.job,epoch=1,step=0,scope='read',expires=time.time()+4,nonce=uuid.uuid4().hex);p.update(kw);return p

 def begin(self):
  p=self.permit();return p,self.q.begin(OWNER,self.job,0,p)

 def test_signature_expiry_and_identity(self):
  e=dict(protocol='yuexi-reme-task-v1',phase='status',owner=OWNER,timestamp=int(time.time()),grant=dict(epoch=1,active=True,expires=int(time.time())+5),task_id=self.job)
  raw=json.dumps(e).encode();sig=hmac.new(VALUE.encode(),b'mio-yuexi-reme-status-v1\n'+raw,hashlib.sha256).hexdigest()
  self.assertEqual(verify(raw,sig,VALUE)['owner'],OWNER)
  with self.assertRaises(Denied):verify(raw,'0'*64,VALUE)
  with self.assertRaises(Denied):verify(raw,sig,VALUE,clock=lambda:time.time()+10)
  with self.assertRaises(Denied):verify(raw.replace(OWNER.encode(),('b'*64).encode()),sig,VALUE)

 def test_dedup_scope_and_other_owner(self):
  self.assertEqual(self.q.submit(OWNER,'synthetic-request','查询虚构灯塔编号','read'),self.job)
  with self.assertRaises(Denied):self.q.submit(OWNER,'synthetic-request','不同问题','read')
  with self.assertRaises(Denied):self.q.job('b'*64,self.job)
  with self.assertRaises(Denied):self.q.begin(OWNER,self.job,0,self.permit(scope='write'))
  fake=dict(message=dict(role='assistant',tool_calls=[dict(id='call1',function=dict(name='memory_update',arguments=json.dumps(dict(path='digest/lighthouse.md',content='bad',expected_revision='missing'))))]),finish_reason='tool_calls')
  with self.assertRaises(PermissionError):model_result(fake,self.q.data(self.job),'read')

 def test_revoke_while_model_inflight_discards_next_action(self):
  p,a=self.begin()
  def model(_):
   other=Tasks(self.path);other.synchronize(OWNER,dict(epoch=2,active=False,expires=0));other.db.close()
   return dict(message=dict(role='assistant',content='synthetic result'),finish_reason='stop')
  LIMIT.acquire();execute(OWNER,self.job,a,p,'test-core-value',path=self.path,model_caller=model)
  self.assertEqual(self.q.job(OWNER,self.job)['state'],'cancelled')
  self.assertNotIn('answer',self.q.data(self.job))

 def test_cancel_before_worker_start_does_not_call_model(self):
  p,a=self.begin();self.q.synchronize(OWNER,dict(epoch=2,active=False,expires=0));calls=[]
  LIMIT.acquire();execute(OWNER,self.job,a,p,'test-core-value',path=self.path,model_caller=lambda x:calls.append(x))
  self.assertEqual(calls,[])

 def test_model_response_persists_without_automatic_tool_execution(self):
  p,a=self.begin();calls=[]
  def model(_):
   calls.append('model');return dict(message=dict(role='assistant',content=None,tool_calls=[dict(id='call1',function=dict(name='search',arguments='{"query":"灯塔"}'))]),finish_reason='tool_calls')
  LIMIT.acquire();execute(OWNER,self.job,a,p,'test-core-value',path=self.path,model_caller=model)
  self.assertEqual(calls,['model']);self.assertEqual(self.q.job(OWNER,self.job)['state'],'queued')
  self.assertEqual(self.q.data(self.job)['kind'],'tool')
  with self.assertRaises(Denied):self.q.begin(OWNER,self.job,0,p)

 def test_real_process_crash_after_filesystem_effect_is_uncertain_no_replay(self):
  effect=self.root/'synthetic-effect'
  code="from reme_runtime import Tasks;import os,json;from pathlib import Path;q=Tasks(__import__('sys').argv[1]);p=json.loads(__import__('sys').argv[2]);a=q.begin(p['owner'],p['job'],0,p);q.commit(p['owner'],p['job'],a,p,lambda:(Path(__import__('sys').argv[3]).write_text('once'),os._exit(17)))"
  p=self.permit();r=subprocess.run([sys.executable,'-c',code,str(self.path),json.dumps(p),str(effect)],capture_output=True)
  self.assertEqual(r.returncode,17,r.stderr.decode());self.assertEqual(effect.read_text(),'once')
  self.assertEqual(self.q.recover(),1);self.assertEqual(self.q.job(OWNER,self.job)['state'],'uncertain')
  with self.assertRaises(Denied):self.q.begin(OWNER,self.job,0,p)
  self.assertEqual(effect.read_text(),'once')


if __name__=='__main__':unittest.main()

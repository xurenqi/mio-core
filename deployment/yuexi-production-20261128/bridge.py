"""Candidate adapter called ONLY by the existing trusted queue effect. No network or grants."""
import asyncio,concurrent.futures,json,os,subprocess,time
from pathlib import Path
class ResidentBridge:
 def __init__(self,root,session,loop,python,script_dir):self.root=root.resolve();self.session=session;self.loop=loop;self.python=python;self.dir=script_dir;self.calls=0;self.poisoned=False
 async def _search(self,query):
  res=await self.session.call_tool('search',{'query':query,'limit':3});return {'isError':res.isError,'answer':' '.join(x.text for x in res.content if x.type=='text')}
 def __call__(self,root,pending,expires):
  if root.resolve()!=self.root or self.poisoned:raise PermissionError('resident owner unavailable')
  remaining=expires-time.time()
  if not 0<remaining<=5:raise TimeoutError('expired permit')
  self.calls+=1
  if pending['name']=='search':
   future=asyncio.run_coroutine_threadsafe(self._search(pending['args']['query']),self.loop)
   try:out=future.result(timeout=remaining)
   except BaseException:self.poisoned=True;future.cancel();raise
  else:
   scope='read' if pending['name'] in ('memory_fetch','memory_history') else 'write';env={'PATH':'/usr/bin:/bin','HOME':str(root),'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','REME_TASK_SCOPE':scope,'REME_PERMIT_UNTIL':str(expires)}
   p=subprocess.run([self.python,str(self.dir/'guard_client.py')],input=json.dumps({'name':pending['name'],'args':pending['args']},ensure_ascii=False),text=True,capture_output=True,cwd=root,env=env,timeout=remaining,check=True);out=json.loads(p.stdout)
  if time.time()>=expires:self.poisoned=True;raise TimeoutError('expired result')
  if len(out['answer'].encode())>6000:raise ValueError('result budget')
  return out

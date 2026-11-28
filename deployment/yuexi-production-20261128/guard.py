import hashlib,json,os,re,tempfile,uuid
from pathlib import Path
from reme.components import R
from reme.steps.base_step import BaseStep
MAX=65536
MISSING='missing'
def digest(b): return hashlib.sha256(b).hexdigest()
def atomic(p,b):
 permit_check()
 p.parent.mkdir(parents=True,exist_ok=True)
 fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.guard-')
 try:
  with os.fdopen(fd,'wb') as f: f.write(b); f.flush(); os.fsync(f.fileno())
  permit_check(); os.replace(tmp,p)
  fd=os.open(p.parent,os.O_RDONLY)
  try: os.fsync(fd)
  finally: os.close(fd)
 finally:
  if os.path.exists(tmp): os.unlink(tmp)
def checked(root,raw):
 if not isinstance(raw,str) or not re.fullmatch(r'digest/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.md',raw): raise ValueError('invalid memory path')
 p=root/raw
 for q in [p,*p.parents]:
  if q==root: break
  if q.is_symlink(): raise ValueError('symlink denied')
 if not p.resolve().is_relative_to(root): raise ValueError('outside workspace')
 if p.exists() and not p.is_file(): raise ValueError('not a file')
 return p
def current(p):
 if not p.exists(): return None,MISSING
 if p.stat().st_size>MAX: raise ValueError('document too large')
 b=p.read_bytes(); b.decode('utf-8'); return b,digest(b)
@R.register('guard_pilot_step')
class GuardStep(BaseStep):
 async def execute(self):
  c=self.context; root=self.workspace_path.resolve(); raw=c.get('path'); op=self.kwargs['operation']
  try:
   p=checked(root,raw); old,rev=current(p); hist=root.parent/'private-history'/digest(raw.encode()); answer={'path':raw,'revision':rev}
   def snapshot():
    permit_check()
    if old is None:return None
    key=uuid.uuid4().hex; data={'path':raw,'version':key,'sha256':rev,'content':old.decode('utf-8')}; atomic(hist/(key+'.json'),json.dumps(data,ensure_ascii=False).encode()); return key
   if op=='fetch':
    if old is None: raise ValueError('missing document')
    answer['content']=old.decode()
   elif op=='history':
    answer['versions']=[{k:v for k,v in json.loads(f.read_text()).items() if k!='content'} for f in sorted(hist.glob('*.json'))]
   else:
    if c.get('expected_revision')!=rev: raise ValueError('revision conflict; fetch again')
    if op=='create':
     if old is not None: raise ValueError('already exists')
     new=c.get('content').encode()
    elif op=='update':
     if old is None: raise ValueError('missing document')
     new=c.get('content').encode()
    elif op=='trash':
     if old is None: raise ValueError('missing document')
     new=None
    elif op=='restore':
     key=c.get('version');
     if not isinstance(key,str) or not re.fullmatch(r'[0-9a-f]{32}',key): raise ValueError('invalid version')
     data=json.loads((hist/(key+'.json')).read_text()); new=data['content'].encode();
     if data['path']!=raw or digest(new)!=data['sha256']: raise ValueError('invalid snapshot')
    else: raise ValueError('unknown operation')
    if new is not None and len(new)>MAX: raise ValueError('document too large')
    answer['previous_version']=snapshot()
    if new is None: permit_check(); p.unlink()
    else: atomic(p,new)
    answer['revision']=MISSING if new is None else digest(new)
   c.response.success=True; c.response.answer=json.dumps(answer,ensure_ascii=False)
  except (ValueError,OSError,TypeError,AttributeError,KeyError) as e:
   c.response.success=False; c.response.answer='Error: '+str(e)
  return c.response


def permit_check():
 import time
 raw=os.environ.get("REME_PERMIT_UNTIL")
 if os.environ.get("REME_TASK_SCOPE")!="write" or not raw or time.time()>=float(raw): raise ValueError("execution permit expired or read-only")

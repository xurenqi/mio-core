"""Pin the isolated adapter, retain raw history, and add one signed context stage."""
from pathlib import Path
import ast,copy,hashlib,json,os,pwd,shutil,sqlite3,subprocess
APP=Path('/opt/mio-yuexi/reme');STAGE=Path('/home/ubuntu/yuexi-context-deploy-20261126')
BACK=Path('/opt/mio-yuexi/context-backup-20261126');STATE=Path('/var/lib/mio-yuexi-reme')
AGENT=Path('/opt/mio-yuexi/agent.py');CORE=Path('/home/ubuntu/.local/share/yuexi-core-settings/server.py')
FILES=['context_adapter.py','context_store.py','context_model.py','context_runtime.py','summary_core.py','chat_adapter.py','core_instructions.txt','identity.txt']
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def service(action,units):subprocess.run(['systemctl',action,*units],check=True)
assert os.geteuid()==0 and not BACK.exists()
assert sha(Path('/home/ubuntu/yuexi-context-reuse.ol0QJ8/context_adapter.py'))=='4a6f5076641f2ad8d0a41ec5b0e4e7935653e5b76fca07c86ef4f7a7c8039eda'
assert sha(STAGE/'context_adapter.py')=='4a6f5076641f2ad8d0a41ec5b0e4e7935653e5b76fca07c86ef4f7a7c8039eda'
assert sha(APP/'reme_execution.py')=='5e1cbe1efff4a3055b05cfc4c8e2f7c18f58dc43aba8682e3a276eec9ebc288f'
assert sha(APP/'chat_adapter.py')=='3c601336a09ea3b5a6c9835d1110699ef4dc1f9f4bb9a7b60d0c4773a4e02893'
assert sha(CORE)=='3fbf049e9f739b124e238f460aaecc5c0a3757ac3eb554190ea1b953f90bc562'
for n in FILES:
 if n.endswith('.py'):compile((STAGE/n).read_bytes(),n,'exec')
BACK.mkdir(mode=0o700)
names=['reme_gateway.py','reme_execution.py','reme_schema.py','chat_adapter.py']
for n in names:shutil.copy2(APP/n,BACK/n)
shutil.copy2(AGENT,BACK/'agent.py');shutil.copy2(CORE,BACK/'core.py')
u=pwd.getpwnam('ubuntu');cache=STATE/'tokenizer-cache';cache.mkdir(mode=0o700,exist_ok=True);os.chown(cache,u.pw_uid,u.pw_gid)
cache_key=hashlib.sha1(b'https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken').hexdigest()
cached=Path('/tmp/data-gym-cache')/cache_key
assert cached.is_file(),'public tokenizer cache missing; do not download in request path'
shutil.copyfile(cached,cache/cache_key);os.chown(cache/cache_key,u.pw_uid,u.pw_gid)
service('stop',['mio-yuexi.socket','mio-yuexi.service'])
try:
 for path in [Path('/var/lib/mio-yuexi/tasks.db'),STATE/'tasks.sqlite']:
  a=sqlite3.connect(path);b=sqlite3.connect(BACK/path.name);a.backup(b);b.close();a.close()
 for n in FILES:shutil.copyfile(STAGE/n,APP/n);(APP/n).chmod(0o644)
 agent=AGENT.read_text()
 for line in ["    db.execute(\"DELETE FROM tasks WHERE created < ?\", (now - 86400,))\n",'    db.execute("UPDATE tasks SET message=NULL,answer=NULL WHERE created < ? AND answer IS NOT NULL", (now-3600,))\n']:
  assert agent.count(line)==1;agent=agent.replace(line,'')
 agent=agent.replace("UPDATE tasks SET state='uncertain',message=NULL WHERE state='running'","UPDATE tasks SET state='uncertain' WHERE state='running'")
 needle='    if operation == "clear":\n';assert agent.count(needle)==1
 agent=agent.replace(needle,needle+'        from context_store import clear as clear_context\n        clear_context(owner,conversation,request_key)\n')
 gateway=(APP/'reme_gateway.py').read_text();needle="'cancel':{'task_id','request_key'},'invalidate':set()";assert gateway.count(needle)==1
 gateway=gateway.replace(needle,needle+",'context_settings':{'settings'}")
 needle="  q.auth(owner,'read')\n";assert gateway.count(needle)==1
 gateway=gateway.replace(needle,needle+"  if phase=='context_settings':\n   from context_model import public_settings,save_settings\n   return dict(state='done',settings=public_settings() if e['settings'] is None else save_settings(e['settings']))\n")
 execution=(APP/'reme_execution.py').read_text()
 needle="  if state['kind']=='model':\n";assert execution.count(needle)==1
 execution=execution.replace(needle,"  if state['kind']=='context':\n   from context_runtime import compress_action\n   compress_action(q,owner,jid,attempt,permit,core_token);return\n"+needle)
 execution=execution.replace("if q.data(e['task_id'])['kind']=='model':","if q.data(e['task_id'])['kind'] in ('model','context'):")
 schema=(APP/'reme_schema.py').read_text();needle="    if len(raw.encode())>18000 or len(raw)>5600:";assert schema.count(needle)==1
 schema=schema.replace(needle,"    chat=state.get('chat') or bool(state.get('messages') and state['messages'][0].get('content','').startswith('[CHAT_READONLY_V1]'))\n    if len(raw.encode())>(60000 if chat else 18000) or len(raw)>(24000 if chat else 5600):")
 core=CORE.read_text();tree=ast.parse(core)
 core=core.replace('    fields = TOOLS[name][1]\n',"    fields = TOOLS[name][1]\n    if name=='yuexi_analyze' and isinstance(args,dict) and isinstance(args.get('prompt'),str) and args['prompt'].startswith(('[REME_TASK_PLAN_V1]\\n','[YUEXI_CONTEXT_SUMMARY_V1]\\n')):fields={'prompt':48000}\n",1)
 task_call=next(n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='_task_plan')
 call=copy.deepcopy(task_call);call.func=ast.Name(id='_context_summary',ctx=ast.Load());call.args[2]=ast.parse("args['prompt'][len('[YUEXI_CONTEXT_SUMMARY_V1]\\n'):]",mode='eval').body
 hook="        if args['prompt'].startswith('[YUEXI_CONTEXT_SUMMARY_V1]\\n'):\n            from pathlib import Path as _ContextPath\n            if _ContextPath('/opt/mio-yuexi/reme/enabled').read_text().strip()!='formal-readonly':raise ValueError('context disabled')\n            from summary_core import core_summary as _context_summary\n            return "+ast.unparse(call)+'\n'
 needle="        if args['prompt'].startswith('[REME_TASK_PLAN_V1]\\n'):\n";assert core.count(needle)==1
 core=core.replace(needle,hook+needle)
 main=next(n for n in ast.parse(core).body if isinstance(n,ast.If) and '__name__' in ast.unparse(n.test))
 lines=core.splitlines(keepends=True);lines[main.lineno-1:main.lineno-1]=["import sys as _context_sys\nif '/opt/mio-yuexi/reme' not in _context_sys.path:_context_sys.path.insert(0,'/opt/mio-yuexi/reme')\nimport summary_core as _context_warmup\n"]
 core=''.join(lines)
 def defs(s):return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(s).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
 old,new=defs(CORE.read_text()),defs(core);assert old.keys()==new.keys() and all(old[n]==new[n] for n in old if n!='invoke')
 for p,s in [(AGENT,agent),(APP/'reme_gateway.py',gateway),(APP/'reme_execution.py',execution),(APP/'reme_schema.py',schema),(CORE,core)]:
  compile(s,str(p),'exec');p.write_text(s)
 cfg=STATE/'summary-config.json'
 if not cfg.exists():cfg.write_text(json.dumps({'glm_enabled':False,'model':'','api_key':'','budget':2048,'reserve':512}));cfg.chmod(0o600);os.chown(cfg,u.pw_uid,u.pw_gid)
 # Preserve all remaining decoded legacy records before any request can clean them.
 code="import sys;sys.path[:0]=['/opt/mio-yuexi/reme','/opt/mio-yuexi'];import sqlite3,chat_adapter as c,context_store as s;d=sqlite3.connect('/var/lib/mio-yuexi/tasks.db');rows=d.execute(\"SELECT owner,conversation,request_key,message,answer,created FROM tasks WHERE operation='chat' AND state='done' AND message IS NOT NULL AND answer IS NOT NULL\").fetchall();[s.append(o,v,k,m,str(c.analysis(a)),t) for o,v,k,m,a,t in rows];print('preserved legacy turns',len(rows))"
 subprocess.run(['runuser','-u','ubuntu','--','/home/ubuntu/reme-pilot.UMyR14/venv/bin/python','-c',code],check=True)
 service('restart',['yuexi-core.service']);service('start',['mio-yuexi.socket','mio-yuexi.service'])
 for unit in ['yuexi-core.service','mio-yuexi.service']:service('is-active',['--quiet',unit])
except BaseException:
 for n in names:shutil.copy2(BACK/n,APP/n)
 shutil.copy2(BACK/'agent.py',AGENT);shutil.copy2(BACK/'core.py',CORE)
 service('restart',['yuexi-core.service']);service('start',['mio-yuexi.socket','mio-yuexi.service']);raise
print(json.dumps({'context_installed':True,'adapter_sha256':sha(APP/'context_adapter.py'),'glm_enabled':False,'backup':str(BACK),'files':{n:sha(APP/n) for n in names}}))

"""v39 delta: open existing guarded formal tools only, with current-message intent."""
from pathlib import Path
import ast,hashlib,json,os,pwd,shutil,sqlite3,subprocess
APP=Path('/opt/mio-yuexi/reme');STAGE=Path('/home/ubuntu/yuexi-memory-write-20261127')
BACK=Path('/opt/mio-yuexi/memory-write-backup-20261127')
CORE=Path('/home/ubuntu/.local/share/yuexi-core-settings/server.py');AGENT=Path('/opt/mio-yuexi/agent.py')
PIN={'guard.py':'fa53aede36315d91f47acfbe1a777a428d93115175f75017c1b41a89672227f7','reme_execution.py':'a8de1c4e2946b5ab3308cb516666acd2f2111ccccca245a0d0fb84f2d703715d','reme_schema.py':'8fb4a2e4b0eeb2b291549865f1b5ed24fb2c0eb15823ef65f93370f78ba75f1e','reme_gateway.py':'e095da388324a6f9425f64e64c3dd2a6e7ac412998ac9a4d26551bd597332671','reme_runtime.py':'5636c2678e3b92486d4289cfa8660bcee16cd10878b9b98bdf55f8a80cc764f4','reme_planner.py':'dfecc3b38f15babc7ebd6567ae72196e18d2d471caed923cfcc4c185764f1830'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def service(action,units):subprocess.run(['systemctl',action,*units],check=True)
def once(s,a,b):
 assert s.count(a)==1,(a,s.count(a))
 return s.replace(a,b,1)
assert os.geteuid()==0 and not BACK.exists()
for n,h in PIN.items():assert sha(APP/n)==h,n
assert sha(CORE)=='792c97ce3ac1bbfd1285cbd38483908a9bad3fcf8beb6ee6339c8c376442f4a0'
assert sha(AGENT)=='f0590840b7cb4f5e45ae02f84357de5022b1ca170076850bb8a9fb3810239360'
assert (APP/'enabled').read_text().strip()=='formal-readonly'
c=json.loads((APP/'resident-owner.json').read_text());root=Path(c['root']);digest=root/'workspace/digest'
assert c['mode']=='formal-readonly' and root.is_relative_to('/var/lib/mio-yuexi-reme/formal') and not root.is_symlink()
original={str(f.relative_to(root)):sha(f) for f in digest.rglob('*.md')};assert original
BACK.mkdir(mode=0o700)
names=['reme_execution.py','reme_schema.py','reme_gateway.py','reme_runtime.py','reme_planner.py','chat_adapter.py','context_runtime.py','core_instructions.txt','enabled','resident-owner.json']
for n in names:shutil.copy2(APP/n,BACK/n)
shutil.copy2(CORE,BACK/'core.py');shutil.copy2(AGENT,BACK/'agent.py')
service('stop',['mio-yuexi.socket','mio-yuexi.service'])
try:
 shutil.copytree(root,BACK/'formal-data')
 for p in [Path('/var/lib/mio-yuexi/tasks.db'),Path('/var/lib/mio-yuexi-reme/tasks.sqlite'),Path('/var/lib/mio-yuexi-reme/context.sqlite')]:
  a=sqlite3.connect(p);b=sqlite3.connect(BACK/p.name);a.backup(b);b.close();a.close()
 gateway=(APP/'reme_gateway.py').read_text()
 gateway=once(gateway," if FLAG.read_text().strip()=='formal-readonly':"," if FLAG.read_text().strip() in ('formal-readonly','formal-write'):")
 gateway=once(gateway,"  if phase=='submit' and e['scope']!='read':","  if FLAG.read_text().strip()=='formal-readonly' and phase=='submit' and e['scope']!='read':")
 gateway=gateway.replace("('synthetic','formal-readonly')","('synthetic','formal-readonly','formal-write')").replace('("synthetic","formal-readonly")','("synthetic","formal-readonly","formal-write")')
 runtime=(APP/'reme_runtime.py').read_text();runtime=once(runtime,"  if c.get('mode')=='formal-readonly':","  if c.get('mode') in ('formal-readonly','formal-write'):")
 chat=(APP/'chat_adapter.py').read_text();chat=once(chat,'import context_runtime as context','import context_runtime as context\nfrom write_intent import explicit_memory_write')
 needle=" if args['operation']!='chat':raise ValueError('chat only')"
 chat=once(chat,needle,needle+"\n write_allowed=q.job(owner,jid)['scope']=='write'\n if write_allowed and not explicit_memory_write(args['message']):raise PermissionError('explicit memory request required')")
 chat=once(chat,"state.update(chat={'request_key':args['request_key'],'conversation':args['conversation_id']},chat_deadline=time.time()+25)","state.update(chat={'request_key':args['request_key'],'conversation':args['conversation_id'],'write_allowed':write_allowed},chat_deadline=time.time()+(55 if write_allowed else 25))")
 ctx=(APP/'context_runtime.py').read_text();ctx=once(ctx,'def build(rows,summary,current):','def build(rows,summary,current,write_allowed=False):')
 ctx=once(ctx," out=[{'role':'system','content':instructions()}]"," policy='Current scope: explicit memory write requested; guarded create/update/trash/restore/history are available.' if write_allowed else 'Current scope: READ ONLY. Do not call mutation tools or claim to have saved anything; request a clear memory instruction if needed.'\n out=[{'role':'system','content':instructions()+'\\n'+policy}]")
 ctx=ctx.replace('build([],summary,current)','build([],summary,current,state[\'chat\'].get(\'write_allowed\',False))').replace('build(rows,summary,current)','build(rows,summary,current,state[\'chat\'].get(\'write_allowed\',False))').replace("build(result.history,result.summary,chat['message'])","build(result.history,result.summary,chat['message'],chat.get('write_allowed',False))")
 execution=(APP/'reme_execution.py').read_text();execution=once(execution,"state.get('model_attempts',0)>=3 and state['kind']=='model'","state.get('model_attempts',0)>=(5 if r['scope']=='write' else 3) and state['kind']=='model'")
 planner=(APP/'reme_planner.py').read_text();planner=once(planner,"request['tools']=[t for t in request['tools'] if t['function']['name'] in ('search','memory_fetch')]","request['tools']=[t for t in request['tools'] if data['scope']=='write' or t['function']['name'] in ('search','memory_fetch')]")
 planner=once(planner,"if sum(m.get('role')=='tool' for m in data['messages'])>=2:","if sum(m.get('role')=='tool' for m in data['messages'])>=(4 if data['scope']=='write' else 2):")
 planner=once(planner,"request['max_tokens']=512","request['max_tokens']=1024 if data['scope']=='write' else 512")
 schema=(APP/'reme_schema.py').read_text();schema=once(schema,"    if state.get('chat') and (name not in ('search','memory_fetch') or len(state['calls'])>=2):raise PermissionError('chat read budget')","    if state.get('chat') and (name not in (tuple(FIELDS) if scope=='write' else ('search','memory_fetch')) or len(state['calls'])>=(4 if scope=='write' else 2)):raise PermissionError('chat operation budget')\n    if state.get('chat') and name not in READ and not state['chat'].get('write_allowed'):raise PermissionError('explicit memory request required')")
 for name,s in [('reme_planner.py',planner),('reme_schema.py',schema)]:
  s=s.replace(".startswith('[CHAT_READONLY_V1]')",".startswith(('[CHAT_READONLY_V1]','[CHAT_MEMORY_V1]'))")
  if name=='reme_planner.py':planner=s
  else:schema=s
 core=CORE.read_text().replace("('synthetic','formal-readonly')","('synthetic','formal-readonly','formal-write')")
 core=once(core,".read_text().strip()!='formal-readonly':raise ValueError('context disabled')",".read_text().strip() not in ('formal-readonly','formal-write'):raise ValueError('context disabled')")
 def defs(s):return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(s).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
 before,after=defs(CORE.read_text()),defs(core);assert before.keys()==after.keys() and all(before[n]==after[n] for n in before if n!='invoke')
 agent=AGENT.read_text();agent=once(agent,'(now-30,))','(now-90,))')
 for p,s in [(APP/'reme_gateway.py',gateway),(APP/'reme_runtime.py',runtime),(APP/'chat_adapter.py',chat),(APP/'context_runtime.py',ctx),(APP/'reme_execution.py',execution),(APP/'reme_planner.py',planner),(APP/'reme_schema.py',schema),(CORE,core),(AGENT,agent)]:compile(s,str(p),'exec');p.write_text(s)
 for n in ['write_intent.py','write_intent_rules.json','core_instructions.txt']:shutil.copyfile(STAGE/n,APP/n);(APP/n).chmod(0o644)
 u=pwd.getpwnam('ubuntu');os.chown(digest,u.pw_uid,u.pw_gid);digest.chmod(0o700)
 assert original=={str(f.relative_to(root)):sha(f) for f in digest.rglob('*.md')},'existing memory changed during installation'
 c['mode']='formal-write';(APP/'resident-owner.json').write_text(json.dumps(c));(APP/'enabled').write_text('formal-write')
 (BACK/'manifest.json').write_text(json.dumps({'original_memories':original,'root':str(root),'intent_policy':'current explicit request only','no_synthetic_import':True},ensure_ascii=False))
 service('restart',['yuexi-core.service']);service('start',['mio-yuexi.socket','mio-yuexi.service'])
 for unit in ['yuexi-core.service','mio-yuexi.service']:service('is-active',['--quiet',unit])
except BaseException:
 for n in names:shutil.copy2(BACK/n,APP/n)
 shutil.copy2(BACK/'core.py',CORE);shutil.copy2(BACK/'agent.py',AGENT);digest.chmod(0o555);os.chown(digest,0,0)
 service('restart',['yuexi-core.service']);service('start',['mio-yuexi.socket','mio-yuexi.service']);raise
print(json.dumps({'mode':'formal-write','existing_memories_unchanged':True,'original':original,'backup':str(BACK),'memory_engine_sha256':sha(APP/'guard.py'),'files':{n:sha(APP/n) for n in names}}))

"""Hash-pinned delta deployment on v35; no memory writes or new auth source."""
from pathlib import Path
import os,json,ast,hashlib,shutil,subprocess
APP=Path('/opt/mio-yuexi/reme');BACK=Path('/opt/mio-yuexi/chat-backup-20261126')
STAGE=Path('/home/ubuntu/reme-chat-deploy-20261126')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert os.geteuid()==0 and not BACK.exists()
assert (APP/'enabled').read_text().strip()=='formal-readonly'
assert sha(APP/'reme_execution.py')=='24b99a52e9587bf9d3529b797a588d69eb765e9d1a34997e61077ee652a1c7ca'
BACK.mkdir(mode=0o700)
names=['reme_gateway.py','reme_execution.py','reme_planner.py','reme_schema.py']
for n in names:shutil.copy2(APP/n,BACK/n)
gateway=(APP/'reme_gateway.py').read_text()
gateway+='\nfrom chat_adapter import initialize as initialize_chat, sync as chat_report\n'
gateway=gateway.replace("if q.one('SELECT count(*) n FROM jobs')['n']>=512", "if not e['question'].startswith('[REME_CHAT_V1]\\n') and q.one('SELECT count(*) n FROM jobs')['n']>=512")
needle='   return q.report(owner,jid)';assert gateway.count(needle)==1
gateway=gateway.replace(needle,"   with q.tx():initialize_chat(q,owner,jid,e['question'])\n   return chat_report(q,owner,jid)")
gateway=gateway.replace("if phase=='status':return q.report(owner,r['id'])","if phase=='status':return chat_report(q,owner,r['id'])")
gateway=gateway.replace("   return q.report(owner,r['id'])","   return chat_report(q,owner,r['id'])")
execution=(APP/'reme_execution.py').read_text()
needle="  if time.time()>=permit['expires']:raise Denied('lease expired before action')";assert execution.count(needle)==1
execution=execution.replace(needle,needle+"\n  if state.get('chat') and (time.time()>=state['chat_deadline'] or state.get('model_attempts',0)>=3 and state['kind']=='model'):raise Denied('chat budget exhausted')")
planner=(APP/'reme_planner.py').read_text()
needle="    result=send(request);choice=result['choices'][0]";assert planner.count(needle)==1
planner=planner.replace(needle,"    chat=bool(data['messages'] and data['messages'][0].get('content','').startswith('[CHAT_READONLY_V1]'))\n    if chat:\n        request['tools']=[t for t in request['tools'] if t['function']['name'] in ('search','memory_fetch')]\n        if sum(m.get('role')=='tool' for m in data['messages'])>=2:request['tool_choice']='none'\n        request['max_tokens']=512\n"+needle)
schema=(APP/'reme_schema.py').read_text();needle="    if name not in FIELDS or scope=='read' and name not in READ:";assert schema.count(needle)==1
schema=schema.replace(needle,"    if state.get('chat') and (name not in ('search','memory_fetch') or len(state['calls'])>=2):raise PermissionError('chat read budget')\n"+needle)
try:
 for n,s in [('reme_gateway.py',gateway),('reme_execution.py',execution),('reme_planner.py',planner),('reme_schema.py',schema)]:
  compile(s,n,'exec');(APP/n).write_text(s);(APP/n).chmod(0o644)
 shutil.copyfile(STAGE/'chat_adapter.py',APP/'chat_adapter.py');(APP/'chat_adapter.py').chmod(0o644)
 subprocess.run(['systemctl','restart','yuexi-core.service','mio-yuexi.service'],check=True)
 for unit in ['yuexi-core.service','mio-yuexi.service']:subprocess.run(['systemctl','is-active','--quiet',unit],check=True)
except BaseException:
 for n in names:shutil.copy2(BACK/n,APP/n)
 subprocess.run(['systemctl','restart','yuexi-core.service','mio-yuexi.service'],check=True);raise
print(json.dumps({'chat_adapter_installed':True,'backup':str(BACK),'files':{n:sha(APP/n) for n in names+['chat_adapter.py']}}))

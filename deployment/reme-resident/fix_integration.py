"""Fix only live integration failures discovered by model end-to-end acceptance."""
from pathlib import Path
import hashlib,json,os,subprocess,shutil
APP=Path('/opt/mio-yuexi/reme');BACK=Path('/opt/mio-yuexi/resident-backup-20261126')
assert os.geteuid()==0
names=['reme_execution.py','reme_schema.py','reme_planner.py']
for n in names:
 p=BACK/('pre-integration-fix-'+n)
 assert not p.exists()
 shutil.copy2(APP/n,p)
execution=(APP/'reme_execution.py').read_text()
needle="    if name=='memory_fetch' and not out['isError']:"
assert execution.count(needle)==1
execution=execution.replace(needle,"    if name=='memory_history' and not out['isError']:\n     record=json.loads(out['answer'])\n     if record.get('revision')=='missing':state['fetched'][record['path']]='missing'\n"+needle)
execution=execution.replace('   complete_model(q,owner,jid,attempt,result)',"   with q.tx():\n    d=q.data(jid);m=result.get('message',{});d['model_diagnostic']={'finish_reason':result.get('finish_reason'),'tool_count':len(m.get('tool_calls') or []),'content_bytes':len((m.get('content') or '').encode())};q.save_data(jid,d)\n   complete_model(q,owner,jid,attempt,result)")
schema=(APP/'reme_schema.py').read_text()+"\nSYSTEM += ' For a deleted file, memory_history revision=missing is authoritative: restore the chosen version using expected_revision=missing; do not fetch a nonexistent document. Final answer at most 100 Chinese characters.'\n"
planner=(APP/'reme_planner.py').read_text().replace("'max_tokens':384","'max_tokens':768")
for n,s in [('reme_execution.py',execution),('reme_schema.py',schema),('reme_planner.py',planner)]:
 compile(s,n,'exec');p=APP/n;p.write_text(s);p.chmod(0o644)
subprocess.run(['systemctl','restart','mio-yuexi.service'],check=True)
print(json.dumps({'integration_fix':True,'files':{n:hashlib.sha256((APP/n).read_bytes()).hexdigest() for n in names}}))

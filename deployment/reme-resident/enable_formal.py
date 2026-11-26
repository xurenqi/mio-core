"""Post-acceptance read-only launch; never import the synthetic fixture directory."""
from pathlib import Path
import json,os,pwd,sqlite3,subprocess,shutil,hashlib
APP=Path('/opt/mio-yuexi/reme');STATE=Path('/var/lib/mio-yuexi-reme')
BACK=Path('/opt/mio-yuexi/formal-launch-backup-20261126')
OWNER='c4b5649eece6ef7b5bee2623ac3c3e83610be0274a44847ab6a20ac1038da9a2'
ROOT=STATE/'formal'/OWNER
TEXT='''# 月汐项目身份与授权

月汐 Yuexi 是用户部署的独立 AI 助手，以 DeepSeek API 为推理核心。星澪 Mio 与月汐 Yuexi 是两个不同的助手身份。
月汐记忆使用 ReMe；记忆任务须有有效的月汐独立授权，并逐阶段获取短时执行许可。腾讯云管理授权不能代替月汐对话或记忆授权。

来源：Notion《星澪规则｜身份、审美与做事方式（第1–5节）》及《月汐专用对话工具不可用或超时》；2026-11-26 本次正式接入。仅导入本项目所需的非敏感事实，不含私人聊天、凭据或虚构验收数据。
'''
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert os.geteuid()==0 and not BACK.exists() and not ROOT.exists()
assert sha(APP/'reme_execution.py')=='24b99a52e9587bf9d3529b797a588d69eb765e9d1a34997e61077ee652a1c7ca'
assert (APP/'enabled').read_text().strip()=='synthetic'
BACK.mkdir(mode=0o700)
names=['reme_runtime.py','reme_gateway.py','reme_schema.py','resident-owner.json','enabled']
for n in names:shutil.copy2(APP/n,BACK/n)
subprocess.run(['systemctl','stop','mio-yuexi.service'],check=True)
try:
 src=sqlite3.connect(STATE/'tasks.sqlite');dst=sqlite3.connect(BACK/'tasks.sqlite');src.backup(dst);dst.close();src.close()
 shutil.copytree(STATE/'owners'/OWNER,BACK/'synthetic-owner',symlinks=True)
 (STATE/'formal').mkdir(mode=0o711,exist_ok=True);(STATE/'formal').chmod(0o711)
 for p in [ROOT,ROOT/'workspace']:
  p.mkdir(mode=0o700,parents=True,exist_ok=True);u=pwd.getpwnam('ubuntu');os.chown(p,u.pw_uid,u.pw_gid)
 (ROOT/'workspace/digest').mkdir(mode=0o755)
 record=ROOT/'workspace/digest/yuexi_project.md';record.write_text(TEXT);record.chmod(0o444)
 (ROOT/'workspace/digest').chmod(0o555)
 runtime=(APP/'reme_runtime.py').read_text();needle='def owner_root(owner):\n'
 assert runtime.count(needle)==1
 runtime=runtime.replace(needle,needle+" config=Path('/opt/mio-yuexi/reme/resident-owner.json')\n if config.exists():\n  c=json.loads(config.read_text())\n  if c.get('mode')=='formal-readonly':\n   if owner!=c['owner']:raise Denied('owner unavailable')\n   return Path(c['root'])\n")
 gateway=(APP/'reme_gateway.py').read_text()
 gateway=gateway.replace("FLAG.read_text().strip()!='synthetic'","FLAG.read_text().strip() not in ('synthetic','formal-readonly')")
 gateway=gateway.replace('FLAG.read_text().strip()=="synthetic"','FLAG.read_text().strip() in ("synthetic","formal-readonly")')
 needle=" q=Tasks(path);owner=e['owner'];phase=e['phase']\n"
 assert gateway.count(needle)==1
 gateway=gateway.replace(needle,needle+" if FLAG.read_text().strip()=='formal-readonly':\n  c=json.loads((FLAG.parent/'resident-owner.json').read_text())\n  if owner!=c['owner']:q.db.close();raise Denied('owner unavailable')\n  if phase=='submit' and e['scope']!='read':q.db.close();raise Denied('read only')\n")
 needle="  if r['epoch']!=e['grant']['epoch']:raise Denied('task grant changed')"
 gateway=gateway.replace(needle,"  if FLAG.read_text().strip()=='formal-readonly' and phase in ('prepare','commit') and r['scope']!='read':raise Denied('read only')\n"+needle)
 schema=(APP/'reme_schema.py').read_text()+"\nSYSTEM=SYSTEM.replace('synthetic memory','private persistent memory')\nfor t in TOOLS:t['function']['description']=t['function']['description'].replace('synthetic','private persistent')\n"
 for n,s in [('reme_runtime.py',runtime),('reme_gateway.py',gateway),('reme_schema.py',schema)]:compile(s,n,'exec');(APP/n).write_text(s)
 (APP/'resident-owner.json').write_text(json.dumps({'owner':OWNER,'root':str(ROOT),'mode':'formal-readonly'}))
 q=sqlite3.connect(STATE/'tasks.sqlite');q.execute("UPDATE jobs SET state='cancelled',attempt=NULL WHERE owner=? AND state IN ('queued','running')",(OWNER,));q.commit();q.close()
 (APP/'enabled').write_text('formal-readonly')
 (BACK/'manifest.json').write_text(json.dumps({'source':'Notion project facts only','formal_files':{str(record):sha(record)},'synthetic_imported':False,'read_only':True},ensure_ascii=False))
 subprocess.run(['systemctl','start','mio-yuexi.service'],check=True)
 subprocess.run(['systemctl','is-active','--quiet','mio-yuexi.service'],check=True)
except BaseException:
 for n in names:shutil.copy2(BACK/n,APP/n)
 subprocess.run(['systemctl','start','mio-yuexi.service'],check=True);raise
print(json.dumps({'mode':'formal-readonly','backup':str(BACK),'root':str(ROOT),'records':1,'synthetic_imported':False,'record_sha256':sha(record)}))

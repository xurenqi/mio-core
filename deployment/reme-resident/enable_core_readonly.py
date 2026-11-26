"""Extend only the existing planning gate to formal read scope; preserve auth/API."""
from pathlib import Path
import ast,hashlib,os,shutil,subprocess
assert os.geteuid()==0
p=Path('/home/ubuntu/.local/share/yuexi-core-settings/server.py')
b=p.read_bytes();assert hashlib.sha256(b).hexdigest()=='a717ee9ce30c982d298725181e5e3cade83150b9a4b1da437113e54bdab69cb6'
s=b.decode();needle="if _TaskPath('/opt/mio-yuexi/reme/enabled').read_text().strip()!='synthetic': raise ValueError('task planner disabled')"
assert s.count(needle)==1
s=s.replace(needle,"if _TaskPath('/opt/mio-yuexi/reme/enabled').read_text().strip() not in ('synthetic','formal-readonly'): raise ValueError('task planner disabled')")
compile(s,str(p),'exec')
def nodes(x):return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(x).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
old=nodes(b);new=nodes(s);assert old.keys()==new.keys() and all(old[n]==new[n] for n in old if n!='invoke')
backup=Path('/opt/mio-yuexi/formal-launch-backup-20261126/core-before-readonly.py');assert not backup.exists();shutil.copy2(p,backup)
tmp=p.with_name('.resident-readonly-core.py');tmp.write_text(s);st=p.stat();os.chmod(tmp,st.st_mode&0o777);os.chown(tmp,st.st_uid,st.st_gid);os.replace(tmp,p)
subprocess.run(['systemctl','restart','yuexi-core.service'],check=True)
print('formal readonly planner gate enabled; original API/authentication AST unchanged; sha256='+hashlib.sha256(p.read_bytes()).hexdigest())

"""Small integration hardening; no memory engine changes."""
from pathlib import Path
import hashlib,subprocess
APP=Path('/opt/mio-yuexi/reme')
def pin(n,h):assert hashlib.sha256((APP/n).read_bytes()).hexdigest()==h,n
pin('reme_planner.py','d327f3ab88300b1351443c415fc0ae6bcf3776c2509f3a60edf3b76ded0aef8c')
pin('reme_schema.py','00d2e4d82749bc0f51bb9a04409a0474d6bd4f46aaee6e867246bae7cb5ea65c')
for n in ['reme_planner.py','reme_schema.py']:
 s=(APP/n).read_text();s=s.replace("('search','memory_fetch')","('search','memory_fetch','memory_history')")
 compile(s,n,'exec');(APP/n).write_text(s)
p=APP/'core_instructions.txt';s=p.read_text();extra='Only persist the factual content explicitly requested in the current message. Do not add inferred dates, source dates, or universal claims. Use the trusted request date only for provenance, never a date inferred from retrieved documents.\n'
if extra not in s:s+=extra
p.write_text(s)
p=APP/'context_runtime.py';s=p.read_text();needle='def build(rows,summary,current,write_allowed=False):\n';assert s.count(needle)==1
s=s.replace(needle,needle+' from datetime import datetime,timezone,timedelta\n')
needle=" out=[{'role':'system','content':instructions()+'\\n'+policy}]";assert s.count(needle)==1
s=s.replace(needle," policy += '\\nTrusted request date (UTC+08:00): '+datetime.now(timezone(timedelta(hours=8))).date().isoformat()\n"+needle)
compile(s,str(p),'exec');p.write_text(s)
subprocess.run(['systemctl','restart','yuexi-core.service','mio-yuexi.service'],check=True)
print('read-only history enabled; explicit content/date policy hardened; memory engine unchanged')

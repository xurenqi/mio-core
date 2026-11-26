"""Clarify existing history semantics, then restart and audit real persistence."""
from pathlib import Path
import hashlib,json,subprocess
APP=Path('/opt/mio-yuexi/reme')
HISTORY='Every item in memory_history.versions is an earlier historical snapshot. The current revision is reported separately. A nonempty versions array proves prior contents were retained. Never infer chronological order from UUIDs or array ordering. Restore a user-selected actual version or a verified revision, and ask if the target is ambiguous.'
p=APP/'reme_schema.py';s=p.read_text();s+='\nfor t in TOOLS:\n if t["function"]["name"]=="memory_history":t["function"]["description"]+='+repr(HISTORY)+'\n';compile(s,str(p),'exec');p.write_text(s)
p=APP/'core_instructions.txt';s=p.read_text();s+=HISTORY+'\n';p.write_text(s)
r=Path(json.loads((APP/'resident-owner.json').read_text())['root']);p=r/'workspace/digest'
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
assert sha(p/'yuexi_project.md')=='49b85e783fc68f7654896fa9906863c3f361fe4e5ce6829f10a01792382e0456'
assert sha(p/'yuexi_memory_write_policy.md')=='a19b797e8a3424efc057d49a3efb723a098362d3cbb8aada1278bbd76b605365'
assert sha(APP/'guard.py')=='fa53aede36315d91f47acfbe1a777a428d93115175f75017c1b41a89672227f7'
subprocess.run(['systemctl','restart','yuexi-core.service','mio-yuexi.service'],check=True)
for unit in ['yuexi-core.service','mio-yuexi.service']:subprocess.run(['systemctl','is-active','--quiet',unit],check=True)
print(json.dumps({'mode':(APP/'enabled').read_text(),'files':{f.name:sha(f) for f in p.glob('*.md')},'history_count':sum(f.is_file() for f in (r/'private-history').rglob('*.json')),'guard_sha256':sha(APP/'guard.py'),'context_adapter_sha256':sha(APP/'context_adapter.py'),'restarted':True}))

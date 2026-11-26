"""Copy reviewed prototypes, never configuration or credential files."""
from pathlib import Path
import hashlib

HERE=Path(__file__).resolve().parent
SOURCES={
 'queue_guard.py':('/home/ubuntu/reme-pilot.UMyR14/durable-queue.pSbVAf/queue_guard.py','1135ed9814ed2eb7f27cfb8aaf7295162d9753d4cc598ab76fa6ec99c3f4dd92'),
 'guard.py':('/home/ubuntu/reme-pilot.UMyR14/native-dispatch.Ruuj1d/guard.py','5d8ff9347f28a89394358befbc661f3ef6d9b1757c953159c3e28670e95b04d1'),
 'reme_mcp_server.py':('/home/ubuntu/reme-pilot.UMyR14/native-dispatch.Ruuj1d/server.py','9ea93a0ce32b85af018f224f798ff7f647c79849acf1d4ed920640527554028e')}
for name,(source,expected) in SOURCES.items():
 b=Path(source).read_bytes();assert hashlib.sha256(b).hexdigest()==expected,'prototype source changed'
 if name=='guard.py':
  s=b.decode()
  s+='\n\ndef permit_check():\n import time\n raw=os.environ.get("REME_PERMIT_UNTIL")\n if os.environ.get("REME_TASK_SCOPE")!="write" or not raw or time.time()>=float(raw): raise ValueError("execution permit expired or read-only")\n'
  for old,new in [('def atomic(p,b):\n','def atomic(p,b):\n permit_check()\n'),
                  ('  os.replace(tmp,p)\n','  permit_check(); os.replace(tmp,p)\n'),
                  ('   def snapshot():\n','   def snapshot():\n    permit_check()\n'),
                  ('    if new is None: p.unlink()','    if new is None: permit_check(); p.unlink()')]:
   assert s.count(old)==1,'guard source mismatch';s=s.replace(old,new)
  b=s.encode()
 compile(b,name,'exec');(HERE/name).write_bytes(b)
print('reviewed queue and ReMe MCP guard prepared; no model/configuration access')

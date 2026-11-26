"""One-time fixture creation; never opens any production memory path."""
from pathlib import Path
import hashlib
import json
from memory_core.facts_v2 import FactStore
from memory_core.context_v2 import ContextStore
from memory_core.e5_v2 import E5Embedder

ROOT=Path('/var/lib/mio-yuexi-v2-pilot')
ASSETS=Path('/home/ubuntu/yuexi-embedding-pilot.tCM0C7')
path=ROOT/'synthetic.db'
if path.exists():
    raise SystemExit('fixture exists; refusing overwrite')
embed=E5Embedder(ASSETS/'model.onnx',ASSETS/'tokenizer.json',
    expected_tokenizer_sha256='0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39')
with FactStore(path) as s:
    for owner,code in [('yuexi','青瓷9064'),('mio','赤铜3187')]:
        text='虚构项目霜桥的代号是'+code+'。这只是一条隔离验收用的虚构记忆。'
        s.put(owner,'private','code',expected_revision=0,entity='霜桥',content=text,
            source_locator='synthetic:'+owner,source_text=text,quote=text,quote_start=0)
with ContextStore(path,embed) as s:
    s.rebuild('yuexi','private');s.rebuild('mio','private')
digest=hashlib.sha256(path.read_bytes()).hexdigest()
(ROOT/'fixture.sha256').write_text(digest+'\n')
print(json.dumps(dict(synthetic_fixture=True,sha256=digest)))

"""Synthetic acceptance only: preserve exact bytes, then switch/restore."""
import hashlib
from pathlib import Path
import shutil
import sys

ROOT=Path('/var/lib/mio-yuexi-v2-pilot')
path=ROOT/'synthetic.db';backup=ROOT/'synthetic.positive.db'
expected=(ROOT/'fixture.sha256').read_text().strip()
mode=sys.argv[1]
if mode=='empty':
    assert not backup.exists() and not path.is_symlink()
    assert hashlib.sha256(path.read_bytes()).hexdigest()==expected
    from memory_core.facts_v2 import FactStore
    from memory_core.context_v2 import ContextStore
    from memory_core.e5_v2 import E5Embedder
    assets=Path('/home/ubuntu/yuexi-embedding-pilot.tCM0C7')
    embed=E5Embedder(assets/'model.onnx',assets/'tokenizer.json',
        expected_tokenizer_sha256='0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39')
    empty=ROOT/'empty.db';assert not empty.exists()
    with FactStore(empty):pass
    with ContextStore(empty,embed) as s:s.rebuild('yuexi','private')
    shutil.copy2(path,backup);empty.replace(path)
    print('synthetic-only empty catalog selected; exact original retained')
elif mode=='restore':
    assert not backup.is_symlink() and hashlib.sha256(backup.read_bytes()).hexdigest()==expected
    backup.replace(path)
    assert hashlib.sha256(path.read_bytes()).hexdigest()==expected
    print('exact synthetic positive catalog restored')
else:raise SystemExit('unknown fixture operation')

"""Fixed synthetic-only runtime. No production path or model extraction."""
from pathlib import Path
import sys
import threading

RUNTIME = Path('/opt/mio-yuexi/v2-runtime')
if RUNTIME.is_dir():
    sys.path.insert(0,str(RUNTIME))

ASSETS = Path('/home/ubuntu/yuexi-embedding-pilot.tCM0C7')
STATE = Path('/var/lib/mio-yuexi-v2-pilot')
_reader = None
LOCK = threading.RLock()


def reader():
    global _reader
    if _reader is None:
        from memory_core.e5_v2 import E5Embedder
        from memory_core.reader_v2 import MemoryReader
        embed = E5Embedder(ASSETS/'model.onnx', ASSETS/'tokenizer.json',
            expected_tokenizer_sha256='0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39')
        _reader = MemoryReader(STATE/'synthetic.db',embed,'yuexi','private')
    return _reader

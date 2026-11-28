"""Fixed-owner trusted lifecycle. Loading a process grants no task permission."""
import atexit,json,threading
from pathlib import Path
from resident_lifecycle import install_for_synthetic_host,shutdown,active_bridge
CONFIG=Path('/opt/mio-yuexi/reme/resident-owner.json')
_error=None
def _start():
 global _error
 try:
  c=json.loads(CONFIG.read_text());root=Path(c['root'])
  assert root.is_dir() and not root.is_symlink()
  install_for_synthetic_host(root)
  import l4_host,context_store
  l4_host.start(c['owner'],context_store.ROOT,Path('/var/lib/mio-yuexi-v2-pilot/l4-derived'))
 except BaseException as e:_error=type(e).__name__
def require_bridge():
 b=active_bridge()
 if b is None or b.poisoned:raise RuntimeError('resident_unavailable:'+str(_error))
 return b
def start():
 if CONFIG.exists():threading.Thread(target=_start,daemon=True,name='reme-resident-init').start()
atexit.register(shutdown)
from l4_host import close as close_l4
atexit.register(close_l4)

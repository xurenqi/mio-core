"""Hash-checked synthetic deployment and rollback through existing approval."""
import hashlib,json,os,pwd,shutil,stat,subprocess,sys,tempfile
from pathlib import Path
STAGE=Path('/home/ubuntu/reme-sites-integration-20261126')
APP=Path('/opt/mio-yuexi/reme');BACKUP=Path('/opt/mio-yuexi/reme-backup-20261126')
CORE=Path('/home/ubuntu/.local/share/yuexi-core-settings/server.py')
BRIDGE=Path('/opt/mio-yuexi/service.py')
STATE=Path('/var/lib/mio-yuexi-reme')
DROP=Path('/etc/systemd/system/mio-yuexi.service.d/50-reme-tasks.conf')
BASE_CORE='b05be316f0f26283f5c78d60932db69c005f9813b88a6e5c77bd6334e3c65a34'
BASE_BRIDGE='f251ed82179ff89443463244dc5c72c5823e74ebc47562c6ebcd727ae670509b'
MODULES=['queue_guard.py','guard.py','reme_mcp_server.py','reme_runtime.py','reme_schema.py',
 'reme_execution.py','reme_gateway.py','reme_planner.py','reme_tool_client.py']
def sha(b):return hashlib.sha256(b).hexdigest()
def atomic(path,data):
 old=path.stat();fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.reme-deploy-')
 try:
  with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
  os.chmod(tmp,stat.S_IMODE(old.st_mode));os.chown(tmp,old.st_uid,old.st_gid);os.replace(tmp,path)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
def restart():
 subprocess.run(['systemctl','daemon-reload'],check=True)
 for unit in ('yuexi-core.service','mio-yuexi.service'):
  subprocess.run(['systemctl','restart',unit],check=True)
  subprocess.run(['systemctl','is-active','--quiet',unit],check=True)
def install():
 assert not CORE.is_symlink() and not BRIDGE.is_symlink()
 old_core=CORE.read_bytes();old_bridge=BRIDGE.read_bytes()
 assert sha(old_core)==BASE_CORE and sha(old_bridge)==BASE_BRIDGE,'live source changed'
 assert not BACKUP.exists() and not DROP.exists() and not APP.exists(),'existing deployment'
 manifest=json.loads((STAGE/'manifest.json').read_text());source={}
 for name in MODULES+['candidate-core.py']:
  b=(STAGE/name).read_bytes();assert sha(b)==manifest['sha256'][name],'staged source changed: '+name
  compile(b,name,'exec');source[name]=b
 BACKUP.mkdir(mode=0o700)
 shutil.copy2(CORE,BACKUP/'core.py');shutil.copy2(BRIDGE,BACKUP/'bridge.py')
 APP.mkdir(mode=0o755);APP.chmod(0o755)
 for name in MODULES:
  (APP/name).write_bytes(source[name]);(APP/name).chmod(0o644)
 (APP/'enabled').write_text('disabled');(APP/'enabled').chmod(0o644)
 STATE.mkdir(mode=0o700);u=pwd.getpwnam('ubuntu');os.chown(STATE,u.pw_uid,u.pw_gid)
 wrapper=Path('/opt/mio-yuexi/reme_handler.py')
 wrapper.write_text("import sys\nif '/opt/mio-yuexi/reme' not in sys.path: sys.path.insert(0,'/opt/mio-yuexi/reme')\nfrom reme_gateway import handle\n")
 wrapper.chmod(0o644)
 original=old_bridge.decode();needle='from pilot_v2_handler import handle';assert original.count(needle)==1
 new_bridge=original.replace(needle,'from reme_handler import handle').encode()
 receipt=dict(core_sha256=sha(source['candidate-core.py']),bridge_sha256=sha(new_bridge))
 try:
  DROP.parent.mkdir(exist_ok=True);DROP.write_text('[Service]\nReadWritePaths=/var/lib/mio-yuexi-reme\n')
  atomic(CORE,source['candidate-core.py']);atomic(BRIDGE,new_bridge)
  (BACKUP/'installed.json').write_text(json.dumps(receipt))
  restart()
 except Exception:
  atomic(CORE,old_core);atomic(BRIDGE,old_bridge);DROP.unlink(missing_ok=True)
  (APP/'enabled').write_text('disabled');restart();raise
 print(json.dumps(dict(installed=True,synthetic_enabled=False,**receipt)))
def toggle(enabled):
 assert BACKUP.is_dir() and (APP/'enabled').is_file()
 (APP/'enabled').write_text('synthetic' if enabled else 'disabled')
 if not enabled:
  subprocess.run(['systemctl','restart','mio-yuexi.service'],check=True)
 print('synthetic task feature '+('enabled' if enabled else 'disabled'))
def rollback():
 record=json.loads((BACKUP/'installed.json').read_text())
 assert sha(CORE.read_bytes())==record['core_sha256'] and sha(BRIDGE.read_bytes())==record['bridge_sha256']
 assert sha((BACKUP/'core.py').read_bytes())==BASE_CORE and sha((BACKUP/'bridge.py').read_bytes())==BASE_BRIDGE
 (APP/'enabled').write_text('disabled')
 atomic(CORE,(BACKUP/'core.py').read_bytes());atomic(BRIDGE,(BACKUP/'bridge.py').read_bytes())
 DROP.unlink(missing_ok=True);restart();print('original core and v31 bridge restored')
if __name__=='__main__':
 assert os.geteuid()==0
 mode=sys.argv[1]
 if mode=='install':install()
 elif mode in ('enable','disable'):toggle(mode=='enable')
 elif mode=='rollback':rollback()
 else:raise SystemExit('unknown mode')

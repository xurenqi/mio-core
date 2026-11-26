"""Reviewed test-only install/disable/rollback. Run through existing approval."""
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys

STAGE=Path('/home/ubuntu/memory-v2-two-phase-20261126')
APP=Path('/opt/mio-yuexi')
BACKUP=APP/'v2-backup-20261126'
DROP=Path('/etc/systemd/system/mio-yuexi.service.d/40-synthetic-two-phase.conf')
STATE=Path('/var/lib/mio-yuexi-v2-pilot')
PYTHON='/home/ubuntu/yuexi-embedding-pilot.tCM0C7/venv/bin/python'
BASE='5bfcdca4a0179e3fb542e083bb612476791a172cbb87793a2221adbaa3b3fc2b'


def digest(data):return hashlib.sha256(data).hexdigest()


def restart():
    subprocess.run(['systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','restart','mio-yuexi.service'],check=True)
    subprocess.run(['systemctl','is-active','--quiet','mio-yuexi.service'],check=True)


def configuration(enabled):
    DROP.parent.mkdir(exist_ok=True)
    DROP.write_text('[Service]\nExecStart=\nExecStart='+PYTHON+' /opt/mio-yuexi/service.py\n'
        'ReadWritePaths=/var/lib/mio-yuexi-v2-pilot\n'
        'Environment=PYTHONDONTWRITEBYTECODE=1\nEnvironment=MIO_YUEXI_TWO_PHASE_PILOT='+
        ('synthetic-v2' if enabled else 'disabled')+'\n')


def install():
    assert digest((APP/'service.py').read_bytes())==BASE,'service changed'
    assert not DROP.exists(),'existing deployment; do not overwrite'
    if BACKUP.exists():
        assert digest((BACKUP/'service.py').read_bytes())==BASE and not (BACKUP/'installed.sha256').exists(),'unsafe partial deployment'
    manifest=json.loads((STAGE/'core-manifest.json').read_text())
    src=Path('/home/ubuntu/memory-core-v2-dev-20261126/src/memory_core')
    reviewed={}
    for name,expected in manifest['sha256'].items():
        data=(src/name).read_bytes().rstrip()+b'\n'
        assert digest(data)==expected,'unreviewed core: '+name
        compile(data,name,'exec');reviewed[name]=data
    for name,expected in manifest['transport'].items():
        data=(STAGE/name).read_bytes()
        assert digest(data)==expected,'staged source changed: '+name
        compile(data,name,'exec')
    BACKUP.mkdir(mode=0o700,exist_ok=True)
    if not (BACKUP/'service.py').exists():shutil.copy2(APP/'service.py',BACKUP/'service.py')
    runtime=APP/'v2-runtime'/'memory_core';runtime.mkdir(parents=True,exist_ok=True)
    runtime.parent.chmod(0o755);runtime.chmod(0o755)
    (runtime/'__init__.py').write_text('');(runtime/'__init__.py').chmod(0o644)
    for name,data in reviewed.items():
        (runtime/name).write_bytes(data);(runtime/name).chmod(0o644)
    for name in manifest['transport']:
        shutil.copyfile(STAGE/name,APP/name);(APP/name).chmod(0o644)
    account=pwd.getpwnam('ubuntu')
    STATE.mkdir(mode=0o700,exist_ok=True);os.chown(STATE,account.pw_uid,account.pw_gid)
    subprocess.run(['runuser','-u','ubuntu','--','env',
        'PYTHONPATH=/opt/mio-yuexi/v2-runtime',PYTHON,str(APP/'setup_synthetic.py')],check=True)
    source=(APP/'service.py').read_text()
    old='from agent import Refusal, handle'
    assert source.count(old)==1,'unexpected service import'
    source=source.replace(old,'from agent import Refusal\nfrom pilot_v2_handler import handle')
    compile(source,'service.py','exec')
    (APP/'service.py').write_text(source)
    (BACKUP/'installed.sha256').write_text(digest(source.encode())+'\n')
    try:
        configuration(True);restart()
    except Exception:
        shutil.copy2(BACKUP/'service.py',APP/'service.py')
        DROP.unlink(missing_ok=True);restart();raise
    print(json.dumps(dict(installed=True,synthetic_only=True,normal_agent_unchanged=True,
        service_sha256=digest(source.encode()))))


def rollback():
    assert digest((APP/'service.py').read_bytes())==(BACKUP/'installed.sha256').read_text().strip()
    assert digest((BACKUP/'service.py').read_bytes())==BASE
    shutil.copy2(BACKUP/'service.py',APP/'service.py');DROP.unlink(missing_ok=True);restart()
    print('original service restored; fixture and rollback evidence retained')


if __name__=='__main__':
    assert os.geteuid()==0,'root deployment required'
    mode=sys.argv[1]
    if mode=='install':install()
    elif mode=='disable':configuration(False);restart();print('two-phase pilot disabled')
    elif mode=='rollback':rollback()
    else:raise SystemExit('unknown operation')

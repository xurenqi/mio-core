"""Real-model L2 exchange in isolated data, using the existing signed wire adapter.

Executed only by the temporary service acceptance hook. No production data roots,
identity or issuer secret are reused; the host passes its existing DS dispatcher
credential through a private process pipe, never command arguments or reports.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib, hmac, json, os, secrets, sys, time, uuid


def run(runtime_credential):
    import context_store, reme_runtime, memory_layer_config
    import auto_memory, memory_change_review as review
    with TemporaryDirectory(prefix='v1-l2-real-signed-') as temporary:
        root=Path(temporary)
        context_store.ROOT=root/'archive';context_store.ROOT.mkdir()
        reme_runtime.ROOT=root/'queue';reme_runtime.ROOT.mkdir()
        reme_runtime.FLAG=root/'enabled'
        # Import while disabled: no production startup recovery or resident host.
        import reme_gateway as gateway
        gateway.ROOT=reme_runtime.ROOT;gateway.FLAG=reme_runtime.FLAG
        reme_runtime.FLAG.write_text('synthetic')
        workspace=root/'memory';(workspace/'workspace/digest').mkdir(parents=True)
        gateway.owner_root=lambda owner:workspace
        import reme_execution
        reme_execution.owner_root=lambda owner:workspace
        memory_layer_config.CONFIG=root/'policy.json'
        memory_layer_config.CONFIG.write_text('{}')
        owner=hashlib.sha256(b'v1-isolated-signed-l2').hexdigest();epoch=1
        conversation='v1-isolated-l2-evidence'
        context_store.append(owner,conversation,'fixture-source-first',
            '合成验收用户：我的长期技术交流偏好是先给结论，再解释必要依据。','收到',created=1760000000)
        original='合成验收用户：请把上一条说的这种交流方式记为长期偏好。'
        context_store.append(owner,conversation,'fixture-source-second',original,'收到',created=1760000060)
        revision=auto_memory.set_enabled(owner,epoch,True,0)['revision']
        with context_store.readonly() as db:
            tid=db.execute('SELECT max(id) FROM turns WHERE owner=?',(owner,)).fetchone()[0]
        source=json.dumps([{'turn_id':tid,'quote':original,'excerpt':original}],ensure_ascii=False)
        proposal={'tool':'memory_create','args':{'path':'digest/yuexi_l2_index.md',
            'expected_revision':'missing','content':'合成验收用户长期技术交流偏好：先给结论，再解释必要依据。'},
            'source':source,'source_sha':review.digest(source),
            'reason':'用户原话指代上一轮交流方式；需结合所属会话上文核对具体内容。',
            'cognition':{'conversation':conversation,'generation':0,'settings_revision':revision}}
        # Independent fixture issuer: same production verify/process/prepare/commit.
        issuer=secrets.token_bytes(32)
        wire=[]
        def send(phase, **payload):
            now=time.time()
            envelope={'protocol':gateway.PROTOCOL,'phase':phase,'owner':owner,'timestamp':now,
                'grant':{'epoch':epoch,'active':True,'expires':now+4.9},**payload}
            raw=json.dumps(envelope,separators=(',',':')).encode()
            signature=hmac.new(issuer,('mio-yuexi-reme-'+phase+'-v1\n').encode()+raw,hashlib.sha256).hexdigest()
            verified=gateway.verify(raw,signature,issuer)
            result=gateway.process(verified,runtime_credential)
            wire.append({'phase':phase,'state':result.get('state'),'step':result.get('step')})
            return result
        # Staging is fixture setup only, never a formal write or test-only route.
        q=reme_runtime.Tasks()
        q.synchronize(owner,{'epoch':epoch,'active':True,'expires':time.time()+4.9})
        jid=q.submit(owner,'v1-real-signed-l2-fixture','synthetic isolated acceptance','write')
        review.stage(owner,jid,epoch,proposal)
        q.save_data(jid,{'kind':'formal_change_review','candidate_job':jid,'calls':[],'effects':[]})
        q.db.close()
        stages=[]
        for index in range(3):
            state=send('status',task_id=jid)
            if state['state']!='queued' or state['next_action']!='formal_change_review':
                break
            key='v1-l2-stage-'+str(index)
            nonce=uuid.uuid4().hex
            prep=send('prepare',task_id=jid,request_key=key,nonce=nonce)
            permit={'owner':owner,'job':jid,'epoch':epoch,'step':prep['step'],'scope':'write',
                'nonce':nonce,'expires':min(time.time()+4.8,prep['expires'])}
            send('commit',task_id=jid,request_key=key,preparation_id=prep['preparation_id'],
                 digest=prep['digest'],permit=permit)
            until=time.monotonic()+23
            while time.monotonic()<until:
                time.sleep(.2)
                state=send('status',task_id=jid)
                if state['state']!='running':break
            q=reme_runtime.Tasks();data=q.data(jid);q.db.close()
            stages.append({'step':state['step'],'state':state['state'],'next':data['kind'],
                'phase':data.get('evidence_phase'),'usage':state.get('model_usage',[])})
            if index==0 and data.get('evidence_phase')!='supplement':break
        q=reme_runtime.Tasks();data=q.data(jid)
        count=q.one('SELECT count(*) n FROM permits WHERE job=?',jid)['n']
        exchange=data.get('evidence_exchange',[])
        roles=[(m.get('provider'),m.get('stage')) for m in data.get('model_usage',[])]
        passed=(len(stages)==3 and count==3 and len(exchange)==1
            and bool(exchange[0].get('response')) and len(exchange[0].get('evidence',[]))==2
            and roles==[('qwen','formal_change_review'),('deepseek','formal_change_review'),('qwen','formal_change_review')]
            and not data.get('effects') and not (workspace/'workspace/digest/yuexi_l2_index.md').exists())
        # Never issue the commit permit for the proposed L2 mutation.
        send('cancel',task_id=jid,request_key='v1-l2-fixture-finish')
        q.db.close()
        return {'passed':passed,'task_id':jid,'isolation':'synthetic owner/data/issuer',
            'permits':count,'stages':stages,'model_roles':roles,'evidence_rounds':len(exchange),
            'effects':[],'signed_messages':len(wire),'mutation_commit_executed':False}


def launch(runtime_credential):
    """Temporary host hook: consume once, launch in a separate process namespace."""
    import subprocess, threading
    marker=Path('/var/lib/mio-yuexi-reme/v1-acceptance-request')
    if not marker.exists():return
    marker.rename(marker.with_suffix('.consumed'))
    report=Path('/var/lib/mio-yuexi-reme/v1-l2-real-signed-report.json')
    def work():
        try:
            result=subprocess.run(['/home/ubuntu/reme-pilot.UMyR14/venv/bin/python',str(Path(__file__))],
                input=json.dumps({'runtime_credential':runtime_credential.decode() if isinstance(runtime_credential,bytes) else runtime_credential}),
                capture_output=True,text=True,timeout=90,
                env={**os.environ,'PYTHONPATH':'/opt/mio-yuexi/reme:/opt/mio-yuexi'})
            value=json.loads(result.stdout) if result.returncode==0 else {'passed':False,'error':'isolated process failed'}
        except Exception as error:value={'passed':False,'error':type(error).__name__}
        report.write_text(json.dumps(value,ensure_ascii=False,indent=2));report.chmod(0o600)
    threading.Thread(target=work,name='v1-l2-isolated-acceptance',daemon=True).start()


if __name__=='__main__':
    try:
        material=json.load(sys.stdin)
        result=run(material['runtime_credential'])
    except Exception as error:
        result={'passed':False,'error':type(error).__name__}
    print(json.dumps(result,ensure_ascii=False))

"""Only new action-budget boundaries; no models, original data or ReMe replay."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,time,uuid
import l32_transfer,memory_pool_commit as pool,memory_layer_config
from auto_memory_job import fingerprint
from reme_runtime import Tasks

with TemporaryDirectory(prefix='l32-action-budget-') as temporary:
    root=Path(temporary)
    memory_layer_config.CONFIG=root/'policy.json'
    memory_layer_config.CONFIG.write_text(json.dumps({'l32_require_savings':False}))
    docs={'auto-'+format(i,'032x')+'.md':'# synthetic source '+str(i)+'\n' for i in range(18)}
    with patch.object(l32_transfer,'episodic_documents',return_value=docs.items()):
        selected=l32_transfer.maintenance_corpus(root,max_documents=15)
    assert len(selected)==15 and all(docs[n]==value for n,value in selected.items())
    assert len(docs)==18
    q=Tasks(root/'queue.sqlite');owner='synthetic-action-budget';epoch=1
    q.grant(owner,epoch,time.time()+300,'write')
    jid=q.submit(owner,'synthetic-budget-boundary','test','write')
    q.db.execute('UPDATE jobs SET step=7 WHERE id=?',(jid,))
    anchor=sorted(docs)[0];content='# consolidated synthetic result\n'
    result={'path':'digest/'+anchor,'content':content}
    metadata=pool.pool_metadata(result,docs)
    proposal={'tool':'memory_update','args':{'path':result['path'],'content':content,
        'expected_revision':metadata['revisions'][anchor]},'source':json.dumps(docs),
        'maintenance':{'pool':metadata,'settings_revision':1}}
    q.save_data(jid,{'kind':'formal_change_commit','candidate_job':jid,
                    'reviewed_corpus':fingerprint(docs),'calls':[],'effects':[]})
    permit={'owner':owner,'job':jid,'epoch':epoch,'step':7,'scope':'write',
            'expires':time.time()+5,'nonce':uuid.uuid4().hex}
    attempt=q.begin(owner,jid,7,permit)
    def forbidden(*args,**kwargs):raise AssertionError('must stop before any mutation')
    pool.run_pool(q,owner,jid,attempt,permit,root,forbidden,proposal,'approved')
    state=q.data(jid)
    assert q.job(owner,jid)['state']=='done' and state['answer']=='stage_budget_exceeded'
    assert not state['effects'] and 'pool_cursor' not in state
    assert not list(root.glob('workspace/**/*'))
    q.db.close()
    print('PASS bounded corpus keeps complete files; over-budget pool stops before first mutation')

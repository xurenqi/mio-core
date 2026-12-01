"""Only the new active entry: synthetic archive and no formal tool dispatch."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json, os, sys, time, uuid
import context_store, auto_memory, memory_layer_config as config
import active_compaction as active, l4_preview_job as runner
import memory_maintenance_job as route
from reme_runtime import Tasks
from auto_memory_job import fingerprint
from memory_change_job import stage_organizer

background = sys.argv[1:] == ["tencent"]


with TemporaryDirectory(prefix='v1-active-route-') as tmp:
    root = Path(tmp)
    context_store.ROOT = root / 'archive'
    context_store.ROOT.mkdir()
    config.CONFIG = root / 'policy.json'
    config.CONFIG.write_text(json.dumps({k: False for k in (
        'l32_keyword_filter', 'l32_document_protection', 'l32_history_state_block',
        'l32_auto_replan', 'l32_require_savings', 'l32_hide_reference_metadata')}))
    owner, epoch, conversation = 'v1-active-synthetic', 1, 'v1-active-test'
    context_store.append(owner, conversation, 'synthetic-turn', '合成测试任务甲', '收到', created=1760000000)
    rev = auto_memory.set_enabled(owner, epoch, True, 0)['revision']
    q = Tasks(root / 'queue.sqlite')
    q.grant(owner, epoch, time.time() + 300, 'write')
    jid = q.submit(owner, 'synthetic-active-route', 'test', 'read')
    q.save_data(jid, {'kind': 'external_tool', 'pending': {'id': 'call-active', 'name': active.NAME,
        'args': {'layer': 'L3.2'}}, 'mcp_tools': [{'function': {'name': active.NAME}}],
        'chat': {'conversation': conversation}, 'messages': [], 'calls': [], 'effects': [],
        'context': {'summary_calls': 0}})

    def permit():
        step = q.job(owner, jid)['step']
        p = dict(owner=owner, job=jid, epoch=epoch, step=step, scope='read',
                 expires=time.time()+5, nonce=uuid.uuid4().hex)
        return p, q.begin(owner, jid, step, p)

    p, attempt = permit()
    if background:
        request = q.data(jid)
        active.run(q, owner, jid, attempt, p, root, None)
        refused = q.data(jid)
        assert q.job(owner, jid)['state'] == 'done'
        assert json.loads(refused['messages'][-1]['content'])['status'] == 'background_unavailable'
        assert 'maintenance_requested_revision' not in refused and not refused['effects']

        jid = q.submit(owner, 'synthetic-active-delegated', 'test', 'read')
        q.save_data(jid, request)
        q.db.execute('INSERT INTO delegated_owners VALUES(?,?,?,?)', (owner, epoch, time.time()+300, 0))
        flag = root / 'mode'
        flag.write_text('formal-write')
        p, attempt = permit()
        with patch('reme_runtime.FLAG', flag), patch('model_roles.available', return_value=True), \
             patch.dict(os.environ, {'MIO_YUEXI_DELEGATED_TASKS':'1'}):
            active.run(q, owner, jid, attempt, p, root, None)
        accepted = q.data(jid)
        assert q.job(owner, jid)['state'] == 'done'
        assert accepted['maintenance_requested_revision'] == rev and not accepted['effects']
        assert json.loads(accepted['messages'][-1]['content'])['status'] == 'accepted_for_background'
        assert accepted['messages'][-1]['tool_call_id'] == 'call-active'

        # An already-queued legacy planning receipt is still routed by the worker.
        jid = q.submit(owner, 'synthetic-already-queued-plan', 'test', 'read')
        q.save_data(jid, dict(request, kind='maintenance_plan', maintenance_active=True,
                              maintenance_revision=rev))
    else:
        active.run(q, owner, jid, attempt, p, root, None)
    assert q.data(jid)['kind'] == 'maintenance_plan'
    assert q.data(jid)['maintenance_revision'] == rev
    docs = {'auto-'+'1'*32+'.md': '# synthetic\n'}
    decision = {'state': 'lookup', 'request': {'operation': 'search', 'query': '合成任务'}}
    with patch.object(runner, 'corpus', return_value=docs), patch.object(runner, 'available', return_value=True), \
         patch.object(runner, 'l2_reference', return_value=''), patch.object(runner, 'plan', return_value=decision), \
         patch('l32_transfer.episodic_documents', return_value=docs.items()):
        p, attempt = permit()
        route.run(q, owner, jid, attempt, p, root)
    state = q.data(jid)
    assert state['maintenance_l4']['pending'] and state['pending']['id'] == 'call-active'
    assert state['kind'] == 'maintenance_plan' and not state['effects']
    # Simulate the already-accepted separate L4 read; do not retest its engine.
    state['maintenance_l4']['pending'] = None
    q.save_data(jid, state)
    with patch.object(runner, 'corpus', return_value=docs), patch.object(runner, 'available', return_value=True), \
         patch.object(runner, 'l2_reference', return_value=''), patch.object(runner, 'plan', return_value={'state': 'keep'}), \
         patch('l32_transfer.episodic_documents', return_value=docs.items()):
        p, attempt = permit()
        route.run(q, owner, jid, attempt, p, root)
    state = q.data(jid)
    assert state['kind'] == 'model' and q.job(owner, jid)['state'] == 'queued'
    assert state['messages'][-1]['tool_call_id'] == 'call-active'
    assert state['calls'] == [active.NAME] and 'maintenance_l4' not in state
    assert 'maintenance_candidate' not in state and not state['effects']
    assert not list(root.glob('workspace/**/*'))
    # New active caller stages only; the already-accepted pool committer is not invoked.
    second = q.submit(owner, 'synthetic-active-proposed', 'test', 'read')
    ready = q.data(jid)
    ready.update(kind='maintenance_plan', maintenance_active=True, maintenance_revision=rev,
                 pending={'id':'call-proposed','name':active.NAME,'args':{'layer':'L3.2'}}, calls=[])
    q.save_data(second, ready)
    row = q.job(owner, second)
    p = dict(owner=owner,job=second,epoch=epoch,step=row['step'],scope='read',
             expires=time.time()+5,nonce=uuid.uuid4().hex)
    attempt = q.begin(owner, second, row['step'], p)
    with patch.object(runner, 'corpus', return_value=docs), patch.object(runner, 'available', return_value=True), \
         patch.object(runner, 'l2_reference', return_value=''), \
         patch.object(runner, 'plan', return_value={'state':'proposed','pool_sources':sorted(docs), 'path':'digest/'+next(iter(docs)), 'content':'# 合并后的合成记忆\n'}), \
         patch('l32_transfer.episodic_documents', return_value=docs.items()), \
         patch('memory_change_job.stage_organizer', wraps=stage_organizer) as stage:
        route.run(q,owner,second,attempt,p,root)
    proposed = q.data(second)
    assert stage.call_count == 1 and stage.call_args.args[1] == second
    args = stage.call_args.args
    assert args[:4] == (owner, second, epoch, rev)
    assert args[4]['path'] == 'digest/'+next(iter(docs)) and args[5] == docs
    assert json.loads(proposed['messages'][-1]['content'])['formal_committed'] is False
    assert proposed['maintenance_candidate'] is True and proposed['maintenance_corpus_sha']==fingerprint(docs)
    assert proposed['kind']=='model' and not proposed['effects']
    assert json.loads(proposed['messages'][-1]['content'])['status']=='pending_guarded_commit'
    assert not list(root.glob('workspace/**/*'))
    q.db.close()
    print('PASS active entry -> autonomous planner -> L4 request -> keep/proposed -> paired chat continuation; read scope, no memory mutation')

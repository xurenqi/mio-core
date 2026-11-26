"""Same private route and secret; legacy traffic delegates unchanged."""
import hashlib
import json
import os
import time

import agent
from pilot_v2_runtime import STATE, LOCK, reader
from pilot_v2_protocol import verified, receipt
from memory_core.yuexi_dispatch_v2 import DispatchLedger
from memory_core.yuexi_context_v2 import YuexiContextBridge


def task_result(database, b, state, answer):
    with agent.connect(database) as db:
        db.execute("UPDATE tasks SET state=?,answer=?,message=CASE WHEN ?='done' THEN message ELSE NULL END WHERE owner=? AND request_key=? AND state='running'",
            (state,answer,state,b.owner,b.request_key))


def process(raw, signature, secret, database, core_token, *, now=None, caller=None,
            state_dir=STATE, memory_reader=None):
    if isinstance(secret,bytes):secret=secret.decode('utf-8')
    clock = time.time if now is None else lambda: now
    phase,b,e = verified(raw,signature,secret,int(clock()))
    state_dir.mkdir(mode=0o700,exist_ok=True)
    with LOCK, DispatchLedger(state_dir/'dispatch.db',clock=clock) as ledger:
        # Bind the trusted Sites principal once in this dedicated pilot journal.
        ledger.db.execute('CREATE TABLE IF NOT EXISTS pilot_owner (singleton INTEGER PRIMARY KEY CHECK(singleton=1),owner TEXT NOT NULL)')
        ledger.db.execute('INSERT OR IGNORE INTO pilot_owner VALUES (1,?)',(b.owner,))
        pinned=ledger.db.execute('SELECT owner FROM pilot_owner WHERE singleton=1').fetchone()[0]
        ledger.db.commit()
        if pinned != b.owner:
            raise PermissionError('wrong pilot identity')
        with ledger.db:
            ledger._expire(int(clock()))
        old = ledger._row(b)
        if phase == 'receipt':
            row=ledger._receipt(old) if old else dict(preparation_id=None,digest=None,expires=0,
                state='missing',memory_status='disabled',answer=None)
            return receipt(phase,b,row)
        if phase == 'prepare':
            if old:
                return receipt(phase,b,ledger._receipt(old))
            original=json.loads(e['original'])
            owner,args=agent.validated(dict(original,timestamp=int(clock())),int(clock()))
            with agent.connect(database) as db:
                replay,history=agent.admit(db,owner,args,int(clock()))
            if replay is not None:
                raise PermissionError('request already admitted outside pilot ledger')
            prompt=args['message']
            if history:
                past=[dict(user=r['message'][:480],assistant=r['answer'][:480]) for r in reversed(history)]
                prompt='会话历史（仅供理解）：\n'+json.dumps(past,ensure_ascii=False)+'\n当前用户消息：\n'+prompt
            # This is the signed prepare admission, not a fresh dispatch grant.
            authorize=lambda owner: owner==b.owner and int(clock())<e['expires']
            try:
                bridge=YuexiContextBridge(authenticated_owner=b.owner,enabled=True,
                    reader=memory_reader or reader(),authorize=authorize)
                row=ledger.prepare_verified(b,expires=e['expires'],build=lambda:
                    bridge.prepare(owner=b.owner,message=args['message'],existing_prompt=prompt))
            except Exception:
                task_result(database,b,'failed',None)
                raise
            return receipt(phase,b,row)
        if not old or old['expires']!=e['expires']:
            raise PermissionError('preparation mismatch')
        row,prompt=ledger.claim_verified(b,preparation_id=e['preparation_id'],
            digest=e['digest'],permit_expires=e['permit_expires'])
        if prompt is None:
            return receipt(phase,b,row)
        try:
            # Claim is durably committed first; a crash never permits redispatch.
            fn=caller or agent.core_call
            result=fn('tools/call',{'name':'yuexi_analyze','arguments':{'prompt':prompt}},core_token)
            answer='\n'.join(p['text'] for p in result.get('content',[])
                if p.get('type')=='text' and isinstance(p.get('text'),str)).strip()
            core_text=core_token.decode('utf-8') if isinstance(core_token,bytes) else core_token
            if not answer or core_text in answer or secret in answer:
                raise ValueError('empty model answer')
            answer=answer[:2400]
            row=ledger.finish(b,preparation_id=e['preparation_id'],answer=answer)
            task_result(database,b,'done',answer)
        except Exception:
            row=ledger.finish(b,preparation_id=e['preparation_id'],uncertain=True)
            task_result(database,b,'uncertain',None)
        return receipt(phase,b,row)


def handle(raw, signature, secret, database, core_token, now=None, caller=None):
    envelope=json.loads(raw)
    if isinstance(envelope,dict) and envelope.get('protocol')=='yuexi-memory-v2':
        if os.environ.get('MIO_YUEXI_TWO_PHASE_PILOT')!='synthetic-v2':
            raise agent.Refusal('pilot_disabled')
        try:
            return process(raw,signature,secret,database,core_token,now=now,caller=caller)
        except (PermissionError,ValueError,TypeError,KeyError):
            raise agent.Refusal('invalid_pilot_request') from None
    return agent.handle(raw,signature,secret,database,core_token,now=now,caller=caller or agent.core_call)

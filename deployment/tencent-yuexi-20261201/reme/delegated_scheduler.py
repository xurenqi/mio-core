"""Service loop for explicitly delegated tasks, using the existing phase executor."""

import logging
import threading
import time
import uuid

from queue_guard import Denied
from reme_runtime import Tasks


def admit_internal(queue):
    from auto_memory_job import JOB_PREFIX, submit
    from chat_adapter import sync
    from cognition_idle_budget import QUESTION, wake
    now = queue.clock()
    for row in queue.db.execute(
        "SELECT d.* FROM delegated_owners d JOIN grants g USING(owner) "
        "WHERE g.epoch=d.epoch AND g.active=1 AND d.expires>? AND g.expires>?",
        (now, now),
    ).fetchall():
        owner, epoch = row['owner'], row['epoch']
        grant = {'epoch': epoch, 'expires': row['expires']}
        sources = queue.db.execute(
            """SELECT j.id FROM jobs j JOIN task_data t ON t.job=j.id
               WHERE j.owner=? AND j.epoch=? AND j.state='done' AND j.rowid>?
                 AND json_type(t.state_json,'$.chat')='object'
                 AND NOT EXISTS(SELECT 1 FROM task_data c
                                WHERE json_extract(c.state_json,'$.source_job')=j.id)
               ORDER BY j.rowid""", (owner, epoch, row['start_row']),
        ).fetchall()
        for source in sources:
            jid = source['id']
            if sync(queue, owner, jid).get('auto_memory_ready') is not True:
                continue
            result = submit(queue, owner, dict(grant=grant, scope='write',
                question=JOB_PREFIX+jid, request_key='auto-memory-v2-'+jid))
            if result.get('state') == 'queued':
                queue.db.execute('INSERT OR IGNORE INTO delegated_tasks VALUES (?,?)',
                                 (result['task_id'], row['expires']))
            break
        from l32_transfer import admit_continuation
        admit_continuation(queue,owner,epoch,row["expires"])
        from l33_notes import admit_pending
        admit_pending(queue,owner,epoch,row['expires'])
        from autonomous_save import admit_pending as admit_autonomous
        admit_autonomous(queue,owner,epoch,row['expires'])
        result = wake(queue, owner, dict(grant=grant, scope='read', question=QUESTION,
            request_key='local-idle-'+str(epoch)+'-'+str(int(now//60))))
        if result.get('state') == 'queued':
            queue.db.execute('INSERT OR IGNORE INTO delegated_tasks VALUES (?,?)',
                             (result['task_id'], row['expires']))


def tick(queue, credential):
    from reme_execution import launch
    rows = queue.db.execute(
        """SELECT j.id,j.owner,j.epoch,j.step,j.scope,d.expires AS deadline
           FROM delegated_tasks d JOIN jobs j ON j.id=d.job
           JOIN grants g ON g.owner=j.owner AND g.epoch=j.epoch
           WHERE j.state='queued' AND g.active=1 AND d.expires>?
             AND g.expires>? AND j.step<CASE WHEN EXISTS (
               SELECT 1 FROM task_data t WHERE t.job=j.id AND json_type(t.state_json,'$.chat')='object')
               THEN 48 ELSE 24 END ORDER BY j.rowid LIMIT 4""",
        (queue.clock(), queue.clock()),
    ).fetchall()
    for job in rows:
        nonce = uuid.uuid4().hex
        key = 'local-' + nonce
        prep = None
        try:
            prep = queue.prepare(job['owner'], job['id'], key, nonce)
            if prep['state'] != 'prepared':
                continue
            end = min(queue.clock() + 5, prep['expires'], job['deadline'])
            permit = dict(owner=job['owner'], job=job['id'], epoch=job['epoch'],
                          step=job['step'], scope=job['scope'], nonce=nonce, expires=end)
            launch(queue, job['owner'], dict(
                task_id=job['id'], request_key=key, preparation_id=prep['preparation_id'],
                digest=prep['digest'], permit=permit), credential)
        except Denied:
            continue
        finally:
            if prep and prep['state'] == 'prepared':
                with queue.tx():
                    queue.db.execute('DELETE FROM preparations WHERE id=? AND used=0',
                                     (prep['preparation_id'],))


def start(credential):
    def loop():
        while True:
            queue = None
            try:
                queue = Tasks()
                tick(queue, credential)
                admit_internal(queue)
            except Exception as error:
                logging.warning('Delegated scheduler tick: %s', type(error).__name__)
            finally:
                if queue is not None:
                    queue.db.close()
            time.sleep(0.5)
    threading.Thread(target=loop, name='yuexi-delegated', daemon=True).start()

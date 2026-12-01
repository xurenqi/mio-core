"""Read-only lookup for a signed, owner-bound chat submission."""
import re
from queue_guard import Denied


def lookup(queue, owner, epoch, request_key, payload_digest):
    if not isinstance(request_key, str) or not re.fullmatch(r'chat-[a-f0-9]{56}', request_key):
        raise Denied('invalid chat request key')
    if not isinstance(payload_digest, str) or not re.fullmatch(r'[a-f0-9]{64}', payload_digest):
        raise Denied('invalid chat digest')
    queue.auth(owner, 'read', epoch)
    job = queue.one('SELECT * FROM jobs WHERE owner=? AND request=?', owner, request_key)
    if not job:
        return {'state': 'not_found'}
    if job['digest'] != payload_digest:
        return {'state': 'request_key_conflict'}
    if job['epoch'] != epoch:
        return {'state': 'authorization_required'}
    queue.auth(owner, job['scope'], epoch)
    if not job['question'].startswith('[REME_CHAT_V1]\n'):
        raise Denied('chat only')
    task_id = job['id']
    if not queue.one('SELECT job FROM task_data WHERE job=?', task_id):
        return {'state': 'uncertain', 'task_id': task_id, 'phase_detail': 'task_initialization'}
    data = queue.data(task_id)
    if job['state'] == 'done' and data.get('chat'):
        return queue.report(owner, task_id)
    untouched = (job['state'] == 'queued' and job['step'] == 0 and not job['attempt']
                 and not job['receipt'] and not data.get('model_attempts')
                 and not data.get('calls') and not data.get('effects')
                 and data.get('kind') == 'model'
                 and not queue.one('SELECT 1 FROM permits WHERE job=? LIMIT 1', task_id)
                 and not queue.one('SELECT 1 FROM preparations WHERE job=? AND used<>0 LIMIT 1', task_id))
    return {'state': 'unstarted' if untouched else 'uncertain', 'task_id': task_id,
            'step': job['step'], 'phase_detail': 'task_execution' if data.get('chat') else 'chat_admission'}

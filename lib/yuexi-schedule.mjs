import { callRemeTask } from './reme-task-client.mjs';
import { remeExchange } from './reme-transport.mjs';

const tick = '[YUEXI_SCHEDULE_TICK_V1]';
const events = '[YUEXI_SCHEDULE_EVENTS_V1]';
const clock = () => Date.now() / 1000;

export async function scheduleEvents({ db, owner, secret }) {
  const grant = await db.prepare(
    'SELECT enabled,limited,expires,revision FROM yuexi_grants WHERE owner=?',
  ).bind(owner).first();
  const now = clock();
  if (!grant || grant.enabled !== 1 || (grant.limited !== 0 && grant.expires <= now)) {
    return { state: 'authorization_required' };
  }
  return remeExchange({
    secret, owner, phase: 'submit',
    payload: { request_key: 'schedule-events-' + crypto.randomUUID(), question: events, scope: 'read' },
    grant: { active: true, epoch: grant.revision + 1, expires: Math.min(now + 5, grant.limited === 0 ? now + 5 : grant.expires) },
  });
}

export async function tickYuexiSchedule({ db, owner, secret }) {
  const bucket = Math.floor(clock() / 30);
  const key = 'schedule-tick-' + bucket;
  try {
    await db.prepare("DELETE FROM reme_tasks WHERE owner=? AND question=? AND job_id IS NULL AND state IN ('no_due','capacity','blocked') AND request_key<?")
      .bind(owner, tick, 'schedule-tick-' + (bucket - 2)).run();
    const call = (name, args) => callRemeTask({ db, owner, secret, name, args, enabled: true, internalChat: true });
    const submitted = await call('yuexi_task_submit', { request_key: key, task: tick, scope: 'write' });
    if (!submitted.task_id) return submitted;
    const args = { task_id: submitted.task_id };
    const task = await call('yuexi_task_status', args);
    if (task.state !== 'queued') return task;
    return call('yuexi_task_run', { ...args, request_key: 'schedule-run-' + task.task_id + '-' + task.step });
  } catch (error) {
    console.warn('Yuexi schedule tick failed', error instanceof Error ? error.message : 'Error');
    return { state: 'unavailable' };
  }
}

import { tickYuexiSchedule } from './yuexi-schedule.mjs';
import { callRemeTask } from './reme-task-client.mjs';
import { verify, sign, uuid } from './control-protocol.mjs';

// Transport heartbeat only. Owner authority is always re-read by the runner.
export async function idleClockRequest(secret, raw, signature, now=Date.now()/1000) {
  if (typeof raw !== 'string' || raw.length > 512 ||
      !await verify(secret, 'mio-yuexi-idle-clock-v1\n'+raw, signature)) return null;
  let body;
  try { body=JSON.parse(raw); } catch { return null; }
  if (!body || Object.keys(body).sort().join(',')!=='nonce,protocol,timestamp' ||
      body.protocol!=='yuexi-idle-clock-v1' || !uuid.test(body.nonce) ||
      !Number.isInteger(body.timestamp) || Math.abs(now-body.timestamp)>5) return null;
  const reply=JSON.stringify({accepted:true,nonce:body.nonce});
  return {reply,signature:await sign(secret,'mio-yuexi-idle-clock-reply-v1\n'+reply)};
}

const question = '[YUEXI_IDLE_COGNITION_V1]';
let lastMinute = -1;

export async function tickIdleCognition(db, secret) {
  const now = Date.now() / 1000;
  const minute = Math.floor(now / 60);
  if (lastMinute === minute) return;
  lastMinute = minute;

  try {
    const key = 'idle-cognition-' + minute;
    await db.prepare("DELETE FROM reme_tasks WHERE question=? AND state='disabled' AND request_key<?")
      .bind(question, key).run();
    const { results } = await db.prepare(
      'SELECT owner FROM yuexi_grants WHERE enabled=1 AND (limited=0 OR expires>?) ORDER BY owner LIMIT 8',
    ).bind(now).all();

    for (const { owner } of results) {
      await tickYuexiSchedule({ db, owner, secret });
      const activeChat = await db.prepare(
        "SELECT 1 FROM yuexi_chat_runs WHERE owner=? AND state='running' AND created>?",
      ).bind(owner, now - 60).first();
      if (activeChat) continue;
      const call = (name, args) => callRemeTask({ db, owner, secret, name, args, enabled: true, internalChat: true });
      const task = await call('yuexi_task_submit', { request_key: key, task: question, scope: 'read' });
      if (task.state === 'queued' && task.task_id) {
        await call('yuexi_task_run', { request_key: key + '-run', task_id: task.task_id });
      }
    }
  } catch (error) {
    console.error('Idle cognition tick failed', error instanceof Error ? error.name : 'Error');
  }
}

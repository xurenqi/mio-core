# Yuexi / ReMe signed durable task adapter

This is a synthetic-only integration of the Sites v31 private signed transport
with `/home/ubuntu/reme-pilot.UMyR14/durable-queue.pSbVAf`. The original Queue
source is pinned byte-for-byte in `manifest.json`. Production memory is not enabled.

## Protocol and authorization

`yuexi_task_submit` persists an owner-scoped task; `yuexi_task_status` observes it;
`yuexi_task_run` authorizes exactly one model or tool action through prepare/commit;
`yuexi_task_cancel` stops future actions. Submission alone does not authorize an
unbounded background loop. A host must issue a fresh run request for each queued
stage. Each request key is stable across retries and unique for a new operation.
Reusing a key with different input is rejected. Status never calls the model.

Sites derives the owner and grant from its authenticated actor and authoritative
D1 row. Signed execution permits bind owner, task, authorization epoch, stage,
scope, nonce and expiry (at most five seconds). The D1 consumption CAS precedes
commit. Tencent accepts only signed packets over the existing private channel;
no reverse connection to Sites is required. Its grant mirror is not authority.

The existing authorization page retains timed and permanent modes, independent
revocation and preference persistence. Grant changes create a durable invalidation
outbox. Revocation stops new permits immediately; failed delivery cannot extend
an existing five-second lease. Old tasks cannot resume after reauthorization.
An already sent model request cannot be withdrawn from the provider; its result
cannot authorize subsequent tools. A filesystem effect already admitted before
revocation is not retroactively undone. Do not claim global atomic revocation
across the network.

## Execution and recovery

The root-owned modules run under the existing service user and sandbox, with one
additional writable synthetic state directory `/var/lib/mio-yuexi-reme`. ReMe
tools use a scrubbed STDIO subprocess, digest-only guarded paths, revision checks,
private history and an owner-specific workspace. Read scope exposes no writes.
There are at most two active actions, one model call, 24 actions per task, and
bounded task/prompt/data sizes. Existing core transport timeout remains 12 seconds.

The original SQLite WAL queue serializes local authorization and commit. An
interrupted running action becomes `uncertain` after recovery and is never blindly
replayed. This avoids duplicate dispatch, not arbitrary external-side-effect
rollback. Keep the database and receipts when disabling or rolling back.

The feature requires BOTH Sites `MIO_REME_TASKS=synthetic-v1` and the root-controlled
`/opt/mio-yuexi/reme/enabled` file containing `synthetic`. Both are disabled after
acceptance. `deploy.py` has hash-checked install, enable, disable and rollback
operations; rollback verifies live and backup hashes before replacing sources.
The isolated authorization acceptance helper is also disabled with the Sites flag.

## Acceptance on 2026-11-26

- 79 control-center tests, TypeScript check and production build passed. Six
  Tencent queue/executor tests passed, including a real child-process crash after
  a synthetic filesystem effect: recovery retained `uncertain` without replay.
- Real signed read task `ea2ca8219e79479096962c1f2071cde9` used native ReMe search,
  answered 青石4821, and left both files/history unchanged. Replayed run requests
  did not increase its two model calls. Same submission key/different text failed.
- Real write task `92d77fe88cd24bd38bfe0f1112c5d7c9` selected search, memory_fetch,
  memory_update and completed with four model calls. Disk audit confirmed exactly
  two memory documents, lighthouse changed once to 蓝晶5826, one old-version
  snapshot, and bookshelf SHA256 unchanged. New lighthouse SHA256:
  `7648d083d14807233b7ee48095a1cdc76b7c40d5141d4b917f597e905a46e060`.
- Real authoritative Sites revoke and expire tests rejected execution and restored
  the exact original absolute deadline/preferences without extending them. The
  restoration uses CAS and cannot overwrite a concurrent user change.
- Task `276fbf2079034110bbd80fe8fe213d03` received a running acknowledgement,
  then actual revocation cancelled it with no tool calls/effects. A fresh permit
  after reauthorization still rejected that old task. Explicit cancellation of
  `d43790ab74444413b22547af6312e7e4` retained zero model calls.
- One cold submit returned a transport error near 12 seconds; retrying its same
  inner request key recovered the same queued task. This is not a latency SLA.

Only synthetic read/update combinations were tested end to end with the live
model. Create/delete/restore, mixed retrieval quality, peak load and production
memory migration are not certified by this acceptance. No MemOperator is used.

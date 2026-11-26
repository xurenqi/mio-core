# Ordinary chat with optional formal read-only ReMe

`yuexi_chat` remains the user entry. Sites internally submits an owner-bound read
task and orchestrates the existing signed prepare/commit stages. Users do not
submit or advance tasks themselves. `MIO_REME_CHAT=readonly-v1` plus the existing
formal-read-only task flag enables it; removing the chat flag restores v35 chat.

The original Tencent `agent.admit` journal supplies recent conversation (up to
four rounds within one hour), admission, conversation lock, conflicts and clear.
This adapter budgets the transferred history to 1,600 characters; old JSON replies
are decoded before inclusion. Completed replies sync back into that same journal.
Formal memory documents are never used to persist chat messages.

The first model call chooses either a natural answer or one read-only tool. Only
search and fetch are offered. At most two tools and three model calls per turn;
after two tools the final model call cannot request another tool. Evidence must
support the requested attribute/date/negation; absent or conflicting evidence is
reported, not resolved by E5 score. Greetings, arithmetic and available recent
context need not search. No separate classifier call is added. Each actual action
still needs the existing maximum-five-second permission and current Sites grant.

Sites imposes a 25-second orchestration budget, cancelling remaining work when
exceeded. Original eight-second model and twelve-second bridge limits remain.
Budget/transport/model-contract failures return a stopped/uncertain result, never
an invented answer or an unbounded background loop. A duplicate caller only reads
the saved result or observes status, and cannot become a second runner. Each stage
uses a stable request key. A loaded resident is not an execution authorization.

The old pilot's 512-task capacity is not applied as a new chat quota. Request
tombstones and receipts remain durable. Existing retention behavior and formal
memory read-only permissions are retained; no legacy SQL migration, formal writes,
MemOperator or external web tools are added.

Delta checks are in `tests/reme-chat.test.mjs`: optional no-search reply/replay,
revocation between phases and duplicate-runner prevention. Historical lower-level
benchmarks are not rerun. Live acceptance uses ordinary yuexi_chat across multiple
turns and records model/tool counts and elapsed time, plus final file hash audit.

Backend rollback source is `/opt/mio-yuexi/chat-backup-20261126`. Remove the Sites
chat flag before restoring those four files and restarting core/bridge. Preserve
all ledgers, uncertainty tombstones and source/config backups. A completion saved
in the task queue but interrupted before journal sync is reconciled on status;
unknown model/tool execution is never replayed to repair it.

# Native AgentScope context integration on Sites v37

`context_adapter.py` is reused unchanged from the accepted Tencent candidate;
SHA256 `4a6f5076641f2ad8d0a41ec5b0e4e7935653e5b76fca07c86ef4f7a7c8039eda`.
It calls AgentScope AgentState/ContextConfig/compress_context and validates retained
message identities. This change does not replace the agent framework, transport,
JSON protocol, ReMe engine or formal read-only memory.

Immutable core instructions and identity are separate root-owned text files.
Context uses a new private SQLite WAL store for full decoded raw requests/replies,
session generations, immutable summary snapshots, covered source IDs, source hashes
and parent summary links. Remaining legacy text is preserved during deployment;
already erased legacy text cannot be recovered. The old 240-character/1600-character
clipping and one-hour/24-hour destructive cleanup no longer precede summarization.
Failed requests retain their raw user text. Pending/failed turns are not presented
as completed history. Clear starts a new generation; archived originals and old
summaries remain private and cannot reappear in the active conversation.

Only reaching the dynamic budget stages compression. A new signed, owner/task/
stage-bound permit starts that action; generation/revision CAS and task/grant checks
guard the derived summary commit. A revoked/cancelled action cannot publish a
summary. AgentScope's internal second attempt is blocked by the unchanged single-
call adapter; HTTP provider transport also makes exactly one request without SDK
retries. Failure never overwrites the old summary or deletes originals.

The default compactor reuses existing DeepSeek credentials inside the core, with
its original eight-second API deadline. An optional GLM summary provider is disabled
until configured. It uses a fixed official HTTPS endpoint, no tools or arbitrary
URLs, one bounded HTTP request and structured schema validation. Keys are stored
in a 0600 file beneath the private service state directory, never returned in
settings/read receipts. `/yuexi/context` uses the existing owner identity, active
independent grant, same-origin POST checks, CSP and signed private channel. It is
a configuration form, not a Token/cost dashboard.

AgentScope and the local tiktoken counter stay in the existing ReMe interpreter;
the core uses `summary_core.py` with standard-library imports only. Public tokenizer
assets are staged before startup so requests do not download dependencies. The
local cl100k counter estimates context budget and is not a claim about provider
billing token counts. Normal interfaces keep their prior bounds; reserved internal
planning/summary messages have bounded larger context envelopes.

Normal chat retains at most three dialogue model calls/two read tools. A threshold
turn may add one summary call; short turns add none. The existing 25-second
orchestration budget, short execution leases, model/bridge deadlines and dedup
remain. A context too large for the bounded native summary window stops safely
with originals retained rather than silently slicing them.

Deployment backup: `/opt/mio-yuexi/context-backup-20261126` contains source and
consistent pre-change task databases. Roll back source only after stopping the
bridge socket/service, preserve context.sqlite, summaries, raw records and receipt
tombstones. Do not restore an old database over newly saved history. Existing
formal memory remains root-owned read-only and is not a chat-history store.

The provider accepts the installed AgentScope JSON-Schema dictionary contract
(and Pydantic classes), with required-field/type validation. Safe diagnostics record
only stage, message types and error class, never text or credentials.

Only new storage/CAS/clear/isolation delta tests are in test_integration_store.py;
the accepted six compression-engine tests are not repeated. Live acceptance on 2026-11-27 verified below-budget chat, actual DeepSeek-backed
native compression and exact-code recall, two source hashes recomputed from raw
inputs, cross-session isolation, clear generations with old originals retained,
GLM default-off/no-key rejection and the unchanged formal memory hash. The long
716/822-character user records remain complete. Failed attempts also remain.
A successful threshold turn used one summary plus one dialogue call (~12.2 s);
a standard-budget short turn used one dialogue call and zero summary calls (~6 s).
Final budget is restored to 2048; GLM is unconfigured and disabled. Its real API
and summary quality remain unverified until a key is explicitly configured.

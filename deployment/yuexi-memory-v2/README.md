# Yuexi V2 Sites integration candidate — 2026-11-26

Status: default-off integration candidate. **Not ready for live memory rollout.**
No MemOperator, production-memory migration, service modification, grant
activation, or Tencent management/approval change was performed.

## Reviewed inputs

- Memory Core PR #67, commit `f29f745cedd527598f7c5500c93391d0eb56b1f9`.
- `docs/integration-v2.md`, Sites control-plane handoff.
- Original control-center Site v27, source
  `0542c128245bd348067c0cb7cf9e929e4c096330`.
- Live Tencent agent.py/service.py inspected read-only. agent.handle verifies
  the original envelope and performs admission/replay checks before calling
  `caller('tools/call', {'name':'yuexi_analyze','arguments':{'prompt':prompt}}, ...)`.

## Implemented boundary

The existing Sites actor still derives the principal. Existing signed forwarding
and the complete user-facing request schema are retained. There is no model
owner/scope or authorization-result argument.

Migration 0008 adds an independent request registration table and an internal
grant revision. Authorize/revoke/zero-duration changes invalidate old request
registrations; saving nonzero preferences does not. Timed and long-term grant
semantics, preference defaults and existing independent revoke UI are preserved.

`MIO_YUEXI_MEMORY_PILOT=synthetic-v1` is the only activation value. It is absent
in runtime configuration revision 9. Only conversation
`memory_v2_synthetic_20261126` registers chat requests even with that flag set.
Other conversations, status and clear keep the existing path.

`/api/yuexi/dispatch` rejects all callbacks while the flag is off. When on,
it authenticates domain-separated HMAC and exact fields. A callback binds owner,
request key, exact envelope hash, existing forwarding nonce, phase, timestamp
and a new challenge. It queries the authoritative grant on every context check.
An atomic SQL UPDATE authorizes and consumes dispatch once, against the current
grant revision, expiry and enabled state. Replies are signed and challenge-bound.
Requests and decisions carry no memory text. Existing platform private access
remains required in addition to HMAC; no public listener or audience change.

`fresh_context.py` wraps the existing generation caller after admission. It
uses PR #67's actual YuexiContextBridge and fixed Yuexi/private MemoryReader.
The adapter's 4000-byte memory/12000-byte total prompt and existing 256-token
E5 query limit remain in effect. Original dialogue is preserved. Memory-read
failure uses the existing prompt only after fresh dispatch authorization;
authorization or callback transport failure never invokes generation.
Optional signed `memory_status` receipts are validated by the existing client.

The service has **not yet been wired to this wrapper**. The wrapper must receive
the existing authenticated raw bytes/nonce and protected runtime credentials;
never pass them through model arguments. It must wrap the existing caller
without replacing handle's signature checks, admission, deduplication or task DB.
Persist receipt semantics for replay must be explicitly tested during service wiring.

## Actual verification

- 61 control-center Node tests passed, including four new real-SQL/signature
  tests for exact identity/hash, one-time dispatch, revocation, expiration,
  revoke/regrant, saved preferences and forwarding compatibility.
- TypeScript check and production build passed. UI unchanged; no browser
  logged-in grant acceptance claimed.
- Five Python tests passed locally against the exact PR's real MemoryReader,
  FactStore, ContextStore and YuexiContextBridge, with synthetic embedder and
  signed callback-transport fixture. No live authorization or model claim.
- Same five tests passed on Tencent: job
  `e098fe00-2ef0-4169-b479-347383688c9e` (0.127s).
- Isolated adapter staged at
  `/home/ubuntu/memory-v2-sites-pilot-20261126/fresh_context.py`, job
  `1b1fbb4a-1f70-4a45-900a-59c597886a5b`.
- Current service still runs `/usr/bin/python3 /opt/mio-yuexi/service.py` as
  ubuntu. System Python lacks onnxruntime, numpy and memory_core, job
  `625732a0-7a92-407d-b926-8fd215fe12e0`. Existing isolated E5 venv is at
  `/home/ubuntu/yuexi-embedding-pilot.tCM0C7/venv`.

## Blocking gates / continuation

1. Verify protected machine access from Tencent to this private Sites callback.
   No machine credential values have been copied into source, docs or commands.
   Provision/reuse supported service access through a protected channel; do not
   open the Site, weaken identity, or reuse management authorization as a grant.
2. Prepare a reviewed service hook and isolated compatible runtime using verified
   E5 assets. Bind one synthetic-only read-only catalog; no production store
   permissions. Preserve the original service/socket and transport limits.
3. Verify an actual question-only dedicated yuexi_chat request, with a new
   conversation and no answer in its prompt. Require actual response and signed
   included/empty/unavailable receipt. Verify identity, replay, revoked/expired
   grants (including live UI), stale index, byte/token budget and network failure.
4. Define revocation linearization precisely. A consumed callback authorizes one
   dispatch but is not an atomic transaction with the subsequent external model
   call. A revoke after permit consumption can race that call. Do not claim
   stronger cancellation or enable production until this boundary is accepted
   and verified. A stale signed envelope alone never establishes fresh authority.
5. Keep the pilot off after tests; actual memory migration and production
   activation require the separate approval specified in the upstream handoff.

## Rollback

Leave/remove the pilot activation variable first; verify callback rejection and
normal chat. No current Tencent service rollback is needed because it was not
modified. Before later service wiring, save byte-verified service/unit backups
and test restoration. Sites v27 is the prior source baseline. Migration 0008 is
additive; old code can ignore the extra table/column. Do not drop data or alter
other approval tables as part of rollback.

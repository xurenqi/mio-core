# Yuexi V2 two-phase synthetic acceptance — 2026-11-26

Question-only acceptance passed using the actual dedicated chat tool, existing
private signed transport, authoritative Sites grant, real E5 retrieval and Yuexi
generation. **Synthetic acceptance only; no production-memory rollout.**

## Protocol and boundaries

Sites binds the authenticated actor, original request/hash, key, conversation,
nonce and grant revision. Only chat in `memory_v2_synthetic_20261126` can use
the protocol, and only with MIO_YUEXI_MEMORY_PILOT=synthetic-v2.
Other chat/status/clear retain their existing path.

Prepare is purpose-signed over the existing `https://control.clemio.top/yuexi`
route. The bridge verifies signature/schema/deadline/binding, reuses original
agent validated/admit, then uses YuexiContextBridge and a fixed Yuexi/private
MemoryReader. DispatchLedger stores the bounded prepared prompt briefly and
returns only an opaque ID, digest, expiry and status. Prepare never generates.

Sites verifies that response and consumes the existing v28 one-time permit
using a current-grant SQL CAS. Revoked, expired or changed grants cannot commit.
The signed commit binds the exact preparation, grant and request, with a deadline
within five seconds and before grant expiry. DispatchLedger commits its one-time
transition before releasing the prompt to existing agent.core_call/yuexi_analyze.
The final answer and memory_status persist. Ambiguous completion permits only
receipt queries; never blindly resend commit or use another identity.

There is no Tencent-to-Sites call, new listener/credential, browser credential
reuse or change to management approvals. The reverse-callback v28 candidate is
unused. Limits: 8192-byte wire request, 16000-byte signed reply, original
12-second/32768-byte core call, 4000-byte memory, 12000-byte prepared prompt,
128 synthetic journal rows and maximum 30-second preparation TTL. Original
dialogue is not silently truncated; an oversized prepared prompt fails closed.
Retrieved text remains untrusted reference data. Echo checks retain the original
credential-output guard without reading credential values into this workspace.

Revocation linearizes at Sites permit consumption. A revoke before that point
denies commit. An already admitted in-flight request may race a later revoke;
the database transaction and model network send are not atomic. No stronger
cancellation guarantee or production approval is claimed.

## Source and deployment

- Core PR #67: 0192c324f8fd4c9ebb549e98fb9f658a45ef499b. core-manifest.json
  verifies seven reused modules before installing a root-owned minimal snapshot.
- Sites pilot v29: c36daed340785c076afbfa52b512fa020958e96f; deployment
  appgdep_6b07ee47a5c88191b5f802bc969aa089 succeeded at environment revision 10.
  Subsequent source preserves echo checks and byte/string signing compatibility.
- Existing agent.py unchanged: SHA-256
  fa6aef18493a3e6752ebb90697db5d3e6e43599349adcb9a5bd77d5ebdd22cf3.
- service.py changes only the handler import. Original SHA-256
  5bfcdca4a0179e3fb542e083bb612476791a172cbb87793a2221adbaa3b3fc2b;
  installed f251ed82179ff89443463244dc5c72c5823e74ebc47562c6ebcd727ae670509b.
- Verified existing E5 venv reused; ProtectSystem=strict, ProtectHome=read-only
  and NoNewPrivileges=yes retained. The dedicated drop-in adds write access only
  to /var/lib/mio-yuexi-v2-pilot. No production memory path is granted.

## Test evidence

69 Node tests passed (61 prior plus eight new cases), TypeScript and build passed.
Real SQLite tests cover revoke/expiry/regrant between phases, wrong owner,
concurrent calls, response loss/receipt reconciliation, signature corruption,
expiration and persistent replay. These grant mutations use isolated databases,
not the user's live authorization.

Final isolated regressions additionally enforce the grant expiry inside the
permit-consumption SQL even when an earlier grant read is stale, and reconcile
orphaned preparations read-only after a crash instead of reporting running forever.

Seven Tencent tests passed with actual pinned E5, real V2 modules and original
admission, with a generation fixture: job 87efb557-59e9-4505-9458-4fff7031e132,
2.003 seconds. Covers signatures, owner/body/revision/nonce, expiry, replay,
uncertainty, stale index, empty catalog, byte-key compatibility and echo guard.
These are distinct from live model acceptance below.

Actual dedicated yuexi_chat request v2-two-phase-live-question-20261126-001:
question `霜桥的代号是什么？只回复代号；没有相关记忆就说不知道。` contained no answer.
Returned done, `{"analysis": "青瓷9064", "finish_reason": "stop"}`,
memory_status=included, measured tool wall time 5214ms. Identical retry returned
the same receipt. Changed text under the same key returned request_key_conflict.
Journal evidence found one done row for that test, removed prepared prompt,
no other-scope code and unchanged synthetic database (job
94b9a367-a47a-4137-928c-1e6fd439da32).

An unrelated fictional question returned 不知道 with memory_status=included:
this is NOT an empty-retrieval pass. E5 still retrieved an unrelated record;
relevance tuning remains a production-quality concern.

A true-empty test temporarily selected an empty indexed synthetic catalog.
Request v2-two-phase-live-emptycatalog-20261126-001 asked
`虚构星球“纸鲸七号”的地表重力是多少？没有相关记忆就只回复不知道。`
and returned done, `{"analysis": "不知道", "finish_reason": "stop"}`,
memory_status=empty. The original fixture was restored byte-for-byte in job
78db4ee9-f84f-45ea-84d4-173468f58b26. Fixture SHA-256:
5c139c18a443a0a240a6ddf833c53e5b40dc9c0d03cee46a99ca28e038991bbf.

## Final disable and remaining work

After tests, Tencent disable sets its pilot flag to disabled and restarts;
Sites removes MIO_YUEXI_MEMORY_PILOT (configuration revision 11) and deploys
the final default-off version. Verify both controls and normal status before
reporting completion. MemOperator remains off; no real memory was migrated.

The user's live grant/preferences were preserved. Live revoke/regrant/expiry UI
checks, full core repository regression, rollback rehearsal, retrieval-quality
acceptance and explicit production approval remain separate gates.

Original service backup: /opt/mio-yuexi/v2-backup-20261126 (root-only).
deploy_two_phase.py rollback verifies hashes, restores service.py and removes
only its own drop-in. Rollback is prepared, not rehearsed. Do not delete journal
tombstones to defeat replay or drop other authorization data.

The first install stopped before service switching because the executor's 0077
umask made new code directories inaccessible to ubuntu. Explicit 0755 directories
and 0644 modules fixed it; successful install job
60cb534c-a2e2-458f-ac1e-e33944e1de18. An oversized test-file command was rejected
before execution and replaced by a focused edit within the unchanged limits.
No task/file cap or security policy was changed.

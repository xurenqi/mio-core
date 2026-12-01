# Mio Core and Yuexi source synchronization

The import branches preserve the original commits from the two Sites repositories. Keep the two histories independent. Compare Tencent production source in a separate branch before integrating changes. The Tencent manifest records file hashes only.

Use a separate feature branch per task and contributor, for example `feature/codex/admin-schema` or `feature/deepseek/l4-index`. Give each contributor access only to the source and synthetic test fixtures. Keep deployment permission separate.

1. Fetch the source into an import branch. Inspect ref tips and ancestry. Never force an import or delete another platform's refs.
2. Audit the entire imported Git history for sensitive data before publishing it, including blobs no longer present at HEAD. For Tencent, stage explicitly reviewed source files outside the service directory. Never stage live configuration, credentials, memory, databases, logs or backup directories. Quarantine any sensitive history pending review.
3. Run `tools/source-sync/check.sh REPOSITORY BASE CANDIDATE` to check the Git objects, whitespace and merge conflicts. Run the affected project's tests and build independently using synthetic data.
4. Review the candidate in the private source repository and record the tested SHA. Synchronizing Git refs does not initiate deployment.
5. For an approved release, build from the reviewed SHA. Publish to the existing Sites project or deploy to a versioned Tencent release using its existing authorized deployment procedure. Record deployed version, artifact hash, previous release and verification receipt.
6. Roll back by redeploying the previous known-good Sites version or restoring the previous Tencent release. Keep the rejected source commit and fix it in a separate branch. Do not reset shared history or restore production data as part of a source rollback.

## Yuexi memory assembly and checks

Use GitHub as the source of record. For a candidate commit, run
`PYTHON_BIN=/path/to/venv/bin/python tools/source-sync/check-yuexi-memory.sh <commit>`.
The command checks the Tencent manifest and uses one contract test against both
the historical Sites Python source and the Tencent assembly. It makes no model
requests and uses temporary SQLite databases. It stages no formal writes.

| Boundary | Source and role |
| --- | --- |
| Shared organizer | The Python planning, evidence, queue and guarded-commit contracts in `deployment/yuexi-production-20261128/`, assembled with the pinned Tencent overrides. Put new organizer changes through the shared contract tests. |
| Tencent runtime | `deployment/tencent-yuexi-20261201/reme/` plus the snapshot service entry point hold the recorded deployment differences. Preserve this historical capture. Introduce further overrides as reviewed changes with commit and file fingerprints. |
| Sites runtime | The Mio Core Worker exposes the UI and control transport. The independently versioned Yuexi Core Worker exposes the MCP bridge. Keep platform adapters at the transport boundary. |
| Production configuration | Service identity, credentials, database, model settings and memory remain in their respective runtime environments. |

For synchronization, fetch reviewed GitHub refs into a downstream release
checkout and prepare the artifact from the exact reviewed commit. Record source
commit, artifact digest and upstream ref at the deployment boundary. Compare
the live source manifest before accepting a server-only change. Capture a
divergence on a new private snapshot branch before merging it. Publish only
through the platform's separate approval process.

The old Sites test stub marked a proposal complete without its path or body.
The current Tencent chat entry acknowledges a request and finishes the chat;
legacy queued planning still pairs a tool response. Test those contracts
separately while keeping the real proposal staging and authorization checks.

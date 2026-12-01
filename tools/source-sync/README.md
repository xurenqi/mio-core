# Mio Core and Yuexi source synchronization

The import branches preserve the original commits from the two Sites repositories. Keep the two histories independent. Compare Tencent production source in a separate branch before integrating changes. The Tencent manifest records file hashes only.

Use a separate feature branch per task and contributor, for example `feature/codex/admin-schema` or `feature/deepseek/l4-index`. Give each contributor access only to the source and synthetic test fixtures. Keep deployment permission separate.

1. Fetch the source into an import branch. Inspect ref tips and ancestry. Never force an import or delete another platform's refs.
2. Audit the entire imported Git history for sensitive data before publishing it, including blobs no longer present at HEAD. For Tencent, stage explicitly reviewed source files outside the service directory. Never stage live configuration, credentials, memory, databases, logs or backup directories. Quarantine any sensitive history pending review.
3. Run `tools/source-sync/check.sh REPOSITORY BASE CANDIDATE` to check the Git objects, whitespace and merge conflicts. Run the affected project's tests and build independently using synthetic data.
4. Review the candidate in the private source repository and record the tested SHA. Synchronizing Git refs does not initiate deployment.
5. For an approved release, build from the reviewed SHA. Publish to the existing Sites project or deploy to a versioned Tencent release using its existing authorized deployment procedure. Record deployed version, artifact hash, previous release and verification receipt.
6. Roll back by redeploying the previous known-good Sites version or restoring the previous Tencent release. Keep the rejected source commit and fix it in a separate branch. Do not reset shared history or restore production data as part of a source rollback.

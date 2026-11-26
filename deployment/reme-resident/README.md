# Accepted resident candidate deployment

Source: `/home/ubuntu/reme-pilot.UMyR14/v33-resident-deploy-candidate.CZMk3L`.
Do not rerun its historical benchmark suite. `install_resident.py` verifies the
accepted hashes, backs up v33, selects the existing ReMe interpreter (the old
bridge interpreter lacked MCP), and registers a fixed synthetic owner. Search
is resident; mutation tools retain separate guarded processes and five-second
permits. No new authorization source or listening port is added. A missing or
poisoned resident fails closed. systemd KillMode=control-group reaps children.

`fix_integration.py` records two actual model-integration fixes: history's
authoritative missing revision may authorize restore of a deleted file; model
output has a bounded 768-token budget with safe completion metadata. Original
eight-second provider and twelve-second bridge timeouts remain. Read tasks are
limited to two searches. Evidence instructions require attribute/date/negation
and conflict checks; similarity is never a proof of truth. This is a small live
acceptance set, not a statistical correctness guarantee.

Live signed acceptance: search+fetch, create, update, trash, history+restore,
post-update/post-restore index freshness, deleted/no-answer with two searches,
conflicting sources, malicious document instructions, running revocation,
duplicate submission/run, and service restart. Two model-stage failures are
retained as uncertain tombstones; neither is automatically replayed. The signed
status transport now exposes those task errors instead of treating them as
transport failures. Only those integration differences were repaired and rerun.

`enable_formal.py` is only run after synthetic acceptance. It stops the service,
backs up SQLite consistently and the isolated workspace, cancels queued legacy
tasks, and selects a separate owner-bound formal directory. It imports only a
small, attributed non-sensitive project identity/authorization record from
Notion. Existing Memory Core SQLite collections are not bulk-exported, and no
synthetic fixtures are imported. Formal digest files are root-owned read-only;
the resident may write index metadata, while both Sites and Tencent reject write
task submission. Existing authorization mode, deadline and preferences persist.

`enable_core_readonly.py` extends the existing core planner mode check to the
formal read-only flag; all other API and authentication definitions are AST-equal.
The formal parent is root-owned 0711 for traversal, owner directory 0700, digest
0555, and documents root-owned 0444. These two launch differences were corrected
after live checks; failed tasks remain uncertain and are not resumed.

Sites flag: `synthetic-v1` for isolated acceptance, `readonly-v1` for formal reads,
absent for off. Backend flag: `synthetic`, `formal-readonly`, or `disabled`.
Each action still requires a fresh signed prepare/commit permit. A loaded model
or idle resident process is not permission to read or execute. Normal yuexi_chat
is separate; memory tasks use the dedicated task tools. No MemOperator, autonomous
network access, QQ integration or downloads are added.

Rollback: remove the Sites flag, set backend disabled, stop the service; restore
formal-launch source/config backup, then resident-backup v33 sources and remove
60-resident.conf if reverting the candidate. Keep task databases, receipts,
uncertain tombstones and data backups. Do not replay unknown writes.

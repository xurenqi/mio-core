# Yuexi production source snapshot

These files are the installed Tencent source as exported on 2026-11-28 from `/opt/mio-yuexi/reme`. The export job was `43e0e3f6-3356-4cd8-b3f1-99c31578ec43`. The compressed transfer SHA-256 was `85f5f1c892b578b9a8164acc8ce37208e66292756016639475379e4c271ecb9c`. Verify the extracted files with `sha256sum -c SHA256SUMS` in this directory.

This is the basis for subsequent changes to the listed modules. Historical deployment scripts elsewhere in the repository target earlier runtime versions. Before running one, check whether it replaces files from this snapshot. Keep the live server as the source of truth for modules outside this snapshot. The export excludes configuration, credentials, and all memory data.

## 2026-11-28: L4 and partial-pool preview synchronization

The 27 Python modules exported in jobs `60a81175-74f6-4795-9737-de05875fcf33` through `b24cf37e-c5f4-4a9d-a0f8-bc590ca48bbe` supersede their earlier snapshot versions. The decoded source-map SHA256 is `68cb8290c7081a750fd721ad0a08cd5ce18ee68e26452c60c59df2522fd5a8e0`. Individual hashes are in SHA256SUMS. Source only: no credentials, configuration values, identity texts, databases or memory records.

The new partial-pool planner is currently used **only by the independently authorized read preview**. It keeps entire volatile permission/tool-state documents intact, checks complete selected-source coverage, rejects newly introduced volatile state, omits volatile reference blocks, and exposes recency order rather than access timestamps to the model. Exact dates remain program-owned. Read receipts include bounded selected L3.2 sources for semantic review; rejected model output is not retained, and temporary L4 lookup data is cleared.

The ordinary organizer and formal-write path have not been switched. The subset-aware `memory_change_job.py` exists only in Tencent staging; the snapshot here contains the installed unchanged version. Formal semantic acceptance, overlapping execution, formal writes, recovery and final enablement remain pending. A `proposed` preview means program validation passed, not that semantic acceptance passed.

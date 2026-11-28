# Yuexi production source snapshot

These files are the installed Tencent source as exported on 2026-11-28 from `/opt/mio-yuexi/reme`. The export job was `43e0e3f6-3356-4cd8-b3f1-99c31578ec43`. The compressed transfer SHA-256 was `85f5f1c892b578b9a8164acc8ce37208e66292756016639475379e4c271ecb9c`. Verify the extracted files with `sha256sum -c SHA256SUMS` in this directory.

This is the basis for subsequent changes to the listed modules. Historical deployment scripts elsewhere in the repository target earlier runtime versions. Before running one, check whether it replaces files from this snapshot. Keep the live server as the source of truth for modules outside this snapshot. The export excludes configuration, credentials, and all memory data.

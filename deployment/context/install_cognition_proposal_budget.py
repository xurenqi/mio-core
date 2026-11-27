"""Allow the L2 replacement tool to describe a full bounded proposal."""

import subprocess
import sys

from install_auto_memory import APP, once
import install_memory_maintenance as release


def patches():
    planner = APP / "reme_planner.py"
    anchor = "    from time import monotonic\n"
    source = once(planner.read_text(), anchor, """    if any(tool["function"]["name"] == "mcp__yuexi__propose_cognition"
           for tool in request.get("tools", [])):
        request["max_tokens"] = max(request["max_tokens"], 1200)
""" + anchor)
    return {planner: source}


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "cognition-proposal-budget-backup"
    release.main()
    if "--check" not in sys.argv:
        subprocess.run(["systemctl", "restart", "yuexi-core.service"], check=True)

# Tencent ChatGPT connection

Updated: 2026-10-26 (Asia/Singapore).

Target: ubuntu@43.142.144.10, independent from singapore-cloud. Added tools are explicitly prefixed with tencent. Existing server tools, rules, queue and agent remain unchanged.

The Tencent agent makes outbound authenticated HTTPS polls every 5 seconds. No inbound management port is added. The Site remains owner-only. A separate TENCENT_CONTROL_SECRET authenticates requests and responses; request timestamps expire after 90 seconds. Agent credentials are stored only in root-owned /etc/tencent-chatgpt-agent.json (0600).

Only exact fixed read commands run without browser approval. All other commands, including root execution, need a Chinese impact description and the human owner's per-job approval at /tencent. Approval is bound to owner, job, payload hash, description and expiry, and cannot be reused. No temporary blanket grant applies. Agents and AI must not operate approval controls. User authorization remains required even when the gateway permits an operation.

Default execution is ubuntu; explicit root execution is available after owner approval. Commands run in bounded transient systemd units (90-second command target, 95-second unit runtime, 512 MiB and 64 tasks). The executor records a durable reservation before execution and does not repeat uncertain tasks. Results are bounded, common credential lines are redacted, and the job/result record is retained up to 7 days and cleaned during new requests. Never request secret or private-key contents. Arbitrary command side effects cannot be inferred from a zero exit status: verify each intended result.

Agent: /opt/tencent-chatgpt-agent/agent.py. State: /var/lib/tencent-chatgpt-agent. Service: tencent-chatgpt-agent.service. Stop/disable that service to disconnect Tencent without affecting Memory Core, Cloudflare Tunnel or the other server. The previous archived MCP gateway remains archived and is not restored.

Status snapshots are not live commands and become stale after 90 seconds. The phone must select the connected Mio Core control plugin; desktop availability alone is not proof that the phone has selected it. End-to-end mobile usage requires owner confirmation on the phone.

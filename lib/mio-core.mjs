export const SERVER_ID = "singapore-cloud";
export const MAX_BODY_BYTES = 16384;
export const SYSTEM_FIELDS = ["uptime_seconds", "cpu_count", "load_1m",
  "memory_total_bytes", "memory_available_bytes", "disk_total_bytes",
  "disk_used_bytes", "disk_free_bytes", "inode_used_percent"];
export const NETWORK_FIELDS = ["tcp_443_listening", "tcp_5353_loopback_listening",
  "udp_5353_loopback_listening", "default_route_present", "rx_bytes", "tx_bytes"];
const MODULE_FIELDS = ["id", "name", "service", "load_state", "active_state",
  "sub_state", "unit_file_state", "main_pid", "memory_current_bytes",
  "tasks_current", "cpu_usage_nsec"];
const MAINTENANCE_FIELDS = ["timezone", "cleanup_enabled", "cleanup_daily_at",
  "retention_days", "health_enabled", "health_interval_seconds", "last_health_at",
  "health_issues", "last_cleanup_at", "deleted_files", "deleted_bytes", "cleanup_errors"];
const HEALTH_ISSUES = ["proxy_not_running", "disk_space_low", "inodes_low", "health_check_failed"];

function exact(value, fields) {
  if (!value || typeof value !== "object" || Array.isArray(value)
    || Object.keys(value).length !== fields.length
    || Object.keys(value).some((key) => !fields.includes(key))) throw new Error("invalid_schema");
}
function number(value, max = 1e15) {
  if (value !== null && (typeof value !== "number" || !Number.isFinite(value)
    || value < 0 || value > max)) throw new Error("invalid_number");
}
function eventTime(value) {
  if (value !== null && (typeof value !== "string" || value.length > 40
    || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(value)
    || !Number.isFinite(Date.parse(value)))) throw new Error("invalid_maintenance_timestamp");
}
function validateMaintenance(value) {
  if (value === null) return;
  exact(value, MAINTENANCE_FIELDS);
  if (value.timezone !== "Asia/Singapore" || typeof value.cleanup_enabled !== "boolean"
    || typeof value.health_enabled !== "boolean"
    || typeof value.cleanup_daily_at !== "string" || !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value.cleanup_daily_at)
    || !Number.isInteger(value.retention_days) || value.retention_days < 7 || value.retention_days > 365
    || value.health_interval_seconds !== 300) throw new Error("invalid_maintenance_plan");
  eventTime(value.last_health_at);
  eventTime(value.last_cleanup_at);
  if (!Array.isArray(value.health_issues) || value.health_issues.length > HEALTH_ISSUES.length
    || new Set(value.health_issues).size !== value.health_issues.length
    || value.health_issues.some((issue) => !HEALTH_ISSUES.includes(issue))) throw new Error("invalid_health_issues");
  for (const field of ["deleted_files", "deleted_bytes", "cleanup_errors"])
    if (value[field] !== null && (!Number.isSafeInteger(value[field]) || value[field] < 0))
      throw new Error("invalid_maintenance_counter");
}
export function validateSnapshot(value, now = Date.now()) {
  exact(value, ["schema_version", "server_id", "collected_at", "system", "modules", "network", "maintenance"]);
  if (value.schema_version !== 1 || value.server_id !== SERVER_ID
    || typeof value.collected_at !== "string" || value.collected_at.length > 40
    || !Number.isFinite(Date.parse(value.collected_at))
    || Math.abs(now - Date.parse(value.collected_at)) > 300000) throw new Error("invalid_timestamp");
  const swapFields = ["swap_total_bytes", "swap_free_bytes"];
  const hasSwap = swapFields.some((field) => Object.hasOwn(value.system ?? {}, field));
  exact(value.system, hasSwap ? [...SYSTEM_FIELDS, ...swapFields] : SYSTEM_FIELDS);
  if (hasSwap) {
    for (const field of swapFields) number(value.system[field]);
    if (value.system.swap_total_bytes != null && value.system.swap_free_bytes != null
      && value.system.swap_free_bytes > value.system.swap_total_bytes) throw new Error("invalid_swap");
  }
  for (const field of SYSTEM_FIELDS) number(value.system[field]);
  number(value.system.inode_used_percent, 100);
  number(value.system.cpu_count, 4096);
  if (!Array.isArray(value.modules) || value.modules.length !== 1) throw new Error("invalid_modules");
  const module = value.modules[0];
  exact(module, MODULE_FIELDS);
  if (module.id !== "proxy-dns" || module.service !== "mio-proxy.service"
    || module.name !== "代理与 DNS") throw new Error("invalid_module");
  for (const field of ["load_state", "active_state", "sub_state", "unit_file_state"])
    if (module[field] !== null && (typeof module[field] !== "string"
      || !/^[a-z][a-z-]{0,30}$/.test(module[field]))) throw new Error("invalid_service_state");
  for (const field of ["main_pid", "memory_current_bytes", "tasks_current", "cpu_usage_nsec"])
    number(module[field]);
  exact(value.network, NETWORK_FIELDS);
  for (const field of NETWORK_FIELDS.slice(0, 4))
    if (value.network[field] !== null && typeof value.network[field] !== "boolean") throw new Error("invalid_probe");
  for (const field of NETWORK_FIELDS.slice(4)) number(value.network[field]);
  validateMaintenance(value.maintenance);
  return {...value, collected_at: new Date(value.collected_at).toISOString()};
}
export async function verifyUpload(secret, timestamp, signature, body, now = Date.now()) {
  if (typeof secret !== "string" || secret.length < 32 || !/^\d{10}$/.test(timestamp || "")
    || !/^[a-f0-9]{64}$/.test(signature || "")
    || Math.abs(now / 1000 - Number(timestamp)) > 300) return false;
  const encoder = new TextEncoder();
  const key = await crypto.subtle.importKey("raw", encoder.encode(secret),
    {name: "HMAC", hash: "SHA-256"}, false, ["verify"]);
  const bytes = Uint8Array.from(signature.match(/../g), (hex) => parseInt(hex, 16));
  return crypto.subtle.verify("HMAC", key, bytes, encoder.encode(timestamp + "\n" + body));
}
export function hasUserIdentity(headers) {
  return Boolean(headers.get("oai-authenticated-user-id") && headers.get("oai-authenticated-user-email"));
}
export function allowedOrigin(request) {
  const origin = request.headers.get("origin");
  return !origin || origin === new URL(request.url).origin
    || origin === "https://chatgpt.com" || origin === "https://chat.openai.com";
}
const annotations = {readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false};
const empty = {type: "object", properties: {}, additionalProperties: false};
export const MCP_TOOLS = [
  {name: "get_server_status", description: "查看 Mio Core 云服务器的只读资源、维护计划、最近健康检查和清理结果，含采集时间与是否过期。不是实时命令，不读取配置或凭据。", inputSchema: empty, annotations},
  {name: "list_modules", description: "列出已登记的平级业务模块及最近采集的状态。本阶段只有代理与 DNS。", inputSchema: empty, annotations},
  {name: "get_module_status", description: "查询指定白名单模块的运行状态和资源计量，不执行任何启停。", inputSchema: {type: "object", properties: {module_id: {type: "string", enum: ["proxy-dns"]}}, required: ["module_id"], additionalProperties: false}, annotations},
  {name: "network_diagnostics", description: "查看最近采集的443、DNS5353监听、默认路由和网卡计数。只读快照，不发送测试流量、不改网络配置。", inputSchema: empty, annotations},
];
export function validateToolArguments(name, args) {
  if (!MCP_TOOLS.some((tool) => tool.name === name)) throw new Error("unknown_tool");
  exact(args, name === "get_module_status" ? ["module_id"] : []);
  if (name === "get_module_status" && args.module_id !== "proxy-dns") throw new Error("unknown_module");
}
export function toolPayload(name, args, snapshot, now = Date.now()) {
  validateToolArguments(name, args);
  if (!snapshot) return {status: "awaiting_report", read_only: true, server_id: SERVER_ID,
    message: "尚未收到服务器上报，无法判断服务器是否正常。"};
  const age = Math.max(0, Math.floor((now - Date.parse(snapshot.collected_at)) / 1000));
  const frame = {server_id: SERVER_ID, read_only: true, collected_at: snapshot.collected_at,
    age_seconds: age, stale: age > 600, expected_report_interval_seconds: 300,
    status: age > 600 ? "stale_snapshot" : "recent_snapshot"};
  if (name === "get_server_status") return {...frame, system: snapshot.system, maintenance: snapshot.maintenance ?? null,
    module_summary: snapshot.modules.map(({id, active_state, sub_state}) => ({id, active_state, sub_state}))};
  if (name === "list_modules") return {...frame, modules: snapshot.modules.map(({id, name, service, active_state, sub_state}) => ({id, name, service, active_state, sub_state}))};
  if (name === "get_module_status") return {...frame, module: snapshot.modules[0]};
  return {...frame, diagnostics: snapshot.network,
    notes: ["监听状态不等于客户端端到端连通。", "没有执行外网请求、DNS查询或网络配置修改。"]};
}

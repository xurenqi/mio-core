import test from "node:test";
import assert from "node:assert/strict";
import {createHmac} from "node:crypto";
import {validateSnapshot, verifyUpload, hasUserIdentity, MCP_TOOLS,
  toolPayload, validateToolArguments, allowedOrigin} from "../lib/mio-core.mjs";

function fixture() {
  return {schema_version: 1, server_id: "singapore-cloud", collected_at: new Date().toISOString(),
    system: {uptime_seconds: 100, cpu_count: 2, load_1m: 0.1,
      memory_total_bytes: 1e9, memory_available_bytes: 8e8, disk_total_bytes: 3e10,
      disk_used_bytes: 3e9, disk_free_bytes: 2.5e10, inode_used_percent: 5},
    modules: [{id: "proxy-dns", name: "代理与 DNS", service: "mio-proxy.service",
      load_state: "loaded", active_state: "active", sub_state: "running", unit_file_state: "enabled",
      main_pid: 4974, memory_current_bytes: 1e7, tasks_current: 4, cpu_usage_nsec: 1e9}],
    network: {tcp_443_listening: true, tcp_5353_loopback_listening: true,
      udp_5353_loopback_listening: true, default_route_present: true, rx_bytes: 100, tx_bytes: 50},
    maintenance: {timezone: "Asia/Singapore", cleanup_enabled: true, cleanup_daily_at: "04:00",
      retention_days: 7, health_enabled: true, health_interval_seconds: 300,
      last_health_at: "2026-10-19T10:00:00+00:00", health_issues: [],
      last_cleanup_at: "2026-10-18T20:00:00Z", deleted_files: 0, deleted_bytes: 0, cleanup_errors: 0}};
}
test("safe schema accepted and timestamp normalized", () => {
  assert.equal(validateSnapshot(fixture()).server_id, "singapore-cloud");
});
test("unknown and sensitive fields rejected at every boundary", () => {
  for (const path of [[], ["system"], ["network"], ["modules", 0], ["maintenance"]]) {
    const value = fixture(); let target = value;
    for (const key of path) target = target[key];
    target.config = "private";
    assert.throws(() => validateSnapshot(value));
  }
});
test("maintenance plan is fixed, typed, and bounded", () => {
  for (const [field, value] of [["timezone", "UTC"], ["cleanup_enabled", 1], ["health_enabled", null],
    ["cleanup_daily_at", "24:00"], ["cleanup_daily_at", "4:00"], ["retention_days", 6],
    ["retention_days", 366], ["retention_days", 7.5], ["retention_days", true],
    ["health_interval_seconds", 301], ["health_interval_seconds", "300"]]) {
    const snapshot = fixture(); snapshot.maintenance[field] = value;
    assert.throws(() => validateSnapshot(snapshot), `${field}: ${value}`);
  }
  const missing = fixture(); delete missing.maintenance.last_cleanup_at;
  assert.throws(() => validateSnapshot(missing));
});
test("maintenance counters reject nonintegers, booleans and unsafe values", () => {
  for (const field of ["deleted_files", "deleted_bytes", "cleanup_errors"])
    for (const value of [-1, 0.5, true, "0", Infinity, NaN, Number.MAX_SAFE_INTEGER + 1]) {
      const snapshot = fixture(); snapshot.maintenance[field] = value;
      assert.throws(() => validateSnapshot(snapshot), `${field}: ${value}`);
    }
  const snapshot = fixture(); snapshot.maintenance.deleted_bytes = Number.MAX_SAFE_INTEGER;
  assert.equal(validateSnapshot(snapshot).maintenance.deleted_bytes, Number.MAX_SAFE_INTEGER);
});
test("maintenance history accepts timezone timestamps and fixed issue codes only", () => {
  for (const field of ["last_health_at", "last_cleanup_at"])
    for (const value of [0, "2026-10-19", "2026-10-19T10:00:00", "not-a-date", "2026-13-19T10:00:00Z"]) {
      const snapshot = fixture(); snapshot.maintenance[field] = value;
      assert.throws(() => validateSnapshot(snapshot));
    }
  for (const value of ["proxy_not_running", ["arbitrary_error"], ["disk_space_low", "disk_space_low"], ["cat /etc/shadow"]]) {
    const snapshot = fixture(); snapshot.maintenance.health_issues = value;
    assert.throws(() => validateSnapshot(snapshot));
  }
  const snapshot = fixture(); snapshot.maintenance.health_issues = ["proxy_not_running", "disk_space_low", "inodes_low", "health_check_failed"];
  assert.deepEqual(validateSnapshot(snapshot).maintenance.health_issues, snapshot.maintenance.health_issues);
});
test("missing maintenance and unknown history remain distinct from successful zero deletion", () => {
  const snapshot = fixture(); snapshot.maintenance = null;
  assert.equal(validateSnapshot(snapshot).maintenance, null);
  assert.equal(toolPayload("get_server_status", {}, snapshot).maintenance, null);
  snapshot.maintenance = {...fixture().maintenance, last_health_at: null, last_cleanup_at: null,
    deleted_files: null, deleted_bytes: null, cleanup_errors: null};
  const unknown = toolPayload("get_server_status", {}, validateSnapshot(snapshot));
  assert.equal(unknown.maintenance.last_cleanup_at, null);
  assert.equal(unknown.maintenance.deleted_files, null);
  assert.equal(unknown.maintenance.cleanup_errors, null);
  const zero = toolPayload("get_server_status", {}, fixture());
  assert.equal(zero.maintenance.deleted_files, 0);
  assert.equal(zero.maintenance.cleanup_errors, 0);
});
test("arbitrary service, module, and shell-like states rejected", () => {
  for (const [key, value] of [["service", "ssh.service"], ["id", "other"],
    ["active_state", "active; cat /etc/shadow"], ["name", "<script>"]]) {
    const snapshot = fixture(); snapshot.modules[0][key] = value;
    assert.throws(() => validateSnapshot(snapshot));
  }
});
test("invalid numeric counters and stale/future uploads rejected", () => {
  for (const value of [-1, Infinity, NaN, "100", 1e16]) {
    const snapshot = fixture(); snapshot.system.load_1m = value;
    assert.throws(() => validateSnapshot(snapshot));
  }
  const old = fixture(); old.collected_at = new Date(Date.now() - 600000).toISOString();
  assert.throws(() => validateSnapshot(old));
});
test("unknown metrics remain null", () => {
  const snapshot = fixture(); snapshot.network.tcp_443_listening = null;
  snapshot.system.memory_available_bytes = null;
  assert.equal(validateSnapshot(snapshot).network.tcp_443_listening, null);
});
test("HMAC authenticates exact body and current timestamp", async () => {
  const secret = "test-secret-only-".repeat(4);
  const timestamp = String(Math.floor(Date.now() / 1000));
  const body = JSON.stringify(fixture());
  const signature = createHmac("sha256", secret).update(timestamp + "\n" + body).digest("hex");
  assert.equal(await verifyUpload(secret, timestamp, signature, body), true);
  assert.equal(await verifyUpload(secret, timestamp, signature, body + " "), false);
  assert.equal(await verifyUpload(secret + "x", timestamp, signature, body), false);
  assert.equal(await verifyUpload(secret, timestamp, signature, body, Date.now() + 600000), false);
  assert.equal(await verifyUpload(undefined, timestamp, signature, body), false);
});
test("machine bearer alone does not establish a user", () => {
  assert.equal(hasUserIdentity(new Headers({"OAI-Sites-Authorization": "Bearer test"})), false);
  assert.equal(hasUserIdentity(new Headers({"oai-authenticated-user-id": "id"})), false);
  assert.equal(hasUserIdentity(new Headers({"oai-authenticated-user-id": "id", "oai-authenticated-user-email": "test@example.com"})), true);
});
test("untrusted browser origins rejected", () => {
  const url = "https://mio.example/mcp";
  assert.equal(allowedOrigin(new Request(url)), true);
  assert.equal(allowedOrigin(new Request(url, {headers: {origin: "https://mio.example"}})), true);
  assert.equal(allowedOrigin(new Request(url, {headers: {origin: "https://attacker.example"}})), false);
  assert.equal(allowedOrigin(new Request(url, {headers: {origin: "null"}})), false);
});
test("only four read-only tools and allowlisted arguments exist", () => {
  assert.equal(MCP_TOOLS.length, 4);
  for (const tool of MCP_TOOLS) assert.equal(tool.annotations.readOnlyHint, true);
  for (const name of ["shell", "restart", "read_config", "read_file"]) assert.throws(() => validateToolArguments(name, {}));
  assert.throws(() => validateToolArguments("get_server_status", {command: "id"}));
  assert.throws(() => validateToolArguments("get_module_status", {module_id: "ssh"}));
});
test("missing and stale reports never imply current service health", () => {
  assert.equal(toolPayload("get_server_status", {}, null).status, "awaiting_report");
  const snapshot = fixture();
  const result = toolPayload("get_module_status", {module_id: "proxy-dns"}, snapshot, Date.now() + 601000);
  assert.equal(result.stale, true);
  assert.equal(result.status, "stale_snapshot");
  assert.equal(result.read_only, true);
});

test("swap accepts old reporters, zero and valid metrics; rejects malformed metrics", () => {
  validateSnapshot(fixture());
  for (const [total, free] of [[0,0], [2147483648, 2140000000], [null,null]]) {
    const v=fixture(); Object.assign(v.system,{swap_total_bytes:total,swap_free_bytes:free});
    assert.equal(validateSnapshot(v).system.swap_total_bytes,total);
  }
  for (const fields of [{swap_total_bytes:1}, {swap_total_bytes:1,swap_free_bytes:2},
    {swap_total_bytes:-1,swap_free_bytes:0}, {swap_total_bytes:"2",swap_free_bytes:0}]) {
    const v=fixture(); Object.assign(v.system,fields); assert.throws(()=>validateSnapshot(v));
  }
});

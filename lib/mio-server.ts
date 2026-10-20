import {env} from "cloudflare:workers";
import {hasUserIdentity, MAX_BODY_BYTES} from "./mio-core.mjs";
export function json(value: unknown, status = 200) {
  return Response.json(value, {status, headers: {"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff"}});
}
export function authorize(request: Request) {
  // Dispatch owns OAuth and strips caller-supplied identity. Keep owner-only access.
  return hasUserIdentity(request.headers);
}
export async function readBody(request: Request, limit = MAX_BODY_BYTES) {
  const length = request.headers.get("content-length");
  if (length && Number(length) > limit) throw new Error("body_too_large");
  const reader = request.body?.getReader();
  if (!reader) throw new Error("body_missing");
  const chunks: Uint8Array[] = [];
  let size = 0;
  while (true) {
    const {done, value} = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > limit) {await reader.cancel(); throw new Error("body_too_large");}
    chunks.push(value);
  }
  const raw = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {raw.set(chunk, offset); offset += chunk.length;}
  return new TextDecoder("utf-8", {fatal: true}).decode(raw);
}
export async function latestSnapshot() {
  if (!env.DB) throw new Error("storage_unavailable");
  const row = await env.DB.prepare("SELECT snapshot_json FROM latest_snapshots WHERE server_id = ?")
    .bind("singapore-cloud").first<{snapshot_json: string}>();
  return row ? JSON.parse(row.snapshot_json) : null;
}

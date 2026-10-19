import {env} from "cloudflare:workers";
import {json, readBody} from "../../../lib/mio-server";
import {validateSnapshot, verifyUpload} from "../../../lib/mio-core.mjs";
export const dynamic = "force-dynamic";
export async function POST(request: Request) {
  if (!request.headers.get("content-type")?.startsWith("application/json")) return json({error: "invalid_request"}, 400);
  let body: string;
  try {body = await readBody(request);} catch {return json({error: "invalid_body"}, 400);}
  if (!await verifyUpload(env.MIO_INGEST_SECRET, request.headers.get("x-mio-timestamp"),
    request.headers.get("x-mio-signature"), body)) return json({error: "unauthorized_upload"}, 401);
  let snapshot;
  try {snapshot = validateSnapshot(JSON.parse(body));} catch {return json({error: "invalid_snapshot"}, 400);}
  if (!env.DB) return json({error: "storage_unavailable"}, 503);
  await env.DB.prepare(`INSERT INTO latest_snapshots (server_id, snapshot_json, collected_at, received_at)
    VALUES (?, ?, ?, ?) ON CONFLICT(server_id) DO UPDATE SET
    snapshot_json=excluded.snapshot_json, collected_at=excluded.collected_at,
    received_at=excluded.received_at WHERE excluded.collected_at > latest_snapshots.collected_at`)
    .bind(snapshot.server_id, JSON.stringify(snapshot), snapshot.collected_at, Math.floor(Date.now() / 1000)).run();
  return json({accepted: true, collected_at: snapshot.collected_at});
}

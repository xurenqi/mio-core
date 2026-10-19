import {authorize, json, latestSnapshot} from "../../../lib/mio-server";
import {toolPayload} from "../../../lib/mio-core.mjs";
export const dynamic = "force-dynamic";
export async function GET(request: Request) {
  if (!authorize(request)) return json({error: "user_identity_required"}, 401);
  try {
    const snapshot = await latestSnapshot();
    return json({server: toolPayload("get_server_status", {}, snapshot),
      modules: toolPayload("list_modules", {}, snapshot), network: toolPayload("network_diagnostics", {}, snapshot)});
  } catch {return json({error: "storage_unavailable"}, 503);}
}

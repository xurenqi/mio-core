import {authorize, json, latestSnapshot, readBody} from "../../lib/mio-server";
import {allowedOrigin, MCP_TOOLS, toolPayload, validateToolArguments} from "../../lib/mio-core.mjs";
export const dynamic = "force-dynamic";
function reply(id: unknown, result: unknown) {return json({jsonrpc: "2.0", id, result});}
function error(id: unknown, code: number, message: string, status = 200) {
  return json({jsonrpc: "2.0", id, error: {code, message}}, status);
}
export async function POST(request: Request) {
  if (!allowedOrigin(request)) return error(null, -32001, "Origin denied", 403);
  let body: string;
  try {body = await readBody(request);} catch {return error(null, -32600, "Invalid request body", 400);}
  let message;
  try {message = JSON.parse(body);} catch {return error(null, -32700, "Parse error", 400);}
  if (!message || message.jsonrpc !== "2.0" || typeof message.method !== "string")
    return error(message?.id ?? null, -32600, "Invalid request", 400);
  const id = message.id ?? null;
  if (message.method === "initialize") return reply(id, {protocolVersion: "2025-06-18",
    capabilities: {tools: {listChanged: false}}, serverInfo: {name: "mio-core-readonly", version: "1.0.0"},
    instructions: "只读、按时采集的服务器快照。每次说明采集时间；过期或尚未上报不能当成实时状态。不得执行shell、读取配置凭据或更改服务。"});
  if (message.method === "notifications/initialized") return new Response(null, {status: 202});
  if (message.method === "ping") return reply(id, {});
  if (message.method === "tools/list") return reply(id, {tools: MCP_TOOLS});
  if (message.method !== "tools/call") return error(id, -32601, "Method not found");
  if (!authorize(request)) return error(id, -32001, "Authenticated user required", 401);
  const name = message.params?.name;
  const args = message.params?.arguments ?? {};
  try {validateToolArguments(name, args);} catch {return error(id, -32602, "Invalid tool or arguments");}
  try {
    const data = toolPayload(name, args, await latestSnapshot());
    return reply(id, {content: [{type: "text", text: JSON.stringify(data)}], structuredContent: data});
  } catch {return reply(id, {isError: true, content: [{type: "text", text: "Status storage is unavailable; no live state can be inferred."}]});}
}
export async function GET() {return new Response(null, {status: 405, headers: {Allow: "POST"}});}

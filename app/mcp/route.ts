import {authorize, json, latestSnapshot, readBody} from "../../lib/mio-server";
import {allowedOrigin, MCP_TOOLS, toolPayload, validateToolArguments} from "../../lib/mio-core.mjs";
import {CONTROL_TOOLS,normalize} from '../../lib/control-protocol.mjs';
import {controlTool} from '../../lib/control-server';
export const dynamic = "force-dynamic";
function reply(id: unknown, result: unknown) {return json({jsonrpc: "2.0", id, result});}
function error(id: unknown, code: number, message: string, status = 200) {
  return json({jsonrpc: "2.0", id, error: {code, message}}, status);
}
export async function POST(request: Request) {
  if (!allowedOrigin(request)) return error(null, -32001, "Origin denied", 403);
  let body: string;
  try {body = await readBody(request,262144);} catch {return error(null, -32600, "Invalid request body", 400);}
  let message;
  try {message = JSON.parse(body);} catch {return error(null, -32700, "Parse error", 400);}
  if (!message || message.jsonrpc !== "2.0" || typeof message.method !== "string")
    return error(message?.id ?? null, -32600, "Invalid request", 400);
  const id = message.id ?? null;
  if (message.method === 'server/discover') return reply(id,{supportedVersions:['2026-07-28'],capabilities:{tools:{}}});
  if (message.method === "initialize") return reply(id, {protocolVersion: "2025-06-18",
    capabilities: {tools: {listChanged: false}}, serverInfo: {name: "mio-core-control", version: "1.1.0"},
    instructions: "资源状态为定时快照，说明采集时间。执行命令/读写文件仅限服务器所有者明确请求；默认 admin，只有明确需要管理员权限才用 as_root。执行前说明具体命令及影响。不得擅改代理、DNS、客户端配置或重启业务。写文件先读并校验 SHA256，截断文件不可盲目覆盖。唯一 request_key 在重试时复用。排队/leased 不表示执行成功，必须查询 get_server_job_result；uncertain 禁止自动重试。不要在回复复述凭据。"});
  if (message.method === "notifications/initialized") return new Response(null, {status: 202});
  if (message.method === "ping") return reply(id, {});
  if (message.method === "tools/list") return reply(id, {tools: [...MCP_TOOLS,...CONTROL_TOOLS]});
  if (message.method !== "tools/call") return error(id, -32601, "Method not found");
  if (!authorize(request)) return error(id, -32001, "Authenticated user required", 401);
  const name = message.params?.name;
  const args = message.params?.arguments ?? {};
  const control=CONTROL_TOOLS.some(t=>t.name===name);
  try {if(control)normalize(name,args);else validateToolArguments(name, args);} catch {return error(id, -32602, "Invalid tool or arguments");}
  try {
    const data = control?await controlTool(request,name,args):toolPayload(name, args, await latestSnapshot());
    return reply(id, {content: [{type: "text", text: JSON.stringify(data)}], structuredContent: data});
  } catch (e) {const code=e instanceof Error?e.message:'';return reply(id, {isError: true, content: [{type: "text", text: ['owner_required','request_key_conflict','queue_full','job_not_found'].includes(code)?code:'Operation unavailable; no execution or live state can be inferred.'}]});}
}
export async function GET() {return new Response(null, {status: 405, headers: {Allow: "POST"}});}

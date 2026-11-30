import {authorize, json, latestSnapshot, readBody} from "../../lib/mio-server";
import {allowedOrigin, MCP_TOOLS, toolPayload, validateToolArguments} from "../../lib/mio-core.mjs";
import {CONTROL_TOOLS,normalize} from '../../lib/control-protocol.mjs';
import {controlTool,rulesTool} from '../../lib/control-server';
import {RULES_TOOLS,validateRulesArguments,rulesFailure} from '../../lib/rules-protocol.mjs';
import {SERVER_GUIDE} from '../../lib/server-guide.generated.mjs';
import {TENCENT_TOOLS,tencentArgs} from '../../lib/tencent-protocol.mjs';
import {tencentTool} from '../../lib/tencent-server';
import {SCHEMATIC_TOOLS} from '../../lib/schematic-broker.mjs';
import {schematicTool} from '../../lib/schematic-server';
import {YUEXI_TOOLS,yuexiTool} from '../../lib/yuexi-server';
import {REME_TASK_TOOLS,remeTaskTool} from '../../lib/reme-task-server';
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
    capabilities: {tools: {listChanged: false}}, serverInfo: {name: "mio-core-control", version: "1.3.0"},
    instructions: "首次接入先 get_server_rules 阅读完整规则、状态和记录；同意遵守才 accept_server_rules，不同意请停止。接受返回的一小时 access_token 必须附于命令、文件和任务结果请求；不可跨会话共享或在回复复述。规则版本变化或过期须重新阅读接受。四个快照查询无需接受。资源状态为定时快照，说明采集时间。所有操作仍需用户授权；默认 admin，确有需要才显式 as_root。不得擅改代理、DNS、客户端配置或重启业务。写文件先校验完整 SHA256。每次实际变动同步更新 Markdown、日期、变更记录和服务器副本。排队不等于成功，uncertain 不自动重试。"});
  if (message.method === "notifications/initialized") return new Response(null, {status: 202});
  if (message.method === "ping") return reply(id, {});
  if (message.method === "tools/list") return reply(id, {tools: [...RULES_TOOLS,...MCP_TOOLS,...CONTROL_TOOLS,...TENCENT_TOOLS,...SCHEMATIC_TOOLS,...YUEXI_TOOLS,...REME_TASK_TOOLS]});
  if (message.method !== "tools/call") return error(id, -32601, "Method not found");
  if (!authorize(request)) return error(id, -32001, "Authenticated user required", 401);
  const name = message.params?.name;
  const args = message.params?.arguments ?? {};
  if(REME_TASK_TOOLS.some(t=>t.name===name)){
    try{const data=await remeTaskTool(request,name,args);return reply(id,{isError:['authorization_required','disabled','request_key_conflict','read_only','failed','uncertain'].includes(data.state),content:[{type:'text',text:JSON.stringify(data)}],structuredContent:data});}
    catch{return reply(id,{isError:true,content:[{type:'text',text:'任务操作被拒绝或结果未确认；请查询原任务，勿重放执行。'}]});}
  }
  if(YUEXI_TOOLS.some(t=>t.name===name)) {
    try {
      const data=await yuexiTool(request,name,args);
      return reply(id,{isError:!['done','running','queued'].includes(data.state),content:[{type:'text',text:data.answer??data.state}],structuredContent:data});
    } catch (error) {
      const reason=error instanceof Error?error.message:'';
      const known=/^(owner_required|invalid_(arguments|operation|conversation|message|signing_configuration)|yuexi_(unavailable|invalid_response|grant_storage|signing_failed|fetch_failed|upstream_http_[1-5][0-9]{2}))$/;
      const code=known.test(reason)?reason:error instanceof Error&&['TimeoutError','AbortError'].includes(error.name)?'yuexi_timeout':'yuexi_transport_failed';
      console.warn('Yuexi call failed', code);
      return reply(id,{isError:true,content:[{type:'text',text:'月汐调用失败 ['+code+']。传输失败后请使用原请求键重试。'}]});
    }
  }
  if(SCHEMATIC_TOOLS.some(t=>t.name===name)) {
    try {const data=await schematicTool(request,name,args);return reply(id,{content:[{type:'text',text:JSON.stringify(data)}],structuredContent:data});}
    catch(e) {const message=e instanceof Error?e.message:'Schematic calculation unavailable';return reply(id,{isError:true,content:[{type:'text',text:message.slice(0,300)}]});}
  }
  const control=CONTROL_TOOLS.some(t=>t.name===name);
  const tencent=TENCENT_TOOLS.some(t=>t.name===name);
  const rules=RULES_TOOLS.some(t=>t.name===name);
  try {if(tencent)tencentArgs(name,args);else if(rules)validateRulesArguments(name,args);else if(control)normalize(name,args);else validateToolArguments(name, args);} catch(e) {
    if(e instanceof Error&&e.message.startsWith('rules_')){const data=rulesFailure(e.message,SERVER_GUIDE.policy_version);return reply(id,{isError:true,content:[{type:'text',text:JSON.stringify(data)}],structuredContent:data});}
    return error(id, -32602, "Invalid tool or arguments");
  }
  try {
    let data = tencent?await tencentTool(request,name,args):rules?await rulesTool(request,name,args):control?await controlTool(request,name,args):toolPayload(name, args, await latestSnapshot());
    if(name==='get_server_status'){
      try{data={...data,tencent:await tencentTool(request,'get_tencent_server_status',{})};}catch{}
    }
    return reply(id, {content: [{type: "text", text: JSON.stringify(data)}], structuredContent: data});
  } catch (e) {const code=e instanceof Error?e.message:'';
    if(code==='approval_description_required')return reply(id,{isError:true,content:[{type:'text',text:'审批申请必须附 approval_description 中文说明，格式为：内容：具体操作；目的：为什么操作；影响：涉及文件、服务、重启与风险。不能只贴命令，补齐后重新提交。'}],structuredContent:{status:code}});
    if(code.startsWith('rules_')){const data=rulesFailure(code,SERVER_GUIDE.policy_version);return reply(id,{isError:true,content:[{type:'text',text:JSON.stringify(data)}],structuredContent:data});}
    return reply(id, {isError: true, content: [{type: "text", text: ['owner_required','request_key_conflict','queue_full','job_not_found'].includes(code)?code:'Operation unavailable; no execution or live state can be inferred.'}]});}
}
export async function GET() {return new Response(null, {status: 405, headers: {Allow: "POST"}});}





import {exact,hex} from './control-protocol.mjs';
export const AGREEMENT='我已阅读并同意遵守当前规则';
export const RULES_TOOLS=[
  {name:'get_server_rules',description:'首次使用必读：返回完整服务器规则、当前状态、变更记录和一次性阅读凭证。未接受当前规则不得执行命令或读写文件。每次会话独立读取，不共享凭证。',inputSchema:{type:'object',properties:{},additionalProperties:false},annotations:{readOnlyHint:false,destructiveHint:false,idempotentHint:false,openWorldHint:false}},
  {name:'accept_server_rules',description:'AI 阅读完整规则后，自行明确同意遵守才调用；不同意则停止。校验本次阅读凭证及规则版本后发放一小时访问令牌，不要复述或共享令牌。',inputSchema:{type:'object',properties:{reading_token:{type:'string',pattern:'^[a-f0-9]{64}$'},policy_version:{type:'string'},agreement:{type:'string',enum:[AGREEMENT]}},required:['reading_token','policy_version','agreement'],additionalProperties:false},annotations:{readOnlyHint:false,destructiveHint:false,idempotentHint:false,openWorldHint:false}},
];
export function validateRulesArguments(name,args){
  if(name==='get_server_rules'){exact(args,[]);return;}
  if(name!=='accept_server_rules')throw Error('unknown_rules_tool');
  exact(args,['reading_token','policy_version','agreement']);
  if(!hex.test(args.reading_token)||typeof args.policy_version!=='string'||args.policy_version.length>80||args.agreement!==AGREEMENT)throw Error('rules_explicit_agreement_required');
}
export function rulesFailure(code,version){return {status:'rules_acceptance_required',reason:code,policy_version:version,message:'先调用 get_server_rules 阅读完整规则；同意后用 accept_server_rules 提交阅读凭证、当前版本与明确声明。取得令牌后再执行；不同意请停止。状态快照查询仍可用。'};}

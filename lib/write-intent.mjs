import rules from './write-intent-rules.json' with {type:'json'};
export function explicitMemoryWrite(message){
 if(typeof message!=='string')return false;
 const clean=message.trim().replace(new RegExp(rules.strip_quotes,'gs'),'');
 return !rules.deny.some(p=>new RegExp(p,'isu').test(clean))&&rules.allow.some(p=>new RegExp(p,'isu').test(clean));
}

import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { parse, modify, applyEdits } from 'jsonc-parser';
const [path,python,runner]=process.argv.slice(2);
let source=existsSync(path)?readFileSync(path,'utf8'):'{}';
const errors=[];const config=parse(source,errors,{allowTrailingComma:true});
if(errors.length || !config || Array.isArray(config) || typeof config!=='object')throw Error('Invalid OpenCode configuration; original preserved');
const options={formattingOptions:{insertSpaces:true,tabSize:2,eol:'\n'}};
function edit(path,value){source=applyEdits(source,modify(source,path,value,options));}
edit(['mcp','factorio'],undefined);
edit(['mcp','servers','factorio'],{type:'local',command:[python,runner,'mcp'],codemode:false,protocol:'legacy',timeout:{startup:30000,execution:180000}});
edit(['default_agent'],'factorio');
if(existsSync(path))writeFileSync(path+'.factorio-backup',readFileSync(path));
writeFileSync(path,source+'\n');

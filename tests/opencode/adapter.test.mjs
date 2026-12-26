import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {setup} from '../../.opencode/plugins/factorio-player/index.ts';
import {payloadOf} from '../../.opencode/plugins/factorio-player/supervisor.mjs';

test('real SDK adapter scopes tools, compaction and cleanup to player sessions',async()=>{
  const hooks={},storage=new Map();let switched=false,disposed=0;
  const root=process.cwd();
  const ctx={location:{directory:root},storage:{get:async k=>storage.get(k),set:async(k,v)=>storage.set(k,v)},
    session:{get:async()=>({location:{directory:root}}),switchAgent:async()=>{switched=true},
      hook:async(k,fn)=>{hooks[k]=fn;return {dispose:async()=>{disposed++}}}},
    tool:{hook:async(k,fn)=>{hooks[k]=fn;return {dispose:async()=>{disposed++}}}},
    event:{async *subscribe({signal}){await new Promise(resolve=>signal.addEventListener('abort',resolve,{once:true}));}}};
  const close=await setup(ctx);
  try{
    await hooks.prompt({sessionID:'s',metadata:{mastergoal:true},prompt:{text:'[factorio-player]'}});assert.equal(switched,true);
    const e={sessionID:'s',agent:'factorio',options:{},tools:{shell:{},factorio_game_mine:{},websearch:{}},system:[]};
    await hooks.context(e);assert.equal(e.options.maxTokens,3072);assert.equal(e.tools.shell,undefined);assert.ok(e.tools.factorio_game_mine);
    const other={...e,agent:'build',tools:{shell:{}}};await hooks.context(other);assert.ok(other.tools.shell);
    const compact={sessionID:'s',agent:'factorio',system:[]};await hooks.compaction(compact);assert.match(compact.system[0].text,/Never reset budgets/);
    await assert.rejects(()=>hooks['execute.before']({sessionID:'s',agent:'factorio',tool:'shell',id:'a',input:{}}),/repair/);
  }finally{await close();}
  assert.equal(disposed,5);
});
test('MCP payload unwrap exposes semantic failure',()=>{
  assert.deepEqual(payloadOf({content:[{type:'text',text:'{"status":"blocked"}'}]}),{status:'blocked'});
  assert.deepEqual(payloadOf({output:{structuredContent:{status:'failed'}}}),{status:'failed'});
});
test('JSONC migration preserves comments and unrelated configuration',async()=>{
  const dir=await mkdtemp(path.join(tmpdir(),'factorio-config-'));const file=path.join(dir,'opencode.jsonc');
  const source='{// keep this comment\n"provider":{"local":{}},"mcp":{"factorio":{"enabled":true},"servers":{"other":{"type":"local","command":["other"]}}},}';
  try{
    await writeFile(file,source);
    const tool=new URL('../../.opencode/plugins/factorio-player/configure.mjs',import.meta.url);
    const run=spawnSync(process.execPath,[tool.pathname.replace(/^\/(\w:)/,'$1'),file,'python','runner.py'],{encoding:'utf8'});
    assert.equal(run.status,0,run.stderr);
    const output=await readFile(file,'utf8');assert.match(output,/keep this comment/);assert.match(output,/"other"/);assert.match(output,/"provider"/);assert.match(output,/"codemode": false/);
    assert.equal(await readFile(file+'.factorio-backup','utf8'),source);
  }finally{await rm(dir,{recursive:true,force:true});}
});

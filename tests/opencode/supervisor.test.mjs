import test from 'node:test';
import assert from 'node:assert/strict';
import {Supervisor,kind} from '../../.opencode/plugins/factorio-player/supervisor.mjs';
test('investigation budget survives persisted reload',()=>{
  const s=new Supervisor({reads:4});s.context(1);
  for(let i=0;i<4;i++){s.before(String(i),'factorio_game_read',{i},2);s.after(String(i),'factorio_game_read',{i},true,{},3);}
  const reloaded=new Supervisor({reads:4},JSON.parse(JSON.stringify(s.state)));
  assert.throws(()=>reloaded.before('5','websearch',{},4),/budget/);
});
test('changed action IDs cannot bypass repeated failure protection',()=>{
  const s=new Supervisor();s.context(1);
  for(let i=0;i<2;i++){s.before(String(i),'factorio_game_build',{action_id:String(i),x:2},2);s.after(String(i),'factorio_game_build',{action_id:String(i),x:2},false,null,3);}
  assert.throws(()=>s.before('3','factorio_game_build',{action_id:'new',x:2},4),/Repeated/);
});
test('watchdog never interrupts active game tool or stopped session',()=>{
  const s=new Supervisor({generationMs:10});s.context(1);assert.equal(s.due(12),true);
  s.before('a','factorio_game_mine',{},12);assert.equal(s.due(100),false);
  s.after('a','factorio_game_mine',{},true,{},100);s.stop();assert.equal(s.due(1000),false);
});
test('public commentary does not reset execution budget',()=>{
  const s=new Supervisor({}, {reads:4});s.after('a','factorio_game_public_status',{},true,{},1);
  assert.equal(s.state.reads,4);assert.equal(kind('bash'),'other');assert.equal(kind('factorio_game_research'),'action');
});

test('different order recovery identities do not share failures',()=>{
  const s=new Supervisor();s.context(1);
  for(let i=0;i<2;i++)s.after(String(i),'factorio_game_abandon_order',{order_id:'old'},true,{status:'blocked'},2);
  assert.doesNotThrow(()=>s.before('new','factorio_game_abandon_order',{order_id:'new'},3));
  assert.equal(kind('factorio_game_wait_for_change'),'wait');
});

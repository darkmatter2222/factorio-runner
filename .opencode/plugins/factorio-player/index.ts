import { Plugin, Agent } from '@opencode/plugin';
import { Error as ToolError } from '@opencode/plugin/promise/tool';
import { realpath } from 'node:fs/promises';
import { Supervisor, kind, payloadOf } from './supervisor.mjs';

type Sid = Parameters<Plugin.Context['session']['get']>[0]['sessionID'];
export async function setup(ctx: Plugin.Context) {
  const root=await realpath(ctx.location.directory);
  const records=new Map<string,Supervisor>();
  const registrations:{dispose():Promise<void>}[]=[];
  const abort=new AbortController();
  let closed=false;
  async function scoped(id:Sid) {
    const info=await ctx.session.get({sessionID:id});
    return await realpath(info.location.directory)===root;
  }
  async function policy(id:Sid) {
    if(!records.has(id)) {
      const saved=await ctx.storage.get('supervisor:'+id);
      records.set(id,new Supervisor({}, saved && typeof saved==='object' && !Array.isArray(saved)?saved:{}));
    }
    return records.get(id)!;
  }
  async function persist(id:Sid,s:Supervisor) {await ctx.storage.set('supervisor:'+id,JSON.parse(JSON.stringify(s.state)));}
  registrations.push(await ctx.session.hook('prompt',async e=>{
    // MasterGoal's saved marker opts this session into the player. Other goals are unaffected.
    if(e.metadata?.mastergoal===true && e.prompt.text.includes('[factorio-player]') && await scoped(e.sessionID))
      await ctx.session.switchAgent({sessionID:e.sessionID,agent:Agent.ID.make('factorio')});
  }));
  registrations.push(await ctx.session.hook('context',async e=>{
    if(e.agent!=='factorio' || !await scoped(e.sessionID)){records.get(e.sessionID)?.stop();return;}
    const s=await policy(e.sessionID);s.context(Date.now());
    e.options.maxTokens=3072;
    for(const key of Object.keys(e.tools)) {
      // Gameplay stays inside structured game APIs. No shell/source editing escape hatch.
      if(kind(key)==='other' && !/mastergoal_status$/.test(key)) delete e.tools[key];
      if(s.state.recovery && /websearch$|webfetch$/.test(key))delete e.tools[key];
    }
    e.system.push({type:'text',text:s.instruction()});
    await persist(e.sessionID,s);
  }));
  registrations.push(await ctx.session.hook('compaction',async e=>{
    if(e.agent!=='factorio' || !await scoped(e.sessionID))return;
    const s=await policy(e.sessionID);
    e.system.push({type:'text',text:s.instruction()+' Preserve only objective, measured results, relevant entities, pending receipt IDs, disproven hypotheses and remaining retry budget. Public status summaries only. Do not reproduce internal reasoning. Never reset budgets through compaction.'});
  }));
  registrations.push(await ctx.tool.hook('execute.before',async e=>{
    if(e.agent!=='factorio' || !await scoped(e.sessionID))return;
    if(kind(e.tool)==='other' && !/mastergoal_status$/.test(e.tool))throw new ToolError({message:'This tool belongs to repair mode. Use structured game tools.'});
    const s=await policy(e.sessionID);
    try{s.before(e.id,e.tool,e.input,Date.now());}catch(err){await persist(e.sessionID,s);throw new ToolError({message:String(err)});}
    await persist(e.sessionID,s);
  }));
  registrations.push(await ctx.tool.hook('execute.after',async e=>{
    if(e.agent!=='factorio' || !await scoped(e.sessionID))return;
    const s=await policy(e.sessionID);
    const payload=e.status==='completed'?payloadOf(e.result):undefined;
    s.after(e.id,e.tool,e.input,e.status==='completed',payload,Date.now());await persist(e.sessionID,s);
  }));
  // A host timer bounds model generation, never interrupts an executing game tool.
  const timer=setInterval(()=>{void (async()=>{
    for(const [id,s] of records) {
      if(closed || !s.due(Date.now()))continue;
      s.stop();s.state.recovery=true;await persist(id as Sid,s);
      await ctx.session.synthetic({sessionID:id as Sid,text:'Factorio supervisor stopped an overdue model request. Reconcile live jobs and receipts before resuming; investigation budget is retained.',resume:false});
      await ctx.session.interrupt({sessionID:id as Sid,resume:false});
      // No competing prompt loop. MasterGoal/user retains resume authority.
    }
  })().catch(err=>console.error('Factorio supervisor:',String(err)));},1000);
  timer.unref();
  const events=(async()=>{
    for await(const e of ctx.event.subscribe({signal:abort.signal})) {
      if(!('data' in e) || !e.data || typeof e.data!=='object' || !('sessionID' in e.data))continue;
      const id=String(e.data.sessionID);const s=records.get(id);if(!s)continue;
      if(['session.execution.succeeded','session.execution.failed','session.execution.interrupted','session.agent.selected','session.deleted'].includes(e.type))s.stop();
    }
  })().catch(err=>{if(!abort.signal.aborted)console.error('Factorio supervisor events:',String(err));});
  return async()=>{closed=true;clearInterval(timer);abort.abort();await events;for(const r of registrations)await r.dispose();};
}
export default Plugin.define({id:'factorio-player',setup});

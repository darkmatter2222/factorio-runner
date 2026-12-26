function fingerprint(tool,input) {
  const keys=/game_(resume_order|abandon_order)$/.test(tool)?['action_id']:['action_id','order_id'];
  return JSON.stringify([tool,input],(key,value)=>keys.includes(key)?undefined:value);
}
// Pure policy core. No prompts, timers or game mutations: MasterGoal owns continuation.
export const defaults = { reads: 8, repeats: 2, investigationMs: 90000, generationMs: 60000, maxTokens: 3072 };
export const safeTools = ['game_brief','game_read','game_public_status','game_material_plan','game_build_sites','game_spatial','recall','remember','skill','websearch','webfetch','mastergoal_status'];
export function kind(name) {
  if (/game_wait_for_change$/.test(name)) return 'wait';
  if (/game_public_status$/.test(name)) return 'status';
  if (/game_(walk|approach|mine|craft|transfer|build|execute_order|resume_order|abandon_order|supply_machine|collect_machine|smelt_cell|research|set_recipe|rotate|launch|cancel|checkpoint|pickup|register_module)$/.test(name) || /ensure_world_running$/.test(name)) return 'action';
  if (/game_(brief|read|material_plan|build_sites|spatial)$|recall$|remember$|skill$|websearch$|webfetch$|subagent$|wait_and_observe$|calculate_production$|plan_template$|render_map$/.test(name)) return 'read';
  return 'other';
}
export class Supervisor {
  constructor(limits = {}, saved = {}) {
    this.limits = {...defaults,...limits}; this.state = {reads:0, failures:{}, started:0, recovery:false,...saved};
    this.active = new Set(); this.generationStarted = null; this.running = false;
  }
  context(now) { this.running=true; this.generationStarted=now; if (!this.state.started) this.state.started=now; }
  before(id,tool,input,now) {
    const type=kind(tool);const signature=fingerprint(tool,input);
    if ((this.state.failures[signature]||0)>=this.limits.repeats) throw Error('Repeated failed call blocked. Reconcile the receipt and choose a different correction.');
    if (type==='read' && (this.state.reads>=this.limits.reads || now-this.state.started>this.limits.investigationMs)) {
      this.state.recovery=true;
      // One grounded briefing remains available for safe recovery; it does not reset budgets.
      if (!/game_brief$/.test(tool)) throw Error('Investigation budget exhausted. Use game_brief, execute a known prerequisite, or report a specific blocker.');
    }
    if (type==='read') this.state.reads++;
    this.active.add(id);this.generationStarted=null;
    return signature;
  }
  after(id,tool,input,ok,result,now) {
    this.active.delete(id);
    const signature=fingerprint(tool,input);
    const failed=!ok || result?.ok===false || result?.isError===true || ['blocked','failed'].includes(result?.status) || ['blocked','failed'].includes(result?.job?.status) || result?.receipt?.partial===true;
    if (failed) this.state.failures[signature]=(this.state.failures[signature]||0)+1;
    else if (kind(tool)==='action') { this.state.reads=0;this.state.started=now;this.state.recovery=false; }
    // Budget resets mean an action was attempted successfully, NOT that a milestone passed.
    const entries=Object.entries(this.state.failures);if(entries.length>64)this.state.failures=Object.fromEntries(entries.slice(-64));
  }
  due(now) { return this.running && this.active.size===0 && this.generationStarted!==null && now-this.generationStarted>=this.limits.generationMs; }
  stop() {this.running=false;this.generationStarted=null;}
  instruction() {return `Factorio execution supervisor: reads=${this.state.reads}/${this.limits.reads}; recovery=${this.state.recovery}. Use a bounded game action with an observable result. Reconcile outstanding jobs/receipts before retrying. Do not repeat source investigation or claim idle motion as progress.`;}
}
export function compactState(notes) {
  const keys=['work-order','current-task','deferred-issues'];
  const selected={};for(const key of keys) if(notes[key]!==undefined)selected[key]=JSON.stringify(notes[key]).slice(0,4000);
  return JSON.stringify(selected);
}

export function payloadOf(result) {
  if(result?.output!==undefined)return payloadOf(result.output);
  if(result?.structuredContent!==undefined)return payloadOf(result.structuredContent);
  if(typeof result?.content==='string'){try{return payloadOf(JSON.parse(result.content));}catch{}}
  if(Array.isArray(result?.content)){
    const text=result.content.find(x=>x.type==='text');
    if(text){try{return payloadOf(JSON.parse(text.text));}catch{}}
  }
  return result;
}

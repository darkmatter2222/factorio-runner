"""Persistent single-writer skill state machine. tick() never waits for an LLM."""
import copy
import difflib
import hashlib
import json
import math
import re
import time
import uuid
from pathlib import Path
from ..config import write_json
from . import defense
from ..rcon import BridgeRejected, RconError
from ..factory_plan import inventory_counts,material_plan
from ..feedback import changes
from .factory import ASSEMBLER, DRILL, POLE, AUTOMATED, RED, GREEN, batch_inputs, registration, verify_cell
from .skills import compile_skill,position
from .steam import live_part, powered, research_ready
from .knowledge import read_playbook,technology_frontier,BOOKS
from .preflight import ORES, check_transfer, craft_cost, inspection_args, ore_target
from .layout import validate_layout,electric_route
from .working_memory import bounded,remember_inspection,memory_context,inspection_key

INSPECT={'observe','resources','recipes','technology','scan','entity','spatial','modules','evidence','build_sites','layout','placement'}


class Controller:
    def __init__(self,client,root,emit=None,run_id=None):
        self.client=client;self.root=Path(root);self.path=self.root/'runtime/controller-state.json'
        self.emit_callback=emit or (lambda event:None)
        self.craft_options={}
        hello=client.request('hello')
        self.fire_scan='scan' in hello.get('capabilities',[])
        self.state=json.loads(self.path.read_text()) if self.path.exists() else {'world_id':hello['world_id'],'min_tick':hello['tick'],
            'paused':False,'active':None,'history':[],'notes':{},'entities':{},'connections':[],'events':[],'revision':0}
        if self.state['world_id']!=hello['world_id']:raise RuntimeError('Controller belongs to another world; preserve state and reconcile')
        if hello['tick']<self.state['min_tick']:raise RuntimeError('World rolled back behind controller state; reconcile saved receipts before resuming')
        pending=(self.state.get('active') or {}).get('pending')
        if pending and 'receipt' in pending:
            receipt=client.request('action_status',{'id':pending['id']})
            known_rejection=(pending['receipt'].get('reach_rejected') and receipt.get('status')=='failed' and
                             receipt.get('error_code')=='out_of_reach' and receipt.get('outcome')=='not_started')
            if receipt.get('status')!='done' and not known_rejection:pending['checking']=True
        if run_id:self.state['run_id']=run_id
        self.observation=client.request('observe');self.state['min_tick']=self.observation['tick'];self.save()
        self._recover_short_smelt()
    def save(self):write_json(self.path,self.state)
    def event(self,event_name,/,**data):
        event={'event':event_name,'tick':self.observation['tick'],'time':time.time(),
               'run_id':self.state.get('run_id'),'world_id':self.state['world_id'],**data}
        self.state['events']=(self.state['events']+[event])[-12:]
        path=self.root/'runtime/controller-events.jsonl';path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('a',encoding='utf-8') as f:f.write(json.dumps(event)+'\n')
        self.emit_callback(event)
    def public(self,action,objective=None,*,outcome=None,blocker=None):
        def limit(text):return text.encode('utf-8')[:240].decode('utf-8',errors='ignore')
        args={'action':limit(action)}
        if objective:args['objective']=limit(objective)
        if outcome is not None:args['outcome']=limit(outcome)
        if blocker is not None:args['blocker']=limit(blocker)
        try:
            reply=self.client.request('announce',args,'controller-public-'+uuid.uuid4().hex)
            if reply and reply.get('hud_error'):self.event('hud_warning',error=reply['hud_error'])
        except Exception as exc:self.event('hud_warning',error=str(exc)[:300])
    def record_entities(self,value):
        if isinstance(value,dict):
            if 'edges' in value:
                self.state['connections']=[*self.state.get('connections',[]),*value['edges']][-256:]
            if value.get('unit_number') and value.get('position') and value.get('name'):
                self.state['entities'][str(value['unit_number'])]={'observed_tick':self.observation['tick'],**value}
            for child in value.values():self.record_entities(child)
        elif isinstance(value,list):
            for child in value:self.record_entities(child)
        while len(self.state['entities'])>512:self.state['entities'].pop(next(iter(self.state['entities'])))
    def inspect(self,name,args):
        args=inspection_args(name,args)
        if name=='campaign':
            from .campaign import audit
            result=audit(self.client.request('technology'),self.client.request('recipes'),self.observation)
        elif name=='playbook':
            result=read_playbook(self.root,args['name'])
        elif name=='technology_frontier':
            result=technology_frontier(self.client.request('technology'),args.get('target','rocket-silo'))
        elif name=='material_plan':
            result=material_plan(args['item'],args['count'],self.client.request('recipes'),self.observation['character']['inventory'],self.client.request('technology'),args.get('reservations'))
        elif name in INSPECT:
            if name=='scan':args={**args,'limit':min(64,args.get('limit',64)),'radius':min(32,args.get('radius',16))}
            result=self.client.request(name,args)
        else:raise ValueError('Unsupported inspection')
        if name=='recipes' and not result:
            catalog=self.client.request('recipes')
            names=[r['name'] for r in catalog]
            query=str(args.get('name') or args.get('product') or '')
            tokens=set(query.split('-'))-{'1','2','3'}
            candidates=sorted(names,key=lambda n:(-len(tokens & set(n.split('-'))),-difflib.SequenceMatcher(None,query,n).ratio(),n))[:5]
            result={'matches':[],'query':args,'reason':'No live recipe matches this query; this is not evidence of a technology lock.',
                    'candidate_names':candidates,'next':'Select an exact candidate name or query by product. Do not repeat this empty query.'}
        self.record_entities(result);remember_inspection(self.state,name,args,result,self.observation['tick']);self.save();return result
    def _blocker_context(self):
        blocker=copy.deepcopy(self.state.get('blocker'))
        if blocker and blocker.get('required'):
            stock=inventory_counts(self.observation['character']['inventory'])
            blocker['missing']={k:v-stock[k] for k,v in blocker['required'].items() if v>stock[k]}
            blocker['available']={k:stock[k] for k in blocker['required']}
            if not blocker['missing']:
                blocker['suggested_skills']=[{'name':blocker['skill'],'arguments':blocker['arguments']}]
                blocker['next']='The previously missing character inventory is now available. Revalidate and resume the original task.'
            else:
                adjusted=[]
                for option in blocker.get('suggested_skills',[]):
                    item=option.get('arguments',{}).get('resource')
                    if option['name']=='gather' and item in blocker['missing']:
                        option['arguments']['count']=min(500,blocker['missing'][item]);adjusted.append(option)
                blocker['suggested_skills']=adjusted
        return blocker

    def context(self):
        active=self.state['active'];c=self.observation['character']
        return {'world_id':self.state['world_id'],'tick':self.observation['tick'],'paused':self.state['paused'],
            'playbooks':list(BOOKS),'character':c,'research':self.observation.get('research'),'launch_count':self.observation.get('launch_count'),
            'trigger_attempts':self.state.get('trigger_attempts',{}),'blocker':self._blocker_context(),'inspection_memory':bounded(memory_context(self.state),9500),
            'diagnostics':self.observation.get('diagnostics'),'steam_plant':self.state.get('steam_plant'),
            'rates':self.state.get('rates',{}),'factory_cells':self.state.get('factory_cells',{}),'production_units':self.state.get('production_units',{}),
            'active':None if not active else {k:active.get(k) for k in ('id','name','objective','index','status','reason','reserved')},
            'entities':list(self.state['entities'].values())[-32:],'connections':self.state.get('connections',[])[-64:],'modules':self.observation.get('modules',{}),'notes':self.state['notes'],
            'recent_events':self.state['events'][-6:],'recent_tasks':self.state['history'][-5:]}
    def submit(self,name,args,objective,*,prerequisite=None):
        if self.state['paused']:raise RuntimeError('Controller paused')
        if self.recovering():raise RuntimeError('Controller recovering')
        if self.state['active']:raise RuntimeError('One active skill only')
        job=self.client.request('job')
        if job.get('status')=='running':raise RuntimeError('Unowned character job running; stop previous harness and reconcile')
        signature=hashlib.sha256(json.dumps([name,args],sort_keys=True).encode()).hexdigest()
        watching = name=='research' and self.observation.get('research')==args.get('technology') and bool(args.get('technology'))
        if not watching and self.state.get('failures',{}).get(signature,0)>=2:raise ValueError('This skill already failed twice unchanged; inspect and correct the plan')
        plan=compile_skill(name,args)
        if len(json.dumps(plan))>24000:raise ValueError('Skill plan exceeds 24 KB')
        if any(check['kind']=='factory_route' for check in plan['checks']):
            task=prerequisite or {}
            if (name!='build_cell' or not task.get('cell') or task.get('step')!={'name':name,'arguments':args}
                    or plan['checks']!=[{'kind':'factory_route','cell':task['cell']}]):
                raise ValueError('Factory route checks require a controller-projected cell')
        reserved={}
        cells=self.state.get('factory_cells',{})
        crafts=[args] if name=='craft' else [n['arguments'] for n in plan['nodes'] if n.get('operation')=='craft']
        for craft in crafts:
            product=craft.get('recipe')
            kit=(name=='craft' and product not in (RED,GREEN)
                 and (prerequisite or {}).get('bootstrap') in (ASSEMBLER,DRILL,POLE)
                 and prerequisite.get('step')=={'name':name,'arguments':args})
            if product in cells or (product in AUTOMATED and getattr(self,'assembly_ready',False) and not kit):
                raise ValueError('Use factory production for '+str(product)+' instead of handcrafting')
        if name=='run_batch':
            unit=args['unit_number']
            if not cells.get(args['recipe']) or cells[args['recipe']][-1]!=unit:
                raise ValueError('Select the recorded production machine for this recipe')
            machine=self.client.request('entity',{'unit_number':unit})
            recipes=self.client.request('recipes',{'name':args['recipe']})
            if machine.get('unit_number')!=unit or len(recipes)!=1 or recipes[0]['name']!=args['recipe']:
                raise ValueError('Assembler or recipe identity changed')
            reserved=batch_inputs(recipes[0],args['count'],machine)
            if not reserved:raise ValueError('Already loaded. Check power and output.')
            self._require_materials(name,args,reserved)
            for item,n in reserved.items():
                plan['nodes'].append(dict(kind='action',operation='transfer',arguments=dict(
                    unit_number=unit,inventory='crafter_input',item=item,count=n,direction='insert')))
        if name in ('supply','collect'):
            check_transfer(self,name,args)
            if name=='collect' and cells and prerequisite and prerequisite.get('mode')=='factory':
                module=registration(self,args)
                if module:
                    plan['nodes'].append(dict(kind='action',operation='register_module',arguments=module))
        if name=='gather' and args['resource'] in ORES:
            if args.get('item',args['resource'])!=args['resource']:
                raise ValueError('Gather item must match the requested ore')
            self._refresh_ore(plan,plan['nodes'][1],args['count'])
        if name=='work_order':
            for action in args['actions']:
                if action['operation']=='research':
                    raise ValueError('Use the research skill so lab inputs and current research are checked')
                if action['operation']!='craft':continue
                craft=action['arguments']
                if 'trigger_technology' in craft or any(t['recipe']==craft.get('recipe') and t.get('credited') is not True
                        for t in self.state.get('trigger_attempts',{}).values()):
                    raise ValueError('Trigger recovery requires a controller-verified craft skill')
        if name in ('work_order','build_cell','science_cell','power_cell'):
            # Reject disabled recipes before the first walk or placement.
            names={n['arguments'].get('recipe') for n in plan['nodes']
                   if n.get('operation') in ('craft','set_recipe')}
            if names:
                enabled={r['name'] for r in self.client.request('recipes',{'enabled_only':True}) if r['enabled']}
                if not names<=enabled:
                    raise ValueError('Disabled or unknown recipes in plan: '+', '.join(sorted(map(str,names-enabled))))
        if name=='launch':
            silo=self.client.request('entity',{'unit_number':args['unit_number']})
            if silo.get('name')!='rocket-silo' or silo.get('status_name')!='waiting_to_launch_rocket':
                raise ValueError('Await live silo readiness before launch')
        if name=='research':
            live=self.client.request('technology',{'name':args['technology']})
            if len(live)!=1 or live[0].get('name')!=args['technology']:
                raise ValueError('Unknown research. Select a live technology.')
            tech=live[0]
            if tech.get('trigger') or tech.get('research_mode')=='trigger':
                raise ValueError('Trigger cannot be queued. Perform the live prerequisite: '+json.dumps(tech.get('trigger')))
            if tech.get('researched') or tech.get('enabled') is False or tech.get('missing_prerequisites'):
                raise ValueError('Research unavailable or already finished. Recheck the live technology frontier.')
            if self.observation.get('research') and not watching:
                raise ValueError('Another technology is active. Service the current research first.')
            if watching:
                # Observe the existing engine job. Even a legacy failure count
                # must not prevent a read-only completion check.
                plan['nodes']=[]
            else:
                research_ready(self,tech)
        if name=='craft':
            for tech,record in self.state.get('trigger_attempts',{}).items():
                if record['recipe']!=args['recipe'] or record.get('credited') is True:continue
                task=prerequisite or {}
                prior=record.get('method','character')
                upgrade=(prior=='character' and task.get('method')=='associated' or
                         prior in ('character','associated') and task.get('method')=='player' and self.observation.get('player_trigger') or
                         prior in ('character','associated','player') and task.get('method')=='locked_player'
                         and tech=='automation-science-pack' and self.observation.get('locked_player_trigger'))
                if (upgrade and
                    task.get('mode')=='craft-item' and task.get('technology')==tech and
                    task.get('target')==record['item'] and args['count']==1 and
                    self.observation.get('trigger_craft_available')):continue
                raise ValueError('Trigger craft already completed without verified credit. Use a different prerequisite.')
            recipes=self.client.request('recipes',{'name':args['recipe']})
            if len(recipes)!=1 or recipes[0]['name']!=args['recipe'] or not recipes[0]['enabled']:
                raise ValueError(f"Recipe {args['recipe']} is disabled or unknown. Use planning.crafting.direct_crafts.")
            recipe=recipes[0]
            if recipe.get('categories') and 'crafting' not in recipe['categories']:
                raise ValueError('Use a machine for this recipe')
            if recipe.get('ingredients') and 'categories' in recipe:
                need={item:n*args['count'] for item,n in craft_cost(recipe).items()}
                self._require_materials(name,args,need)
        if name=='smelt':
            _,reserved=self._smelt_plan(plan['nodes'][-1])
            self._require_materials(name,args,reserved)
        if name in ('build_cell','power_cell','science_cell'):
            for e in args['entities']:
                reserved[e['item']]=reserved.get(e['item'],0)+1
                for v in e.get('inputs',[]):reserved[v['item']]=reserved.get(v['item'],0)+v['count']
            stock=inventory_counts(self.observation['character']['inventory'])
            shortages={k:v-stock[k] for k,v in reserved.items() if v>stock[k]}
            if shortages:raise ValueError('Cell material shortages: '+json.dumps(shortages))
        if name in ('build_cell','power_cell','science_cell'):
            power=name=='power_cell' or any(e['item']=='steam-engine' for e in args['entities'])
            compact=(power or (prerequisite or {}).get('cell')) and self.observation.get('steam_layout')
            query={'entities':[{k:e[k] for k in ('item','position','direction') if k in e} for e in args['entities']]}
            if compact:query['access']=True
            projection=self.client.request('layout',query)
            validate_layout(projection['nodes'],power=power)
            if compact:
                stand=projection.get('stand')
                if not stand:raise ValueError('No safe shared build position. Select a different shore or a more compact cell.')
                plan['nodes']=[{'kind':'navigate','position':position(stand)}]+[
                    n for n in plan['nodes'] if n['kind']!='navigate']
                if (prerequisite or {}).get('mode')=='steam installation':
                    plan['steam_installation']=True
            if power:
                nodes=projection['nodes'];poles=[n for n in nodes if n['type']=='electric-pole']
                loads=[n for n in nodes if n.get('electric') and n['type'] in ('lab','assembling-machine','mining-drill')]
                for engine in [n for n in nodes if n['name']=='steam-engine']:
                    load=next(n for n in loads if electric_route(poles,engine,n))
                    plan['checks'].append({'kind':'power_supply','generator':{'ref':engine['ref']},'consumer':{'ref':load['ref']}})
            plan['layout_preflight']=projection
        plan.update(signature=signature,id=uuid.uuid4().hex,objective=objective,status='running',index=0,sequence=0,node_state={},bindings={},
                    start_tick=self.observation['tick'],progress_tick=self.observation['tick'],baseline=copy.deepcopy(self.observation),reserved=reserved)
        if prerequisite:
            plan['prerequisite']=prerequisite
        if self.state.get('blocker',{}).get('skill')==name:self.state.pop('blocker',None)
        self.state['active']=plan;self.state['revision']+=1;self.save()
        self.event('skill_started',id=plan['id'],name=name,objective=objective)
        if watching:
            self.event('research_attached',technology=args['technology'])
        self.public('Executing '+name,objective or name.replace('_',' ').capitalize(),blocker='')
    def resolve(self,args):
        result=copy.deepcopy(args)
        if 'ref' in result:
            key=result.pop('ref');ref=self.state['active']['bindings'].get(key)
            if not ref:raise ValueError('Unknown entity binding: '+key)
            result.update({k:ref[k] for k in ('name','position','unit_number') if k in ref})
        return result
    def _perform(self,operation,args):
        a=self.state['active'];p=a.get('pending')
        if not p:
            if a['name']=='work_order' and operation in ('walk','approach','mine'):
                target=args.get('position') or self.client.request('entity',{'unit_number':args['unit_number']})['position']
                if defense.divert(self,target):return None
            for prior in self.state.get('uncertain',{}).values():
                if prior['operation']==operation and prior['arguments']==args:
                    raise ValueError('Unverified earlier action '+prior['id']+' prevents duplicate execution')
            a['sequence']+=1;p={'id':a['id']+'-'+str(a['sequence']),'operation':operation,'arguments':args};a['pending']=p;self.save()
        elif p['operation']!=operation or p['arguments']!=args:raise RuntimeError('Pending action differs from persisted intent')
        if 'receipt' not in p:
            self.event('action_started',action_id=p['id'],operation=operation,skill=a['name'],node=a['index']+1,
                       target=args.get('item') or args.get('recipe') or args.get('technology') or args.get('name'),
                       count=args.get('count'),direction=args.get('direction'))
            try:p['receipt']=self.client.request(operation,args,p['id'])
            except BridgeRejected as exc:
                # Retry only a typed precondition rejection corroborated by the
                # persistent receipt. A generic failed handler can have partial effects.
                if exc.code not in ('out_of_reach','precondition') or exc.outcome!='not_started':raise
                evidence=self.client.request('action_status',{'id':p['id']})
                if evidence.get('status')!='failed' or evidence.get('error_code')!=exc.code or evidence.get('outcome')!='not_started':raise
                if exc.code=='precondition':
                    a.pop('pending')
                    self.event('action_rejected_without_effect',action_id=p['id'],operation=operation,reason=str(exc))
                    raise ValueError(str(exc)) from exc
                p['receipt']={'reach_rejected':True,'failed_action_id':p['id'],'error':str(exc)}
                self.event('action_rejected_without_effect',action_id=p['id'],operation=operation,reason='out_of_reach')
            self.record_entities(p['receipt']);self.save()
            if operation=='craft':self.observation=self.client.request('observe')
        receipt=p['receipt']
        if operation=='set_recipe' and receipt.get('committed') and args.get('unit_number'):
            self.state.setdefault('production_units',{})[args['recipe']]=args['unit_number']
        if not p.get('logged'):
            self.event('action_acknowledged',action_id=p['id'],operation=operation,
                       result={k:receipt[k] for k in ('status','moved','queued','partial','committed','already_in_reach') if k in receipt})
            p['logged']=True
        if receipt.get('reach_rejected'):
            a.pop('pending',None);return receipt
        if operation in ('walk','mine','approach') and not receipt.get('already_in_reach'):
            job=self.client.request('job')
            if job.get('action_id')!=p['id']:raise RuntimeError('Pending job identity changed; no automatic replay under new ID')
            if job.get('status')=='running':return None
            if job.get('status')!='done':receipt={**receipt,'job_failure':job}
        if operation=='craft':
            if receipt.get('partial'):raise RuntimeError('Craft queued only a partial batch; reconcile inventory')
            if self.observation['character'].get('crafting_queue'):return None
        if operation=='transfer' and receipt.get('moved',0)<args['count']:raise RuntimeError('Short transfer: '+json.dumps({'item':args['item'],'requested':args['count'],'moved':receipt.get('moved',0),'direction':args['direction'],'inventory':args['inventory'],'unit_number':args.get('unit_number'),'receipt':receipt}))
        a.pop('pending',None);return receipt
    def _navigate(self,node,ns):
        here=self.observation['character']['position'];target=node['position'];distance=math.dist((here['x'],here['y']),(target['x'],target['y']))
        if distance<=1 and not self.state['active'].get('pending'):return True
        if 'waypoint' not in ns:
            if ns.get('segments',0)>=64:raise RuntimeError('Navigation segment budget exhausted')
            scale=min(1,48/max(distance,.01));wp={k:here[k]+(target[k]-here[k])*scale for k in ('x','y')}
            attempt=ns.get('attempt',0)
            if attempt:
                offset=(6 if attempt==1 else -6);wp['x']+=-(target['y']-here['y'])/max(distance,.01)*offset;wp['y']+=(target['x']-here['x'])/max(distance,.01)*offset
            ns['waypoint']=wp
        if not self.state['active'].get('pending') and defense.divert(self,ns['waypoint']):return False
        result=self._perform('walk',{'position':ns['waypoint'],'max_ticks':1800})
        if result is None:return False
        ns.pop('waypoint');ns['segments']=ns.get('segments',0)+1
        if result.get('job_failure'):
            ns['attempt']=ns.get('attempt',0)+1
            if ns['attempt']>2:raise RuntimeError('Navigation blocked after bounded alternate routes: '+json.dumps(result['job_failure']))
            self.event('navigation_recovery',attempt=ns['attempt'])
        else:ns['attempt']=0
        return False  # Verify actual arrival on next observation.
    def _approach(self,node,ns):
        ref=self.resolve(node['entity']);pending=self.state['active'].get('pending')
        here=self.observation['character']['position']
        if 'travel' in ns and not pending:
            at=ns['travel']['position']
            if math.hypot(here['x']-at['x'],here['y']-at['y'])<=64:
                ns.pop('travel');ns.pop('travel_state')
        if 'travel' not in ns and not pending:
            entity=self.client.request('entity',ref);self.record_entities(entity)
            at=entity['position']
            # Long travel uses 48-tile waypoints only. Hand off the final leg
            # to Factorio's reachable candidates instead of a fixed +3,+3 tile.
            if math.hypot(here['x']-at['x'],here['y']-at['y'])>64:
                ns['travel']={'position':dict(at)};ns['travel_state']={}
        if 'travel' in ns:
            if self._navigate(ns['travel'],ns['travel_state']):ns.pop('travel');ns.pop('travel_state')
            return False
        args={**self.resolve(node['entity']),'attempt':ns.get('attempt',0),'max_ticks':1800}
        if not pending and defense.divert(self,at):return False
        result=self._perform('approach',args)
        if result is None:return False
        if result.get('job_failure'):
            ns['attempt']=ns.get('attempt',0)+1
            if ns['attempt']>2:raise RuntimeError('Cannot approach entity after three candidates')
            return False
        if not result.get('already_in_reach'):
            actual=self.client.request('entity',ref);self.record_entities(actual)
            if actual.get('reachable') is not True:
                ns['attempt']=ns.get('attempt',0)+1
                if ns['attempt']>2:raise RuntimeError('Approach path ended without verified interaction reach')
                self.event('approach_recovery',attempt=ns['attempt'],reason='reach_not_verified');return False
        return True
    def _schedule_reach_recovery(self,ns,entity,result):
        ns['reach_retries']=ns.get('reach_retries',0)+1
        if ns['reach_retries']>2:raise RuntimeError('Interaction reach rejected after two verified reposition attempts')
        ns['reach_recovery']={'entity':entity,'state':{}}
        self.event('interaction_recovery',attempt=ns['reach_retries'],failed_action_id=result['failed_action_id'],reason='out_of_reach')
    def _refresh_ore(self,plan,node,remaining):
        before=node['position']
        after=ore_target(self.client,node['resource'],before,remaining)
        if before==after:return False
        node['position']=dict(after)
        plan['nodes'][0]['entity']['position']=dict(after)
        self.event('resource_retargeted',resource=node['resource'],previous=before,position=after,remaining=remaining)
        return True
    def _gather(self,node,ns):
        stock=inventory_counts(self.observation['character']['inventory'])
        ns.setdefault('target_count',stock[node['item']]+node['count'])
        if stock[node['item']]>=ns['target_count'] and not self.state['active'].get('pending'):return True
        if ns.get('batches',0)>=12:raise RuntimeError('Gather budget exhausted before requested inventory delta')
        remaining=ns['target_count']-stock[node['item']]
        active=self.state['active']
        if not active.get('pending') and node['resource'] in ORES:
            if self._refresh_ore(active,node,remaining):
                ns['retargets']=ns.get('retargets',0)+1
                if ns['retargets']>12:raise RuntimeError('Resource patch changed too often. Survey again.')
                ns['reach_recovery']={'entity':{'name':node['resource'],'position':node['position']},'state':{}}
                return False
        ns.setdefault('batch_count',min(500,remaining))
        mine_args={'name':node['resource'],'position':node['position'],'ticks':600,'item':node['item'],'count':ns['batch_count']}
        pending=self.state['active'].get('pending')
        if pending and pending['operation']=='mine':mine_args=pending['arguments']
        result=self._perform('mine',mine_args)
        if result is None:return False
        if result.get('reach_rejected'):
            self._schedule_reach_recovery(ns,{'name':node['resource'],'position':node['position']},result);return False
        if result.get('job_failure',{}).get('reason')=='out_of_reach':
            ns.pop('batch_count',None)
            self._schedule_reach_recovery(ns,{'name':node['resource'],'position':node['position']},{'failed_action_id':result['job_failure']['action_id']});return False
        if result.get('job_failure'):raise RuntimeError('Mining blocked: '+json.dumps(result['job_failure']))
        ns.pop('batch_count',None)
        ns['batches']=ns.get('batches',0)+1
        if stock[node['item']]<=ns.get('last_count',-1):raise RuntimeError('Mining made no measured progress; survey another resource tile')
        ns['last_count']=stock[node['item']];return False
    def _craft(self,node,ns):
        if 'expected' not in ns:
            recipes=self.client.request('recipes',{'name':node['recipe']})
            if len(recipes)!=1 or not recipes[0]['enabled']:raise ValueError('Exact recipe unavailable; query by product, not guessed names')
            stock=inventory_counts(self.observation['character']['inventory']);expected={}
            for product in recipes[0]['products']:
                if product.get('type','item')=='item' and product.get('probability',1)==1 and 'amount' in product:
                    expected[product['name']]=stock[product['name']]+product['amount']*node['count']
            if not expected:raise ValueError('Craft has no deterministic item output')
            ns['expected']=expected
        args={'recipe':node['recipe'],'count':node['count']}
        task=self.state['active'].get('prerequisite',{})
        if task.get('mode')=='craft-item' and task.get('method') in ('associated','player','locked_player') and task['target'] in ns['expected']:
            args['trigger_technology']=task['technology']
            if task['method'] in ('player','locked_player'):args['player_craft']=True
            if task['method']=='locked_player':args['locked_player']=True
        result=self._perform('craft',args)
        if result is None:return False
        # Refresh once after queue completion; an idle queue alone is not evidence.
        self.observation=self.client.request('observe');stock=inventory_counts(self.observation['character']['inventory'])
        if not all(stock[k]>=v for k,v in ns['expected'].items()):raise RuntimeError('Craft output postcondition failed')
        return True
    def _recover_short_smelt(self):
        # Older versions archived arguments but omitted them from planning context.
        # Recover only a known partial transfer, never an uncertain transport outcome.
        if self.state.get('active') or self.state.get('blocker') or not self.state['history']:return
        row=self.state['history'][-1]
        reason=row.get('reason') or ''
        completed_output_bug=reason in ('Machine stopped: no_ingredients','Machine stopped: no_fuel','Machine stopped: no_power')
        if row.get('name')!='smelt' or row.get('status')!='blocked' or not (reason.startswith('Short transfer:') or completed_output_bug):return
        if not re.fullmatch(r'[0-9a-f]{32}',row.get('id','')):return
        path=self.root/'runtime/skills'/(row['id']+'.json')
        if not path.exists():return
        try:
            archived=json.loads(path.read_text());args=archived['arguments']
            if completed_output_bug and archived.get('pending'):return
            plan=compile_skill('smelt',args);nodes,required=self._smelt_plan(plan['nodes'][-1])
            if completed_output_bug:
                wait=next(n for n in nodes if n['kind']=='wait_output')
                e=self.client.request('entity',wait['entity'])
                inv=next((i for i in e.get('inventories',[]) if i['name']==wait['inventory']),{})
                if inventory_counts(inv.get('items',{}))[wait['item']]<wait['count']:return
                # Retire only this proven false failure once; preserve unrelated failures.
                recovered=self.state.setdefault('reconciled_output_failures',[])
                if row['id'] not in recovered:
                    key=archived.get('signature')
                    failures=self.state.setdefault('failures',{})
                    if key in failures:failures[key]=max(0,failures[key]-1)
                    recovered.append(row['id'])
                    self.state['reconciled_output_failures']=recovered[-30:]
            self._require_materials('smelt',args,required)
            self.state['blocker']={'skill':'smelt','arguments':args,'missing':{},
                'ready_to_collect':completed_output_bug,
                'next':'Live furnace contents were reconciled. Resume this task to collect the remaining output.',
                'suggested_skills':[{'name':'smelt','arguments':args}]}
        except ValueError:
            # Material failure already saved an actionable blocker; other failures
            # remain explicit rather than fabricating a gather location.
            if not self.state.get('blocker'):return
        except (OSError,KeyError,TypeError,RuntimeError):return
        self.event('recovery_context_restored',skill='smelt',source_id=row['id']);self.save()

    def _require_materials(self,name,args,required):
        stock=inventory_counts(self.observation['character']['inventory'])
        missing={item:count-stock[item] for item,count in required.items() if count>stock[item]}
        if not missing:return
        blocker={'skill':name,'arguments':args,'required':required,'available':{k:stock[k] for k in required},
                 'missing':missing,'suggested_skills':[],
                 'next':'Gather missing ingredients or choose a smaller feasible batch. Do not reread the whole-game guide.'}
        # A bounded read supplies grounded recovery choices; Qwen still chooses whether to execute.
        for item,count in list(missing.items())[:2]:
            try:
                resources=self.inspect('resources',{'name':item,'radius':256})
                nearest=resources.get('resources',{}).get(item,{}).get('nearest',[])
                if nearest:
                    blocker['suggested_skills'].append({'name':'gather','arguments':{'resource':item,'position':nearest[0]['position'],'count':min(500,count)},
                        'basis':'Charted resource at observation tick '+str(self.observation['tick'])+'; reach and yield still require execution checks'})
            except Exception:pass  # Missing resource telemetry is not a fabricated location.
        self.state['blocker']=blocker;self.save()
        raise ValueError('Material prerequisite failed before travel or transfer: '+json.dumps(blocker))

    def _smelt_plan(self,node):
        e=self.client.request('entity',self.resolve(node['entity']));self.record_entities(e)
        inventories=e.get('inventories',[])
        def named(parts):
            values=[v for v in inventories if any(part in v['name'] for part in parts)]
            if len(values)!=1:raise ValueError('Cannot identify furnace inventory; inspect exact inventory names')
            return values[0]
        source=named(('crafter_input','furnace_source'));output=named(('crafter_output','furnace_result'));fuel=named(('fuel',))
        recipes=[r for r in self.client.request('recipes',{'product':node['product'],'enabled_only':True}) if any(i['name']==node['ore'] for i in r['ingredients'])]
        if len(recipes)!=1:raise ValueError('Ambiguous smelting recipe; inspect live recipe')
        r=recipes[0];product=next(p for p in r['products'] if p['name']==node['product'])
        if product.get('probability',1)!=1 or product.get('amount',0)<=0:raise ValueError('Smelting output is not deterministic')
        inputs=[i for i in r['ingredients'] if i.get('type','item')=='item']
        if len(inputs)!=1 or len(r['ingredients'])!=1:raise ValueError('Smelt skill expects one solid ingredient; use a production cell')
        remaining=max(0,node['count']-inventory_counts(output['items'])[node['product']])
        amount=max(0,math.ceil(remaining/product['amount'])*inputs[0]['amount']-inventory_counts(source['items'])[node['ore']])
        fuel_amount=node['fuel_count'] if remaining and not inventory_counts(fuel['items'])[node['fuel']] else 0
        ref=node['entity'];nodes=[];required={}
        for inv,item,count in [(source,node['ore'],amount),(fuel,node['fuel'],fuel_amount)]:
            if count:
                required[item]=required.get(item,0)+count
                nodes.append({'kind':'action','operation':'transfer','arguments':{**ref,'inventory':inv['name'],'item':item,'count':count,'direction':'insert'}})
        nodes += [{'kind':'wait_output','entity':ref,'inventory':output['name'],'item':node['product'],'count':node['count']},
                  {'kind':'action','operation':'transfer','arguments':{**ref,'inventory':output['name'],'item':node['product'],'count':node['count'],'direction':'extract'}}]
        return nodes,required

    def _smelt(self,node,ns):
        nodes,required=self._smelt_plan(node)
        a=self.state['active'];self._require_materials('smelt',a['arguments'],required)
        a['nodes'][a['index']:a['index']+1]=nodes;return False
    def check(self,c):
        kind=c['kind'];obs=self.observation;baseline=self.state['active']['baseline']
        if kind=='factory_route':
            a=self.state['active']
            members=[self.client.request('entity',{'unit_number':a['bindings']['cell'+str(i)]['unit_number']})
                     for i in range(len(a['bindings']))]
            actual={'units':[e['unit_number'] for e in members],'status':members[-1].get('status_name'),
                    'network':members[-1].get('electric_network_id'),'recipe':members[-1].get('recipe'),
                    'receiver':(members[-1].get('drop_target') or {}).get('unit_number')}
            passed=verify_cell(c['cell'],members,a['prerequisite'].get('network'))
            if not passed and obs['tick']-a.setdefault('route_started',obs['tick'])>300:
                raise ValueError('Check machine outlet, power and recipe for '+c['cell'])
        elif kind=='inventory':actual=inventory_counts(obs['character']['inventory'])[c['item']];passed=actual>=c['minimum']
        elif kind=='production':actual=obs.get('production',{}).get(c['item'],0)-baseline.get('production',{}).get(c['item'],0);passed=actual>=c['delta']
        elif kind=='launches':
            launches=self.client.request('evidence')['launches'] or []
            unit=self.state['active']['arguments'].get('unit_number')
            actual=sum(1 for event in launches[baseline.get('launch_count',0):] if not unit or event.get('silo')==unit)
            passed=actual>=c['delta']
        elif kind=='power_supply':
            generator=self.client.request('entity',self.resolve(c['generator']))
            consumer=self.client.request('entity',self.resolve(c['consumer']))
            steam=any(f.get('fluid',{}).get('name')=='steam' and f['fluid'].get('amount',0)>0 for f in generator.get('fluids',[]) if f.get('fluid'))
            network=generator.get('electric_network_id')
            actual={'network':network,'consumer_network':consumer.get('electric_network_id'),'steam':steam,
                    'generator_status':generator.get('status_name'),'consumer_status':consumer.get('status_name'),'consumer_energy':consumer.get('energy',0)}
            passed=bool(network is not None and network==consumer.get('electric_network_id') and steam and
                        actual['generator_status']=='working' and actual['consumer_status']=='working' and actual['consumer_energy']>0)
        elif kind=='technology':
            values=self.client.request('technology',{'name':c['name']})
            actual=any(t.get('name')==c['name'] and t.get('researched') for t in values)
            passed=actual
        else:
            actual=self.client.request('entity',self.resolve(c['entity'])).get('status_name');passed=actual==c['status']
        return {'check':c,'actual':actual,'passed':passed}
    def _verify_science_load(self,a):
        plant=self.state.get('steam_plant',{})
        if a['name']!='research' or plant.get('status')!='awaiting_load':return
        check={'kind':'power_supply','generator':{'unit_number':plant['generator']},
               'consumer':{'unit_number':plant['lab']}}
        tick=self.observation['tick']
        try:
            result=self.check(check)
        except (RuntimeError,OSError,ValueError,KeyError,TypeError) as exc:
            # Diagnostics must not abandon an already queued technology.
            a.pop('load_since',None)
            if not a.get('load_warning'):
                self.event('load_warning',reason=str(exc)[:240])
                a['load_warning']=True
            return
        if not result['passed'] or tick-a.get('load_sample',tick)>90:a.pop('load_since',None)
        a['load_sample']=tick
        if result['passed'] and tick-a.setdefault('load_since',tick)>=120:
            plant.update(status='verified',verified_tick=tick)
            self.event('steam_load_verified',**result['actual'])
            self.public('Lab working on steam power',blocker='')

    def finish(self,status,reason=None,evidence=None):
        a=self.state['active']
        if status=='blocked' and a.get('pending'):
            try:
                job=self.client.request('job')
                if job.get('action_id')==a['pending']['id']:
                    defense.cancel(self,a['pending'],job)
            except Exception as exc:
                if not a.get('cleanup'):self.event('reconciling',reason=str(exc))
                a['cleanup']=reason or 'Interrupted skill'
                self.save()
                return
            a.pop('cleanup',None)
        self.state.pop('hot_target',None)
        task=a.get('prerequisite',{})
        delta=changes(a['baseline'],self.observation).get('inventory_delta',{}) if status=='completed' else {}
        if status=='completed' and task:
            self.event('prerequisite_completed',target=task['target'],skill=a['name'],inventory_delta=delta)
            if task.get('survey'):
                self.state.setdefault('factory_survey',[]).append(task['survey'])
            if task['mode']=='shore survey':
                self.state['shore_survey']={**task['site'],'observed_tick':a['start_tick']}
            if task['mode']=='craft-item' and a['name']=='craft' and delta.get(task['target'],0)>0:
                tech=task['technology']
                self.state.setdefault('trigger_attempts',{})[tech]={
                    'item':task['target'],'crafted_tick':self.observation['tick'],'skill_id':a['id'],
                    'recipe':a['arguments']['recipe'],'method':task.get('method','character'),'credited':None}
        for ref,bound in a['bindings'].items():
            if not bound.get('unit_number'):continue
            if bound.get('name')=='rocket-silo':
                self.state.setdefault('production_units',{})['rocket-part']=bound['unit_number']
            if bound.get('name')=='pumpjack':
                self.state.setdefault('production_units',{})['crude-oil']=bound['unit_number']
        if task.get('cell') and task['cell']!='rocket-silo' and a['bindings']:
            units=[a['bindings']['cell'+str(i)]['unit_number'] for i in range(len(a['bindings']))]
            self.state.setdefault('factory_cells',{})[task['cell']]=units
            self.event('factory_installation',product=task['cell'],units=units,status=status)
        if status=='completed' and a['name']=='collect':
            args=a['arguments']
            if any(args['unit_number'] in ids for ids in self.state.get('factory_cells',{}).values()):
                self.event('factory_output',item=args['item'],count=args['count'],unit=args['unit_number'])
        if a.get('steam_installation') and a['bindings']:
            plant={'skill_id':a['id'],'status':status,'members':{}}
            for ref,entity in a['bindings'].items():
                unit=entity.get('unit_number')
                if not unit:continue
                plant['members'][ref]=unit
                key={'lab':'lab','steam-engine':'generator','boiler':'boiler','offshore-pump':'pump'}.get(entity.get('name'))
                if key:plant[key]=unit
            self.state['steam_plant']=plant
            self.event('steam_installation',**plant)
        if status=='completed' and a['name']=='research':
            self.state.get('failures',{}).pop(a['signature'],None)
        if status=='blocked':
            failures=self.state.setdefault('failures',{});key=a.get('signature',a['id']);failures[key]=failures.get(key,0)+1
            while len(failures)>64:failures.pop(next(iter(failures)))
        row={k:a[k] for k in ('id','name','objective','index')};row.update(status=status,reason=reason,evidence=evidence)
        # Preserve full failed/successful intent in separate files, bounded context summaries only.
        write_json(self.root/'runtime/skills'/ (a['id']+'.json'),a)
        self.state['history']=(self.state['history']+[row])[-30:];self.state['active']=None;self.state['revision']+=1
        self.event('skill_'+status,**row,inventory_delta=delta)
        if status=='completed':
            gained=', '.join(f'+{v} {k}' for k,v in delta.items() if v>0)
            self.public('Completed '+a['name'],outcome=gained or a['name']+' completed',blocker='')
        else:
            self.public(status+': '+a['name'],blocker=reason or status)
        self.save()
    def recovering(self):
        a=self.state.get('active') or {}
        return bool(self.state.get('defense') or self.state.get('connection_retry') or
                    a.get('cleanup') or a.get('pending',{}).get('checking'))

    def reconcile(self,a):
        p=a['pending']
        evidence=self.client.request('action_status',{'id':p['id']})
        if evidence.get('status')=='done' and isinstance(evidence.get('result'),dict):
            p['receipt']=evidence['result']
            self.record_entities(p['receipt'])
            p.pop('checking')
            self.event('receipt_recovered',action_id=p['id'])
            self.save()
            return
        p['checks']=p.get('checks',0)+1
        if evidence.get('status')!='failed' and p['checks']<4:return
        if evidence.get('outcome')!='not_started' or evidence.get('status')!='failed':
            # Preserve uncertain effects across restarts. Allow unrelated work.
            self.state.setdefault('uncertain',{})[p['id']]=dict(p)
        self.finish('blocked',evidence.get('error') or 'No authoritative receipt for '+p['id'])

    def tick(self):
        try:
            self._tick()
        except (OSError,RconError) as exc:
            if isinstance(exc,BridgeRejected):raise
            if not self.state.get('connection_retry'):self.event('reconciling',reason=str(exc))
            self.state['connection_retry']=True
        else:
            self.state.pop('connection_retry',None)
        self.save()

    def _tick(self):
        old=self.observation;self.observation=self.client.request('observe')
        if self.observation['tick']<self.state['min_tick']:raise RuntimeError('World tick rolled back during execution')
        self.state['min_tick']=self.observation['tick'];delta=changes(old,self.observation)
        if self.state['paused'] or defense.protect(self,old):return
        a=self.state['active']
        if not a:return
        if a.get('cleanup'):return self.finish('blocked',a['cleanup'])
        if a.get('pending',{}).get('checking'):return self.reconcile(a)
        try:
            research = a['name']=='research'
            if (not research and any(k!='production_delta' for k in delta)) or (
                    research and old.get('research_progress')!=self.observation.get('research_progress')):
                a['progress_tick']=self.observation['tick']
            if research and a['index']>=len(a['nodes']) and self.observation.get('research'):
                target = a['arguments']['technology']
                if self.observation['research']==target and (self.state.get('steam_plant') or {}).get('lab'):
                    tick = self.observation['tick']
                    if tick-a.get('last_lab_check',a['start_tick'])>=180:
                        a['last_lab_check']=tick
                        boiler=self.state['steam_plant'].get('boiler')
                        blockers=self.observation.get('diagnostics',{}).get('blockers',[])
                        if boiler and any(e.get('unit_number')==boiler and e.get('status')=='no_fuel' for e in blockers):
                            self.finish('deferred','Boiler out of fuel. Checking the live fuel inventory.')
                            return
                        if (self.state.get('factory_cells') and self.state['steam_plant'].get('status')=='verified'
                                and a['nodes'] and self.observation.get('research_progress',0)>0):
                            # Let the lab work in parallel. Do not report this technology as unlocked.
                            self.finish('deferred','Research advancing. Preparing factory inputs in parallel.')
                            return
                        lab=live_part(self,'lab','lab')
                        if not powered(lab):
                            self.finish('deferred','Lab lost power. Checking the boiler before continuing research.')
                            return
                        if lab.get('status_name') in ('no_ingredients','item_ingredient_shortage') or tick-a['progress_tick']>=900:
                            self.finish('deferred','Research stopped advancing. Checking lab inputs and power.')
                            return
            if self.observation['tick']-a.get('progress_tick',a['start_tick'])>60*90:
                raise RuntimeError('No observed progress for 90 game seconds; inspect the current prerequisite')
            if self.observation['tick']-a['start_tick']>60*1200:raise RuntimeError('Skill exceeded 20 minutes of game time')
            if a['index']>=len(a['nodes']):
                self._verify_science_load(a)
                evidence=[self.check(c) for c in a['checks']]
                if all(e['passed'] for e in evidence):
                    if any(e['check']['kind']=='power_supply' for e in evidence):
                        since=a.setdefault('verified_since',self.observation['tick'])
                        if self.observation['tick']-since<120:self.save();return
                    self.finish('completed',evidence=evidence)
                else:
                    a.pop('verified_since',None)
                    # Idle lab energy establishes installation, never production.
                    # End the build phase so the lab can receive science.
                    if a.get('steam_installation') and not self.observation.get('research'):
                        supply=next(e['actual'] for e in evidence if e['check']['kind']=='power_supply')
                        energized=(supply['steam'] and supply['network'] is not None and
                                   supply['network']==supply['consumer_network'] and supply['consumer_energy']>0)
                        if not energized:a.pop('energized_since',None)
                        elif self.observation['tick']-a.setdefault('energized_since',self.observation['tick'])>=120:
                            self.finish('awaiting_load','Steam and lab energy measured. Working load still needs science.',evidence)
                            return
                    self.save()
                return
            node=a['nodes'][a['index']];ns=a['node_state'];kind=node['kind'];done=False
            if ((a.get('steam_installation') or a.get('prerequisite',{}).get('cell')) and node.get('operation')=='build' and
                    not a['bindings'] and not a.get('pending')):
                # A long walk can outlive the original placement snapshot.
                # Never do this while reconciling an already issued action.
                entries=[{k:e[k] for k in ('item','position','direction')} for e in a['arguments']['entities']]
                live=self.client.request('layout',{'entities':entries})
                validate_layout(live['nodes'],power=bool(a.get('steam_installation')))
                stock=inventory_counts(self.observation['character']['inventory'])
                if any(stock[item]<count for item,count in a['reserved'].items()):
                    raise ValueError('Build kit changed during navigation')
                self.event('steam_preflight_passed' if a.get('steam_installation') else 'factory_preflight_passed',entities=len(entries),position=self.observation['character']['position'])
            if ns.get('reach_recovery'):
                recovery=ns['reach_recovery']
                if self._approach({'entity':recovery['entity']},recovery['state']):ns.pop('reach_recovery')
                self.save();return
            if kind=='navigate':done=self._navigate(node,ns)
            elif kind=='approach':done=self._approach(node,ns)
            elif kind=='gather':done=self._gather(node,ns)
            elif kind=='craft':done=self._craft(node,ns)
            elif kind=='smelt':done=self._smelt(node,ns)
            elif kind=='wait_output':
                e=self.client.request('entity',self.resolve(node['entity']));self.record_entities(e)
                inv=next((i for i in e.get('inventories',[]) if i['name']==node['inventory']),None)
                done=bool(inv and inventory_counts(inv['items'])[node['item']]>=node['count'])
                if done:
                    self.event('output_ready',item=node['item'],count=node['count'],machine_status=e.get('status_name'))
                elif e.get('status_name') in ('no_fuel','no_power','no_ingredients'):
                    raise RuntimeError('Machine stopped before requested output: '+e['status_name'])
            else:
                if node['operation']=='research' and not a.get('pending'):
                    current=self.observation.get('research')
                    target=node['arguments']['technology']
                    if current and current!=target:
                        self.finish('deferred','Research changed before submission. Checking the current lab task.')
                        return
                    if current==target:
                        a['index']+=1
                        self.event('research_attached',technology=target)
                        self.save()
                        return
                    # Recheck at dispatch, including restored plans from older controllers.
                    live=self.client.request('technology',{'name':target})
                    if len(live)!=1 or live[0].get('name')!=target:
                        raise ValueError('Research changed before submission')
                    if live[0].get('researched'):
                        a['index']+=1
                        self.save()
                        return
                    research_ready(self,live[0])
                result=self._perform(node['operation'],self.resolve(node['arguments']))
                if result is not None:
                    if result.get('reach_rejected'):
                        target={k:v for k,v in self.resolve(node['arguments']).items() if k in ('name','position','unit_number')}
                        self._schedule_reach_recovery(ns,target,result);self.save();return
                    if result.get('job_failure'):raise RuntimeError('Action job failed: '+json.dumps(result['job_failure']))
                    if node.get('bind'):a['bindings'][node['bind']]=result
                    done=True
            if done:
                a['index']+=1;a['node_state']={};a['progress_tick']=self.observation['tick'];self.event('node_completed',id=a['id'],index=a['index'],total=len(a['nodes']))
            self.save()
        except Exception as exc:
            if a.get('pending') and 'receipt' not in a['pending']:
                a['pending']['checking']=True
                self.event('reconciling',action_id=a['pending']['id'],reason=str(exc))
                return
            self.finish('blocked',str(exc)[:1000])
    def pause(self,reason='User paused'):
        self.state['paused']=True;self.state['pause_reason']=reason
        a=self.state['active'] or {}
        job=self.client.request('job')
        for record in (self.state.get('defense'),a.get('pending')):
            if record and record.get('id') and job.get('action_id')==record['id'] and job.get('status')=='running':
                defense.cancel(self,record,job)
                if record is a.get('pending'):a.pop('pending')
                else:self.state.pop('defense')
        self.event('paused',reason=reason);self.save()
    def resume(self):
        self.state['paused']=False;self.state.pop('pause_reason',None);self.event('resumed');self.save()
    def checkpoint(self):return self.client.request('checkpoint',{},'controller-save-'+uuid.uuid4().hex)

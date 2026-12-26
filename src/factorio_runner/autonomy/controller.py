"""Persistent single-writer skill state machine. tick() never waits for an LLM."""
import copy
import hashlib
import json
import math
import time
import uuid
from pathlib import Path
from ..config import write_json
from ..factory_plan import inventory_counts,material_plan
from ..feedback import changes
from .skills import compile_skill,position
from .knowledge import read_playbook,technology_frontier,BOOKS
from .layout import validate_layout,electric_route

INSPECT={'observe','resources','recipes','technology','scan','entity','spatial','modules','evidence','build_sites','layout','placement'}


class Controller:
    def __init__(self,client,root,emit=None):
        self.client=client;self.root=Path(root);self.path=self.root/'runtime/controller-state.json'
        self.emit_callback=emit or (lambda event:None)
        hello=client.request('hello')
        self.state=json.loads(self.path.read_text()) if self.path.exists() else {'world_id':hello['world_id'],'min_tick':hello['tick'],
            'paused':False,'active':None,'history':[],'notes':{},'entities':{},'connections':[],'events':[],'revision':0}
        if self.state['world_id']!=hello['world_id']:raise RuntimeError('Controller belongs to another world; preserve state and reconcile')
        if hello['tick']<self.state['min_tick']:raise RuntimeError('World rolled back behind controller state; reconcile saved receipts before resuming')
        pending=(self.state.get('active') or {}).get('pending')
        if pending and 'receipt' in pending:
            receipt=client.request('action_status',{'id':pending['id']})
            if receipt.get('status')!='done':raise RuntimeError('Persisted pending receipt is missing or uncertain in the live save; reconcile before resuming')
        self.observation=client.request('observe');self.state['min_tick']=self.observation['tick'];self.save()
    def save(self):write_json(self.path,self.state)
    def event(self,event_name,/,**data):
        event={'event':event_name,'tick':self.observation['tick'],'time':time.time(),
               'run_id':self.state.get('run_id'),'world_id':self.state['world_id'],**data}
        self.state['events']=(self.state['events']+[event])[-12:]
        path=self.root/'runtime/controller-events.jsonl';path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('a',encoding='utf-8') as f:f.write(json.dumps(event)+'\n')
        self.emit_callback(event)
    def public(self,action,objective=None):
        args={'action':action[:200]}
        if objective:args['objective']=objective[:200]
        try:self.client.request('announce',args,'controller-public-'+uuid.uuid4().hex)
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
        if name=='playbook':
            result=read_playbook(self.root,args['name'])
        elif name=='technology_frontier':
            result=technology_frontier(self.client.request('technology'),args.get('target','rocket-silo'))
        elif name=='material_plan':
            result=material_plan(args['item'],args['count'],self.client.request('recipes'),self.observation['character']['inventory'],self.client.request('technology'),args.get('reservations'))
        elif name in INSPECT:
            if name=='scan':args={**args,'limit':min(64,args.get('limit',64)),'radius':min(32,args.get('radius',16))}
            result=self.client.request(name,args)
        else:raise ValueError('Unsupported inspection')
        self.record_entities(result);self.save();return result
    def context(self):
        active=self.state['active'];c=self.observation['character']
        return {'world_id':self.state['world_id'],'tick':self.observation['tick'],'paused':self.state['paused'],
            'playbooks':list(BOOKS),'character':c,'research':self.observation.get('research'),'launch_count':self.observation.get('launch_count'),
            'diagnostics':self.observation.get('diagnostics'),
            'active':None if not active else {k:active.get(k) for k in ('id','name','objective','index','status','reason','reserved')},
            'entities':list(self.state['entities'].values())[-32:],'connections':self.state.get('connections',[])[-64:],'modules':self.observation.get('modules',{}),'notes':self.state['notes'],
            'recent_events':self.state['events'][-6:],'recent_tasks':self.state['history'][-5:]}
    def submit(self,name,args,objective):
        if self.state['paused']:raise RuntimeError('Controller paused')
        if self.state['active']:raise RuntimeError('One active skill only')
        job=self.client.request('job')
        if job.get('status')=='running':raise RuntimeError('Unowned character job running; stop previous harness and reconcile')
        signature=hashlib.sha256(json.dumps([name,args],sort_keys=True).encode()).hexdigest()
        if self.state.get('failures',{}).get(signature,0)>=2:raise ValueError('This skill already failed twice unchanged; inspect and correct the plan')
        plan=compile_skill(name,args)
        if len(json.dumps(plan))>24000:raise ValueError('Skill plan exceeds 24 KB')
        reserved={}
        if name in ('build_cell','power_cell','science_cell'):
            for e in args['entities']:
                reserved[e['item']]=reserved.get(e['item'],0)+1
                for v in e.get('inputs',[]):reserved[v['item']]=reserved.get(v['item'],0)+v['count']
            stock=inventory_counts(self.observation['character']['inventory'])
            shortages={k:v-stock[k] for k,v in reserved.items() if v>stock[k]}
            if shortages:raise ValueError('Cell material shortages: '+json.dumps(shortages))
        if name in ('build_cell','power_cell','science_cell'):
            projection=self.client.request('layout',{'entities':[{k:e[k] for k in ('item','position','direction') if k in e} for e in args['entities']]})
            power=name=='power_cell' or any(e['item']=='steam-engine' for e in args['entities'])
            validate_layout(projection['nodes'],power=power)
            if power:
                nodes=projection['nodes'];poles=[n for n in nodes if n['type']=='electric-pole']
                loads=[n for n in nodes if n.get('electric') and n['type'] in ('lab','assembling-machine','mining-drill')]
                for engine in [n for n in nodes if n['name']=='steam-engine']:
                    load=next(n for n in loads if electric_route(poles,engine,n))
                    plan['checks'].append({'kind':'power_supply','generator':{'ref':engine['ref']},'consumer':{'ref':load['ref']}})
            plan['layout_preflight']=projection
        plan.update(signature=signature,id=uuid.uuid4().hex,objective=objective,status='running',index=0,sequence=0,node_state={},bindings={},
                    start_tick=self.observation['tick'],progress_tick=self.observation['tick'],baseline=copy.deepcopy(self.observation),reserved=reserved)
        self.state['active']=plan;self.state['revision']+=1;self.save()
        self.event('skill_started',id=plan['id'],name=name,objective=objective);self.public('Executing '+name,objective)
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
            a['sequence']+=1;p={'id':a['id']+'-'+str(a['sequence']),'operation':operation,'arguments':args};a['pending']=p;self.save()
        elif p['operation']!=operation or p['arguments']!=args:raise RuntimeError('Pending action differs from persisted intent')
        if 'receipt' not in p:
            self.event('action_started',action_id=p['id'],operation=operation,skill=a['name'],node=a['index']+1)
            p['receipt']=self.client.request(operation,args,p['id']);self.record_entities(p['receipt']);self.save()
            if operation=='craft':self.observation=self.client.request('observe')
        receipt=p['receipt']
        if not p.get('logged'):
            self.event('action_acknowledged',action_id=p['id'],operation=operation,
                       result={k:receipt[k] for k in ('status','moved','queued','partial','committed','already_in_reach') if k in receipt})
            p['logged']=True
        if operation in ('walk','mine','approach') and not receipt.get('already_in_reach'):
            job=self.client.request('job')
            if job.get('action_id')!=p['id']:raise RuntimeError('Pending job identity changed; no automatic replay under new ID')
            if job.get('status')=='running':return None
            if job.get('status')!='done':receipt={**receipt,'job_failure':job}
        if operation=='craft':
            if receipt.get('partial'):raise RuntimeError('Craft queued only a partial batch; reconcile inventory')
            if self.observation['character'].get('crafting_queue'):return None
        if operation=='transfer' and receipt.get('moved',0)<args['count']:raise RuntimeError('Short transfer: '+json.dumps(receipt))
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
        if 'travel' not in ns:
            entity=self.client.request('entity',ref);self.record_entities(entity)
            here=self.observation['character']['position'];at=entity['position']
            if math.dist((here['x'],here['y']),(at['x'],at['y']))>64:
                ns['travel']={'position':{'x':at['x']+3,'y':at['y']+3}};ns['travel_state']={}
        if 'travel' in ns:
            if self._navigate(ns['travel'],ns['travel_state']):ns.pop('travel');ns.pop('travel_state')
            return False
        args={**self.resolve(node['entity']),'attempt':ns.get('attempt',0),'max_ticks':1800}
        result=self._perform('approach',args)
        if result is None:return False
        if result.get('job_failure'):
            ns['attempt']=ns.get('attempt',0)+1
            if ns['attempt']>2:raise RuntimeError('Cannot approach entity after three candidates')
            return False
        return True
    def _gather(self,node,ns):
        stock=inventory_counts(self.observation['character']['inventory'])
        ns.setdefault('target_count',stock[node['item']]+node['count'])
        if stock[node['item']]>=ns['target_count'] and not self.state['active'].get('pending'):return True
        if ns.get('batches',0)>=12:raise RuntimeError('Gather budget exhausted before requested inventory delta')
        result=self._perform('mine',{'name':node['resource'],'position':node['position'],'ticks':600})
        if result is None:return False
        if result.get('job_failure'):raise RuntimeError('Mining blocked: '+json.dumps(result['job_failure']))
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
        result=self._perform('craft',{'recipe':node['recipe'],'count':node['count']})
        if result is None:return False
        # Refresh once after queue completion; an idle queue alone is not evidence.
        self.observation=self.client.request('observe');stock=inventory_counts(self.observation['character']['inventory'])
        if not all(stock[k]>=v for k,v in ns['expected'].items()):raise RuntimeError('Craft output postcondition failed')
        return True
    def _smelt(self,node,ns):
        e=self.client.request('entity',self.resolve(node['entity']));self.record_entities(e)
        inventories=e.get('inventories',[])
        def named(parts):
            values=[v['name'] for v in inventories if any(part in v['name'] for part in parts)]
            if len(values)!=1:raise ValueError('Cannot identify furnace inventory; inspect exact inventory names')
            return values[0]
        source=named(('crafter_input','furnace_source'));output=named(('crafter_output','furnace_result'));fuel=named(('fuel',))
        recipes=[r for r in self.client.request('recipes',{'product':node['product'],'enabled_only':True}) if any(i['name']==node['ore'] for i in r['ingredients'])]
        if len(recipes)!=1:raise ValueError('Ambiguous smelting recipe; inspect live recipe')
        r=recipes[0];product=next(p for p in r['products'] if p['name']==node['product'])
        if product.get('probability',1)!=1 or 'amount' not in product:raise ValueError('Smelting output is not deterministic')
        inputs=[i for i in r['ingredients'] if i.get('type','item')=='item']
        if len(inputs)!=1:raise ValueError('Smelt skill expects one solid ingredient; use a production cell')
        amount=math.ceil(node['count']/product['amount'])*inputs[0]['amount'];ref=node['entity']
        nodes=[{'kind':'action','operation':'transfer','arguments':{**ref,'inventory':fuel,'item':node['fuel'],'count':node['fuel_count'],'direction':'insert'}},
               {'kind':'action','operation':'transfer','arguments':{**ref,'inventory':source,'item':node['ore'],'count':amount,'direction':'insert'}},
               {'kind':'wait_output','entity':ref,'inventory':output,'item':node['product'],'count':node['count']},
               {'kind':'action','operation':'transfer','arguments':{**ref,'inventory':output,'item':node['product'],'count':node['count'],'direction':'extract'}}]
        a=self.state['active'];a['nodes'][a['index']:a['index']+1]=nodes;return False
    def check(self,c):
        kind=c['kind'];obs=self.observation;baseline=self.state['active']['baseline']
        if kind=='inventory':actual=inventory_counts(obs['character']['inventory'])[c['item']];passed=actual>=c['minimum']
        elif kind=='production':actual=obs.get('production',{}).get(c['item'],0)-baseline.get('production',{}).get(c['item'],0);passed=actual>=c['delta']
        elif kind=='launches':actual=len(self.client.request('evidence')['launches'])-baseline.get('launch_count',0);passed=actual>=c['delta']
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
            values=self.client.request('technology',{'name':c['name']});actual=bool(values and values[0]['researched']);passed=actual
        else:
            actual=self.client.request('entity',self.resolve(c['entity'])).get('status_name');passed=actual==c['status']
        return {'check':c,'actual':actual,'passed':passed}
    def finish(self,status,reason=None,evidence=None):
        a=self.state['active']
        if status=='blocked' and a.get('pending'):
            try:
                job=self.client.request('job')
                if job.get('status')=='running' and job.get('action_id')==a['pending']['id']:
                    self.client.request('cancel',{},'controller-block-'+uuid.uuid4().hex)
            except Exception:
                self.state['paused']=True
        if status=='blocked':
            failures=self.state.setdefault('failures',{});key=a.get('signature',a['id']);failures[key]=failures.get(key,0)+1
            while len(failures)>64:failures.pop(next(iter(failures)))
        row={k:a[k] for k in ('id','name','objective','index')};row.update(status=status,reason=reason,evidence=evidence)
        # Preserve full failed/successful intent in separate files, bounded context summaries only.
        write_json(self.root/'runtime/skills'/ (a['id']+'.json'),a)
        self.state['history']=(self.state['history']+[row])[-30:];self.state['active']=None;self.state['revision']+=1
        self.event('skill_'+status,**row);self.public(status+': '+a['name']);self.save()
    def tick(self):
        old=self.observation;self.observation=self.client.request('observe')
        if self.observation['tick']<self.state['min_tick']:raise RuntimeError('World tick rolled back during execution')
        self.state['min_tick']=self.observation['tick'];delta=changes(old,self.observation)
        # Position/production update the live snapshot; milestone events drive planning.
        if delta.get('health',old['character'].get('health',250))<old['character'].get('health',250):
            self.pause('Character damaged; inspect before resuming');return
        if self.state['paused'] or not self.state['active']:self.save();return
        a=self.state['active']
        try:
            if delta or old.get('research_progress')!=self.observation.get('research_progress'):
                a['progress_tick']=self.observation['tick']
            if self.observation['tick']-a.get('progress_tick',a['start_tick'])>60*90:
                raise RuntimeError('No observed progress for 90 game seconds; inspect the current prerequisite')
            if self.observation['tick']-a['start_tick']>60*1200:raise RuntimeError('Skill exceeded 20 minutes of game time')
            if a['index']>=len(a['nodes']):
                evidence=[self.check(c) for c in a['checks']]
                if all(e['passed'] for e in evidence):
                    if any(e['check']['kind']=='power_supply' for e in evidence):
                        since=a.setdefault('verified_since',self.observation['tick'])
                        if self.observation['tick']-since<120:self.save();return
                    self.finish('completed',evidence=evidence)
                else:a.pop('verified_since',None);self.save()
                return
            node=a['nodes'][a['index']];ns=a['node_state'];kind=node['kind'];done=False
            if kind=='navigate':done=self._navigate(node,ns)
            elif kind=='approach':done=self._approach(node,ns)
            elif kind=='gather':done=self._gather(node,ns)
            elif kind=='craft':done=self._craft(node,ns)
            elif kind=='smelt':done=self._smelt(node,ns)
            elif kind=='wait_output':
                e=self.client.request('entity',self.resolve(node['entity']));self.record_entities(e)
                inv=next((i for i in e.get('inventories',[]) if i['name']==node['inventory']),None)
                done=bool(inv and inventory_counts(inv['items'])[node['item']]>=node['count'])
                if e.get('status_name') in ('no_fuel','no_power','no_ingredients'):raise RuntimeError('Machine stopped: '+e['status_name'])
            else:
                result=self._perform(node['operation'],self.resolve(node['arguments']))
                if result is not None:
                    if result.get('job_failure'):raise RuntimeError('Action job failed: '+json.dumps(result['job_failure']))
                    if node.get('bind'):a['bindings'][node['bind']]=result
                    done=True
            if done:
                a['index']+=1;a['node_state']={};a['progress_tick']=self.observation['tick'];self.event('node_completed',id=a['id'],index=a['index'],total=len(a['nodes']))
            self.save()
        except Exception as exc:
            # Preserve unknown receipt outcome and stop this plan; never silently retry a mutation.
            if a.get('pending') and 'receipt' not in a['pending']:
                self.state['paused']=True  # Outcome unknown: preserve ID and require reconciliation.
            self.finish('blocked',str(exc)[:1000])
    def pause(self,reason='User paused'):
        self.state['paused']=True;self.state['pause_reason']=reason;a=self.state['active'];job=self.client.request('job')
        if a and a.get('pending') and job.get('status')=='running' and job.get('action_id')==a['pending']['id']:
            self.client.request('cancel',{},'controller-cancel-'+uuid.uuid4().hex)
            a.pop('pending',None)
            # Resume navigation/mining from measured state with a new ID; old receipts remain.
        self.event('paused',reason=reason);self.save()
    def resume(self):
        self.state['paused']=False;self.state.pop('pause_reason',None);self.event('resumed');self.save()
    def checkpoint(self):return self.client.request('checkpoint',{},'controller-save-'+uuid.uuid4().hex)

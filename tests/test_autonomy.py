"""Controller tests use a deterministic fake bridge, not the Factorio engine."""
import copy
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from factorio_runner.autonomy.controller import Controller
from factorio_runner.autonomy.skills import compile_skill
from factorio_runner.autonomy.runtime import PlannerWorker,loop,DEFAULTS,send_control,apply_control

class Game:
    def __init__(self):
        self.tick=10;self.world='world';self.inventory={'iron-ore':0,'coal':20,'iron-plate':0,'stone-furnace':1}
        self.position={'x':0,'y':0};self.health=250;self.job={'status':'idle'};self.receipts={};self.calls=[];self.fail_path=0
        self.queue=[];self.production={};self.next_unit=20;self.entities={};self.pause_time=False
    def request(self,op,args=None,identity=None):
        args=args or {};self.calls.append((op,copy.deepcopy(args),identity))
        if op=='hello':return {'world_id':self.world,'tick':self.tick}
        if op=='observe':
            if not self.pause_time:self.tick+=30
            if self.job.get('status')=='running':
                self.job['remaining']-=1
                if self.job['kind']=='walk':
                    if not self.fail_path:self.position=dict(self.job['target'])
                else:self.inventory[self.job.get('item','iron-ore')]+=2
                if self.job['remaining']<=0:
                    self.job['status']='blocked' if self.fail_path and self.job['kind']=='walk' else 'done'
                    self.job['reason']='no_path' if self.job['status']=='blocked' else 'path_end'
                    if self.fail_path:self.fail_path-=1
            if self.queue:
                self.queue[0]['remaining']-=1
                if self.queue[0]['remaining']<=0:
                    self.inventory['gear']=self.inventory.get('gear',0)+self.queue[0]['count'];self.queue=[]
            for e in self.entities.values():
                source=e['inventories'][1]['items'];fuel=e['inventories'][0]['items'];out=e['inventories'][2]['items']
                if source.get('iron-ore',0) and fuel.get('coal',0):
                    source['iron-ore']-=1;out['iron-plate']=out.get('iron-plate',0)+1;self.production['iron-plate']=self.production.get('iron-plate',0)+1;e['status_name']='working'
            return {'world_id':self.world,'tick':self.tick,'character':{'position':dict(self.position),'inventory':dict(self.inventory),'health':self.health,'crafting_queue':copy.deepcopy(self.queue)},
                'job':copy.deepcopy(self.job),'production':dict(self.production),'launch_count':0,'modules':{}}
        if op=='job':return copy.deepcopy(self.job)
        if op=='entity':
            if args.get('unit_number') in self.entities:return copy.deepcopy(self.entities[args['unit_number']])
            return {'name':args.get('name','iron-ore'),'position':args.get('position',{'x':3,'y':0}),'unit_number':args.get('unit_number',5)}
        if op=='layout':
            return {'nodes':[{'ref':'cell'+str(i),'name':e['item'],'type':'furnace','position':e['position'],
                'can_place':True,'bounds':[e['position']['x']-.4,e['position']['y']-.4,e['position']['x']+.4,e['position']['y']+.4],'ports':[]} for i,e in enumerate(args['entities'])]}
        if op=='recipes':
            if args.get('product')=='iron-plate':return [{'name':'iron-plate','enabled':True,'products':[{'name':'iron-plate','amount':1}],'ingredients':[{'name':'iron-ore','amount':1}]}]
            return [{'name':'gear','enabled':True,'products':[{'name':'gear','amount':1}],'ingredients':[{'name':'iron-plate','amount':2}]}]
        if op=='evidence':return {'launches':[]}
        if op=='technology':return [{'name':args.get('name'),'researched':False}]
        if op=='action_status':return self.receipts.get(args['id'],{'unknown':True})
        if identity in self.receipts:return copy.deepcopy(self.receipts[identity]['result'])
        if op in ('walk','mine','approach'):
            if op=='approach':result={'already_in_reach':True,'status':'done'}
            else:
                self.job={'action_id':identity,'status':'running','kind':op,'remaining':2,'target':args['position']}
                if op=='mine':self.job['item']=args['name']
                result={'status':'running'}
        elif op=='craft':self.queue=[{'count':args['count'],'remaining':2}];result={'queued':args['count'],'partial':False}
        elif op=='cancel':self.job['status']='cancelled';result=copy.deepcopy(self.job)
        elif op=='build':
            unit=self.next_unit;self.next_unit+=1;self.inventory[args['item']]-=1
            result={'unit_number':unit,'name':args['item'],'position':args['position'],'committed':True,
                    'inventories':[{'name':'fuel','items':{}},{'name':'crafter_input','items':{}},{'name':'crafter_output','items':{}}],'status_name':'no_fuel'}
            self.entities[unit]=copy.deepcopy(result)
        elif op=='transfer':
            e=self.entities[args['unit_number']];inv=next(i['items'] for i in e['inventories'] if i['name']==args['inventory'])
            source,dest=(inv,self.inventory) if args['direction']=='extract' else (self.inventory,inv)
            n=min(args['count'],source.get(args['item'],0));source[args['item']]=source.get(args['item'],0)-n;dest[args['item']]=dest.get(args['item'],0)+n;result={'moved':n}
        else:result={}
        if identity:self.receipts[identity]={'status':'done','result':copy.deepcopy(result)}
        return copy.deepcopy(result)

class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.game=Game();self.c=Controller(self.game,self.root)
    def drive(self,n=100):
        for _ in range(n):
            self.c.tick()
            if not self.c.state['active']:return self.c.state['history'][-1]
        self.fail('Skill failed to finish within test bound')
    def test_navigation_segments_and_verifies_arrival(self):
        self.c.submit('navigate',{'position':{'x':150,'y':0}},'Go to ore')
        row=self.drive();self.assertEqual(row['status'],'completed');self.assertEqual(self.game.position['x'],150)
        self.assertGreaterEqual(len([c for c in self.game.calls if c[0]=='walk']),4)
    def test_blocked_navigation_has_bounded_recovery(self):
        self.game.fail_path=10;self.c.submit('navigate',{'position':{'x':30,'y':0}},'Go to ore')
        row=self.drive();self.assertEqual(row['status'],'blocked')
        calls=[c for c in self.game.calls if c[0]=='walk'];self.assertEqual(len(calls),3)
        self.assertEqual(len({json.dumps(c[1]['position']) for c in calls}),3)
    def test_gather_measures_inventory_without_llm(self):
        self.c.submit('gather',{'resource':'iron-ore','position':{'x':1,'y':0},'count':8},'Gather eight ore')
        row=self.drive();self.assertEqual(row['status'],'completed');self.assertGreaterEqual(self.game.inventory['iron-ore'],8)
    def test_craft_waits_for_real_queue_and_output(self):
        self.c.submit('craft',{'recipe':'gear','count':2},'Make gears');row=self.drive()
        self.assertEqual(row['status'],'completed');self.assertEqual(self.game.inventory['gear'],2)
        self.assertEqual(len([c for c in self.game.calls if c[0]=='craft']),1)
    def test_restart_resumes_original_pending_action(self):
        self.c.submit('navigate',{'position':{'x':20,'y':0}},'Move');self.c.tick()
        identity=self.c.state['active']['pending']['id'];self.c=Controller(self.game,self.root)
        row=self.drive();self.assertEqual(row['status'],'completed')
        self.assertEqual([c[2] for c in self.game.calls if c[0]=='walk'],[identity])
    def test_lost_reply_reconciles_without_reissuing(self):
        original=self.game.request
        def request(op,args=None,identity=None):
            result=original(op,args,identity)
            if op=='craft':raise TimeoutError('Reply lost after commit')
            return result
        self.game.request=request;self.c.submit('craft',{'recipe':'gear','count':1},'Craft');row=self.drive()
        self.assertEqual(row['status'],'completed');self.assertFalse(self.c.state['paused']);self.assertEqual(len([c for c in self.game.calls if c[0]=='craft']),1)
        saved=json.loads((self.root/'runtime/skills'/ (row['id']+'.json')).read_text());self.assertNotIn('pending',saved)
    def test_pause_cancels_owned_job_and_resumes_intent(self):
        self.c.submit('navigate',{'position':{'x':60,'y':0}},'Move');self.c.tick();self.c.pause()
        self.assertEqual(self.game.job['status'],'cancelled');self.assertTrue(self.c.state['active'])
        self.c.resume();self.assertEqual(self.drive()['status'],'completed')
    def test_health_drop_escapes_without_waiting_for_model(self):
        self.c.submit('navigate',{'position':{'x':60,'y':0}},'Move');self.c.tick();self.game.health=200;self.c.tick()
        self.assertFalse(self.c.state['paused'])
        self.assertEqual(self.game.job['action_id'],self.c.state['defense']['id'])
        self.game.health=199
        self.c.tick()
        self.assertEqual(sum(op=='cancel' for op,*_ in self.game.calls),1)
        self.assertEqual(self.drive()['status'],'completed')
        self.assertEqual(self.game.position,dict(x=60,y=0))

    def test_idle_fire_escape_restart_and_manual_pause(self):
        self.game.health=220
        self.c.tick()
        escape=self.c.state['defense']['id']
        self.c=Controller(self.game,self.root)
        self.c.tick()
        self.assertNotIn('defense',self.c.state)
        self.assertEqual(sum(identity==escape for _,_,identity in self.game.calls),1)
        self.c.pause()
        self.game.health=200
        self.c.tick()
        self.assertTrue(self.c.state['paused'])
        self.assertNotIn('defense',self.c.state)

    def test_foreign_job_is_never_cancelled(self):
        self.game.job=dict(status='running',action_id='foreign',kind='walk',remaining=4,target=self.game.position)
        self.game.health=210
        self.c.tick()
        self.assertTrue(self.c.recovering())
        self.assertFalse(any(op in ('walk','cancel') for op,*_ in self.game.calls))

    def test_cancel_failure_retries_same_id(self):
        self.c.submit('navigate',{'position':{'x':60,'y':0}},'Move')
        self.c.tick()
        self.game.job['remaining']=6
        original=self.game.request
        ids=[]
        def request(op,args=None,identity=None):
            if op=='cancel':
                ids.append(identity)
                if len(ids)==1:raise TimeoutError()
            return original(op,args,identity)
        self.game.request=request
        self.game.health=200
        self.c.tick()
        self.c.tick()
        self.assertEqual(len(ids),2)
        self.assertEqual(ids[0],ids[1])
        self.assertEqual(self.drive()['status'],'completed')

    def test_danger_on_first_observation_detours_before_walk(self):
        self.c.fire_scan=True
        original=self.game.request
        def request(op,args=None,identity=None):
            if op=='scan':return dict(entities=[dict(position=dict(x=18,y=0))])
            return original(op,args,identity)
        self.game.request=request
        self.c.submit('navigate',{'position':{'x':40,'y':0}},'Move')
        self.c.tick()
        self.assertNotEqual(self.game.job['target']['y'],0)
        self.assertEqual(self.drive()['status'],'completed')
        self.assertEqual(self.game.position,dict(x=40,y=0))

    def test_observation_timeout_recovers_without_stale_submission(self):
        original=self.game.request
        self.game.request=Mock(side_effect=TimeoutError('Read timed out'))
        self.c.tick()
        self.assertTrue(self.c.recovering())
        self.game.request=original
        with self.assertRaisesRegex(RuntimeError,'recovering'):
            self.c.submit('navigate',{'position':dict(x=10,y=0)},'Move')
        self.c.tick()
        self.assertFalse(self.c.recovering())
        self.assertFalse(self.c.state['paused'])

    def test_quarantined_action_does_not_block_unrelated_work(self):
        original=self.game.request
        attempts=[]
        def request(op,args=None,identity=None):
            if op=='craft':
                attempts.append(identity)
                raise TimeoutError('No receipt')
            return original(op,args,identity)
        self.game.request=request
        for _ in range(2):
            self.c.submit('craft',dict(recipe='gear',count=1),'Craft')
            self.assertEqual(self.drive()['status'],'blocked')
        self.assertEqual(len(attempts),1)
        self.c.submit('navigate',{'position':dict(x=12,y=0)},'Move')
        self.assertEqual(self.drive()['status'],'completed')

    def test_escape_reroutes_a_blocked_path(self):
        self.game.health=230
        self.game.fail_path=1
        self.c.tick()
        first=self.game.job['target']
        for _ in range(5):self.c.tick()
        self.assertNotEqual(first,self.game.job['target'])
        self.assertFalse(self.c.recovering())
        self.assertFalse(self.c.state['paused'])

    def test_world_and_rollback_mismatch_rejected(self):
        self.game.world='different'
        with self.assertRaisesRegex(RuntimeError,'another world'):Controller(self.game,self.root)
        self.game.world='world';self.game.tick=0
        with self.assertRaisesRegex(RuntimeError,'rolled back'):Controller(self.game,self.root)
    def test_complete_cell_then_smelt(self):
        self.game.inventory['iron-ore']=10;self.c.observation=self.game.request('observe')
        self.c.submit('build_cell',{'entities':[{'item':'stone-furnace','position':{'x':2,'y':0},'inputs':[{'inventory':'fuel','item':'coal','count':5},{'inventory':'crafter_input','item':'iron-ore','count':5}]}],
            'checks':[{'kind':'production','item':'iron-plate','delta':5}]},'Build iron cell')
        self.assertEqual(self.drive()['status'],'completed')
        self.c.submit('collect',{'unit_number':20,'inventory':'crafter_output','item':'iron-plate','count':5},'Collect output')
        self.assertEqual(self.drive()['status'],'completed');self.assertEqual(self.game.inventory['iron-plate'],5)
        self.c.submit('smelt',{'unit_number':20,'ore':'iron-ore','product':'iron-plate','count':3},'Smelt more')
        self.assertEqual(self.drive()['status'],'completed');self.assertEqual(self.game.inventory['iron-plate'],8)
    def test_cell_reservations_reject_insufficient_materials(self):
        with self.assertRaisesRegex(ValueError,'shortages'):
            self.c.submit('build_cell',{'entities':[{'item':'boiler','position':{'x':1,'y':1}}],'checks':[{'kind':'production','item':'iron','delta':1}]},'Power')
        self.assertFalse(self.c.state['active'])
    def test_external_control_ack_and_stale_session(self):
        self.c.state['run_id']='live';self.c.save();send_control('pause',self.root)
        self.assertFalse(apply_control(self.c,self.root));self.assertTrue(self.c.state['paused'])
        send_control('resume',self.root);self.c.state['run_id']='new';apply_control(self.c,self.root);self.assertTrue(self.c.state['paused'])
    def test_skill_schema_rejects_raw_code_and_unverified_plans(self):
        with self.assertRaises(ValueError):compile_skill('eval',{'code':'bad'})
        with self.assertRaises(ValueError):compile_skill('work_order',{'actions':[{'operation':'bootstrap','arguments':{}}],'checks':[]})
        with self.assertRaises(ValueError):compile_skill('navigate',{'position':{'x':float('nan'),'y':0}})
    def test_model_generation_does_not_block_controller_ticks(self):
        release=threading.Event();self.addCleanup(release.set)
        model=Mock();model.decide.side_effect=lambda *a:(release.wait(5) or None)
        self.c.submit('navigate',{'position':{'x':40,'y':0}},'Move')
        settings={**DEFAULTS,'tick_seconds':0}
        started=time.monotonic();loop(self.c,model,'Play',settings,self.root,max_cycles=8)
        self.assertLess(time.monotonic()-started,2)
        self.assertEqual(self.c.state['history'][-1]['status'],'completed');self.assertTrue(model.decide.called)

    def test_controller_lease_blocks_legacy_mutations_but_keeps_viewer_controls(self):
        from factorio_runner.client import Client
        from factorio_runner.locking import file_lock
        client=Client.__new__(Client);client.root=self.root;client.controller=False;client._request=Mock(return_value={'ok':True})
        with file_lock(self.root/'runtime/controller.guard'):
            with self.assertRaisesRegex(RuntimeError,'controller.guard'):client.request('build',{},'other')
            self.assertTrue(client.request('follow',{},'zoom')['ok'])
            client.controller=True;self.assertTrue(client.request('build',{},'owned')['ok'])
    def test_repeated_failed_skill_is_blocked_across_restart(self):
        args={'position':{'x':30,'y':0}}
        for _ in range(2):
            self.game.fail_path=10;self.c.submit('navigate',args,'Move');self.assertEqual(self.drive()['status'],'blocked')
        self.c=Controller(self.game,self.root)
        with self.assertRaisesRegex(ValueError,'failed twice'):self.c.submit('navigate',args,'Move again')
    def test_short_transfer_fails_instead_of_claiming_success(self):
        self.game.entities[20]={'name':'stone-furnace','unit_number':20,'position':{'x':2,'y':0},'inventories':[{'name':'fuel','items':{}},{'name':'crafter_input','items':{}},{'name':'crafter_output','items':{}}]}
        args={'unit_number':20,'inventory':'fuel','item':'coal','count':100}
        with self.assertRaisesRegex(ValueError,'carrying 20'):
            self.c.submit('supply',args,'Supply')
        self.assertFalse(self.c.state['active'])
        self.assertFalse(any(op in ('walk','approach','transfer') for op,_,_ in self.game.calls))
        # Preserve coverage for a real short receipt after a valid preflight.
        self.game.inventory['coal']=100
        self.c.tick()
        self.c.submit('supply',args,'Supply')
        self.game.inventory['coal']=20
        row=self.drive();self.assertEqual(row['status'],'blocked');self.assertIn('Short transfer',row['reason'])
    def test_stall_blocks_and_preserves_result(self):
        self.c.submit('research',{'technology':'automation'},'Research')
        self.c.tick();self.game.tick+=60*91;self.c.tick()
        self.assertEqual(self.c.state['history'][-1]['status'],'blocked')
    def test_pause_cannot_cancel_someone_elses_running_job(self):
        self.game.job={'status':'running','action_id':'external','kind':'mine','remaining':10,'target':{'x':0,'y':0}}
        self.c.pause();self.assertEqual(self.game.job['status'],'running')
    def test_persisted_missing_receipt_isolated_after_restart(self):
        self.c.submit('navigate',{'position':{'x':20,'y':0}},'Move');self.c.tick()
        self.game.receipts.clear()
        self.c=Controller(self.game,self.root)
        self.assertTrue(self.c.recovering())
        self.assertEqual(self.drive()['status'],'blocked')
        self.assertEqual(len(self.c.state['uncertain']),1)
        self.assertFalse(self.c.state['paused'])
    def test_power_requires_working_load_and_sustained_evidence(self):
        generator={'status_name':'working','electric_network_id':9,'fluids':[{'fluid':{'name':'steam','amount':100}}]}
        consumer={'status_name':'no_power','electric_network_id':9,'energy':0}
        original=self.game.request
        def request(op,args=None,identity=None):
            if op=='entity':return copy.deepcopy(generator if args['unit_number']==1 else consumer)
            return original(op,args,identity)
        self.game.request=request
        check={'kind':'power_supply','generator':{'unit_number':1},'consumer':{'unit_number':2}}
        self.c.submit('work_order',{'actions':[{'operation':'rotate','arguments':{'unit_number':1}}],'checks':[check]},'Verify repaired power')
        self.c.tick();self.c.tick();self.assertTrue(self.c.state['active'])
        consumer.update(status_name='working',energy=100)
        consumer['electric_network_id']=10
        self.assertFalse(self.c.check(check)['passed'])
        consumer['electric_network_id']=9
        self.c.tick();self.assertTrue(self.c.state['active'])
        self.c.tick();self.assertTrue(self.c.state['active'])
        self.assertEqual(self.drive()['status'],'completed')

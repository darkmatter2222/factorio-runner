import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from test_autonomy import Game
from factorio_runner.autonomy.controller import Controller
from factorio_runner.autonomy.runtime import loop,DEFAULTS
from factorio_runner.config import write_json


class RecoveryGame(Game):
    def __init__(self):
        super().__init__()
        self.inventory['iron-ore']=3
        self.entities[21]={'name':'stone-furnace','type':'furnace','unit_number':21,'position':{'x':-62,'y':-3},
            'inventories':[{'name':'fuel','items':{}},{'name':'crafter_input','items':{}},{'name':'crafter_output','items':{}}]}
    def request(self,op,args=None,identity=None):
        if op=='resources':
            return {'resources':{'iron-ore':{'nearest':[{'position':{'x':2,'y':0},'name':'iron-ore','amount':100}]}}}
        return super().request(op,args,identity)


class MaterialRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.game=RecoveryGame();self.c=Controller(self.game,self.root)
        self.args={'unit_number':21,'ore':'iron-ore','product':'iron-plate','count':10}
    def test_shortage_rejected_before_walk_or_fuel_with_exact_gather_hint(self):
        with self.assertRaisesRegex(ValueError,'before travel or transfer'):self.c.submit('smelt',self.args,'Make ten plates')
        self.assertFalse(self.c.state['active'])
        self.assertFalse(any(op in ('walk','transfer') for op,_,_ in self.game.calls))
        blocker=self.c.context()['blocker']
        self.assertEqual(blocker['missing'],{'iron-ore':7})
        self.assertEqual(blocker['suggested_skills'][0]['arguments']['count'],7)
        self.game.inventory['iron-ore']=10;self.c.observation=self.game.request('observe')
        self.assertEqual(self.c.context()['blocker']['suggested_skills'][0]['name'],'smelt')
    def test_collect_existing_output_without_requiring_new_ore_or_fuel(self):
        self.game.inventory={'iron-ore':0,'coal':0}
        self.game.entities[21]['inventories'][2]['items']={'iron-plate':10}
        self.c.observation=self.game.request('observe');self.c.submit('smelt',self.args,'Collect existing plates')
        for _ in range(12):
            self.c.tick()
            if not self.c.state['active']:break
        self.assertEqual(self.c.state['history'][-1]['status'],'completed')
        self.assertEqual(self.game.inventory['iron-plate'],10)
        self.assertFalse(any(op=='transfer' and args['direction']=='insert' for op,args,_ in self.game.calls))
    def test_existing_machine_buffers_reduce_required_inputs(self):
        inv=self.game.entities[21]['inventories'];inv[0]['items']={'coal':2};inv[1]['items']={'iron-ore':4};inv[2]['items']={'iron-plate':3}
        self.game.inventory['coal']=0;self.c.observation=self.game.request('observe')
        self.c.submit('smelt',self.args,'Use existing buffers')
        self.assertNotIn('coal',self.c.state['active']['reserved'])
        self.assertLessEqual(self.c.state['active']['reserved'].get('iron-ore',0),3)
    def test_old_partial_transfer_archive_becomes_recovery_context_on_restart(self):
        ident='a'*32
        self.c.state['history']=[{'id':ident,'name':'smelt','status':'blocked','reason':'Short transfer: {"moved":3}'}];self.c.save()
        write_json(self.root/'runtime/skills'/(ident+'.json'),{'name':'smelt','arguments':self.args})
        self.game.inventory['iron-ore']=0;self.game.entities[21]['inventories'][0]['items']={'coal':5};self.game.entities[21]['inventories'][2]['items']={'iron-plate':3}
        recovered=Controller(self.game,self.root)
        self.assertEqual(recovered.context()['blocker']['missing'],{'iron-ore':7})
        self.assertFalse(any(op in ('walk','transfer') for op,_,_ in self.game.calls))
    def test_inspections_and_loaded_guides_survive_other_reads_and_restart(self):
        path=self.root/'docs/playbooks/whole-game.md';path.parent.mkdir(parents=True);path.write_text('Guide facts')
        self.c.inspect('playbook',{'name':'whole_game'})
        self.c.inspect('recipes',{'product':'iron-plate'})
        self.c.inspect('resources',{'name':'iron-ore'})
        restored=Controller(self.game,self.root);memory=restored.context()['inspection_memory']
        self.assertIn('whole_game',memory['loaded_playbooks'])
        self.assertIn('recipes',[r['name'] for r in memory['recent_inspections']])
    def test_repeated_inspection_requests_receive_execution_recovery_mode(self):
        import factorio_runner.autonomy.runtime as runtime
        with self.assertRaises(ValueError):self.c.submit('smelt',self.args,'Make plates')
        requests=[];stop=[False]
        class Worker:
            def __init__(self,model):self.busy=False;self.started=0;self.result=None
            def request(self,goal,context,token):
                requests.append(copy.deepcopy(context));self.busy=True;self.started=runtime.time.monotonic()
                if context['planning']['require_skill']:
                    option=context['planning']['suggested_skills'][0]
                    decision={'kind':'skill','name':option['name'],'arguments':option['arguments'],'public_status':'Gather missing ore'}
                else:decision={'kind':'inspect','name':'observe','arguments':{},'public_status':''}
                self.result=(token,(decision,{}),None)
            def poll(self):
                result=self.result
                if result:self.result=None;self.busy=False
                return result
        with patch.object(runtime,'PlannerWorker',Worker):
            loop(self.c,None,'Play',{**DEFAULTS,'tick_seconds':0},self.root,max_cycles=7)
        recovery=next(c for c in requests if c['planning']['require_skill'])
        self.assertEqual(recovery['blocker']['missing'],{'iron-ore':7})
        self.assertEqual(self.c.state['active']['name'],'gather')

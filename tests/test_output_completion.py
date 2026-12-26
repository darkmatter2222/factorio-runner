"""Regressions for the live five-plate completion and subsequent planning stall."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from factorio_runner.autonomy.controller import Controller
from factorio_runner.config import write_json
from test_material_recovery import RecoveryGame


class IdleFurnaceGame(RecoveryGame):
    def request(self,op,args=None,identity=None):
        result=super().request(op,args,identity)
        if op=='observe':
            for e in self.entities.values():
                if not e['inventories'][1]['items'].get('iron-ore',0):e['status_name']='no_ingredients'
        return result


class OutputCompletionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.game=IdleFurnaceGame();self.c=Controller(self.game,self.root)
        self.args={'unit_number':21,'ore':'iron-ore','product':'iron-plate','count':5}
    def drive(self,c):
        for _ in range(20):
            c.tick()
            if not c.state['active']:return
        self.fail('Task did not finish')
    def test_last_ore_consumed_idle_furnace_collects_five_plates(self):
        inv=self.game.entities[21]['inventories'];inv[0]['items']={'coal':4};inv[2]['items']={'iron-plate':3}
        self.game.inventory['iron-ore']=2;self.c.observation=self.game.request('observe')
        self.c.submit('smelt',self.args,'Finish five plates');self.drive(self.c)
        self.assertEqual(self.c.state['history'][-1]['status'],'completed')
        self.assertEqual(self.game.inventory['iron-plate'],5)
        extracts=[a for op,a,_ in self.game.calls if op=='transfer' and a['direction']=='extract']
        self.assertEqual(len(extracts),1)
        self.assertTrue(any(e['event']=='output_ready' for e in self.c.state['events']))
    def test_complete_output_takes_priority_over_all_idle_statuses(self):
        for status in ('no_ingredients','no_fuel','no_power'):
            with self.subTest(status=status):
                self.game.entities[21]['inventories'][2]['items']={'iron-plate':5}
                original=self.game.request
                def request(op,args=None,identity=None):
                    result=original(op,args,identity)
                    if op=='entity':result['status_name']=status
                    return result
                self.game.request=request
                self.c.observation=self.game.request('observe');self.c.submit('smelt',self.args,'Collect plates')
                self.drive(self.c);self.assertEqual(self.c.state['history'][-1]['status'],'completed')
                self.game.request=original
    def test_incomplete_output_still_reports_real_shortage(self):
        self.game.entities[21]['inventories'][0]['items']={'coal':4}
        self.game.inventory['iron-ore']=5;self.c.observation=self.game.request('observe')
        self.c.submit('smelt',self.args,'Make plates')
        for _ in range(3):self.c.tick()
        self.game.entities[21]['inventories'][1]['items']={}
        self.drive(self.c)
        self.assertEqual(self.c.state['history'][-1]['status'],'blocked')
        self.assertIn('before requested output',self.c.state['history'][-1]['reason'])
    def archive_false_failure(self,pending=None):
        ident='b'*32;signature=hashlib.sha256(json.dumps(['smelt',self.args],sort_keys=True).encode()).hexdigest()
        self.c.state['history']=[{'id':ident,'name':'smelt','status':'blocked','reason':'Machine stopped: no_ingredients'}]
        self.c.state['failures']={signature:2};self.c.save()
        task={'arguments':self.args,'signature':signature}
        if pending:task['pending']=pending
        write_json(self.root/'runtime/skills'/(ident+'.json'),task)
        self.game.entities[21]['inventories'][2]['items']={'iron-plate':5}
        return signature
    def test_restart_recovers_collection_and_retires_only_one_false_failure(self):
        signature=self.archive_false_failure()
        recovered=Controller(self.game,self.root)
        self.assertTrue(recovered.context()['blocker']['ready_to_collect'])
        self.assertEqual(recovered.state['failures'][signature],1)
        recovered.state.pop('blocker');recovered.save()
        recovered=Controller(self.game,self.root)
        self.assertEqual(recovered.state['failures'][signature],1)
        recovered.submit('smelt',self.args,'Collect finished batch');self.drive(recovered)
        self.assertEqual(self.game.inventory['iron-plate'],5)
        self.assertFalse(any(op=='transfer' and a['direction']=='insert' for op,a,_ in self.game.calls))
    def test_recovery_never_overrides_unknown_pending_action(self):
        self.archive_false_failure({'id':'unknown','operation':'transfer'})
        recovered=Controller(self.game,self.root)
        self.assertIsNone(recovered.context()['blocker'])
    def test_unknown_recipe_returns_live_candidates_instead_of_empty_loop(self):
        original=self.game.request
        def request(op,args=None,identity=None):
            if op=='recipes':
                return {} if args else [{'name':'automation-science-pack'},{'name':'iron-plate'}]
            return original(op,args,identity)
        self.game.request=request
        result=self.c.inspect('recipes',{'name':'science-pack-1'})
        self.assertEqual(result['candidate_names'][0],'automation-science-pack')
        self.assertEqual(result['matches'],[])
        self.assertIn('not evidence of a technology lock',result['reason'])

    def test_repeated_bad_queries_back_off_without_pausing_game(self):
        import time
        from types import SimpleNamespace
        from unittest.mock import patch
        import factorio_runner.autonomy.runtime as runtime
        clock=[0.0];requests=[]
        class Worker:
            def __init__(self,model):self.busy=False;self.started=0;self.result=None
            def request(self,goal,context,token):
                self.busy=True;self.started=clock[0];requests.append(clock[0])
                self.result=(token,({'kind':'inspect','name':'recipes','arguments':{'name':'bad-recipe'},'public_status':''},{}),None)
            def poll(self):
                result=self.result;self.result=None
                if result:self.busy=False
                return result
        def sleep(seconds):clock[0]+=seconds
        fake_time=SimpleNamespace(monotonic=lambda:clock[0],time=time.time,sleep=sleep)
        with patch.object(runtime,'PlannerWorker',Worker),patch.object(runtime,'time',fake_time):
            runtime.loop(self.c,None,'Play',{**runtime.DEFAULTS,'tick_seconds':.5},self.root,max_cycles=50)
        self.assertFalse(self.c.state['paused'])
        self.assertGreater(self.game.tick,1000)
        self.assertTrue(any(b-a>=5 for a,b in zip(requests,requests[1:])))
        self.assertTrue(any(e['event']=='planning_retry' for e in self.c.state['events']))
        queries=[a for op,a,_ in self.game.calls if op=='recipes' and a.get('name')=='bad-recipe']
        self.assertEqual(len(queries),2)
        self.assertFalse(any(op in ('walk','transfer','craft','mine') for op,_,_ in self.game.calls))

    def test_recovered_output_requests_execution_on_first_model_turn(self):
        from unittest.mock import patch
        import factorio_runner.autonomy.runtime as runtime
        self.archive_false_failure();recovered=Controller(self.game,self.root);requests=[]
        class Worker:
            def __init__(self,model):self.busy=False;self.started=0
            def request(self,goal,context,token):
                requests.append(context);self.busy=True;self.started=runtime.time.monotonic()
            def poll(self):return None
        with patch.object(runtime,'PlannerWorker',Worker):
            runtime.loop(recovered,None,'Play',{**runtime.DEFAULTS,'tick_seconds':0},self.root,max_cycles=1)
        self.assertTrue(requests[0]['planning']['require_skill'])
        self.assertEqual(requests[0]['planning']['suggested_skills'][0]['name'],'smelt')

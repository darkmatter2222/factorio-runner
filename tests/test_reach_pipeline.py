"""Regression paths with actual Lua bridge code and distance-constrained simulated movement."""
import copy
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from test_autonomy import Game
import test_bridge as bridge_fixture
from factorio_runner.autonomy.controller import Controller
from factorio_runner.rcon import Rcon,BridgeRejected


@unittest.skipUnless(bridge_fixture.LuaRuntime,'Install .[test] for Lua bridge tests')
class ReachBridgeTests(unittest.TestCase):
    def setUp(self):
        self.fixture=bridge_fixture.BridgeTests();self.fixture.setUp();self.lua=self.fixture.lua;self.call=self.fixture.call
        self.lua.execute('''
        force.chart=function() end
        char.position={x=-58.828125,y=-0.11328125};char.reach_distance=6;char.resource_reach_distance=2.7
        entity.surface=surface;entity.name='iron-ore';entity.type='resource';entity.position={x=-60.5,y=-3.5}
        entity.bounding_box={left_top={x=-61,y=-4},right_bottom={x=-60,y=-3}}
        char.can_reach_entity=function(e)
          local dx=char.position.x-e.position.x;local dy=char.position.y-e.position.y
          return dx*dx+dy*dy<=2.7*2.7
        end
        char.update_selected_entity=function() char.selected=entity end
        entity.prototype={mineable_properties={products={{name='iron-ore',type='item',amount=1}}}}
        char.get_item_count=function() return ore or 0 end
        ore=0;inv.get_contents=function() return {{name='iron-ore',count=ore,quality='normal'}} end
        ''')
    def test_reported_corner_is_not_an_acceptable_resource_approach(self):
        result=self.call('approach',{'name':'iron-ore','position':{'x':-60.5,'y':-3.5}})['result']
        target=result['target'];self.assertLessEqual(math.dist((target['x'],target['y']),(-60.5,-3.5)),2.1)
        self.assertNotEqual(target,{'x':-58.5,'y':-1.5})
    def test_exhausted_path_outside_reach_is_blocked_not_done(self):
        self.call('approach',{'unit_number':20})
        self.lua.execute("events[2]({id=9,path={}});game.tick=101;events[1]()")
        job=self.call('job')['result']
        self.assertEqual(job['status'],'blocked');self.assertEqual(job['reason'],'approach_out_of_reach')
    def test_reach_rejection_is_typed_and_receipted_without_mining(self):
        reply=self.call('mine',{'unit_number':20,'ticks':120},'mine-outside')
        self.assertFalse(reply['ok']);self.assertEqual(reply['error_code'],'out_of_reach')
        receipt=self.call('action_status',{'id':'mine-outside'})['result']
        self.assertEqual(receipt['outcome'],'not_started');self.assertEqual(receipt['status'],'failed')
        self.assertIsNone(self.lua.globals().storage.runner.job)
    def test_target_change_cannot_mine_a_building(self):
        self.lua.execute('''
        char.position=entity.position
        char.update_selected_entity=function() char.selected={name='lab'} end
        ''')
        self.assertTrue(self.call('mine',dict(unit_number=20))['ok'])
        self.lua.execute('assert(char.selected==entity);events[1]();char.selected={name="lab"};events[1]()')
        self.assertEqual(self.call('job')['result']['reason'],'mining_selection_mismatch')
        self.assertFalse(self.lua.globals().char.mining_state.mining)

    def test_survey_is_local_to_generated_chunks_and_surface(self):
        self.lua.execute('''
        game.players={};game.tick=120;surface.index=1
        force.is_chunk_charted=function() return false end
        surface.is_chunk_generated=function(chunk) return chunk[2]==0 end
        events[1]()
        ''')
        def visible(x,y):
            return self.call('inspect',dict(name='iron-ore',position=dict(x=x,y=y)))['ok']
        self.assertTrue(visible(-59,1))
        self.assertFalse(visible(-59,-1))
        self.assertFalse(visible(1000,1))
        self.lua.execute('surface.index=2')
        self.assertFalse(visible(-59,1))

    def test_controller_to_real_lua_bridge_approaches_then_mines(self):
        fixture=self.fixture
        class Adapter:
            def request(self,operation,args=None,identity=None):
                if operation=='observe':
                    fixture.lua.execute('''
                    for _=1,30 do
                      game.tick=game.tick+1
                      local j=storage.runner.job
                      if j and j.status=='running' and j.kind=='walk' and not j.path then
                        events[2]({id=j.path_id,path={{position=j.target}}})
                      end
                      if char.walking_state and char.walking_state.walking then
                        local angle=char.walking_state.direction/2*math.pi/4
                        char.position={x=char.position.x+math.sin(angle)*0.15,y=char.position.y-math.cos(angle)*0.15}
                      end
                      if char.mining_state and char.mining_state.mining then ore=ore+1 end
                      events[1]()
                    end
                    ''')
                reply=fixture.call(operation,args,identity or 'read')
                if not reply['ok']:raise BridgeRejected(reply['error'],reply.get('error_code'),reply.get('outcome'))
                return reply['result']
        with tempfile.TemporaryDirectory() as root:
            controller=Controller(Adapter(),root)
            controller.submit('gather',{'resource':'iron-ore','position':{'x':-60.5,'y':-3.5},'count':2},'Mine actual reachable ore')
            for _ in range(80):
                controller.tick()
                if not controller.state['active']:break
            self.assertEqual(controller.state['history'][-1]['status'],'completed',controller.state['history'])
            self.assertFalse(controller.state['paused']);self.assertEqual(self.lua.globals().ore,2)
            self.assertEqual(self.call('job')['result']['reason'],'inventory_target')


class RejectionRecoveryTests(unittest.TestCase):
    def test_rcon_preserves_typed_rejection_metadata(self):
        client=Rcon('unused',1,'unused')
        with patch.object(client,'command',return_value=json.dumps({'ok':False,'error':'Out of reach','error_code':'out_of_reach','outcome':'not_started'})):
            with self.assertRaises(BridgeRejected) as caught:client.call({'op':'mine'})
        self.assertEqual(caught.exception.code,'out_of_reach')
        self.assertEqual(caught.exception.outcome,'not_started')
    def test_known_mining_precondition_repositions_with_new_id_and_preserves_failed_receipt(self):
        game=Game();original=game.request;failed=[];events=[]
        def request(op,args=None,identity=None):
            if op=='mine' and not failed:
                failed.append(identity);game.receipts[identity]={'status':'failed','error_code':'out_of_reach','outcome':'not_started'}
                raise BridgeRejected('Out of reach','out_of_reach','not_started')
            return original(op,args,identity)
        game.request=request
        with tempfile.TemporaryDirectory() as root:
            c=Controller(game,root,events.append);c.submit('gather',{'resource':'iron-ore','position':{'x':1,'y':0},'count':2},'Gather')
            for _ in range(30):
                c.tick()
                if not c.state['active']:break
            self.assertEqual(c.state['history'][-1]['status'],'completed');self.assertFalse(c.state['paused'])
            self.assertEqual(game.receipts[failed[0]]['status'],'failed')
            mine_ids=[i for op,_,i in game.calls if op=='mine'];self.assertNotIn(failed[0],mine_ids)
            self.assertTrue(any(e['event']=='interaction_recovery' for e in events))
    def test_unverified_rejection_is_quarantined(self):
        for typed in (False,True):
            game=Game();original=game.request
            def request(op,args=None,identity=None):
                if op=='mine':raise BridgeRejected('Failure','out_of_reach' if typed else None,'not_started' if typed else None)
                return original(op,args,identity)
            game.request=request
            with tempfile.TemporaryDirectory() as root:
                c=Controller(game,root);c.submit('gather',{'resource':'iron-ore','position':{'x':1,'y':0},'count':2},'Gather')
                c.tick();c.tick()
                self.assertTrue(c.recovering())
                for _ in range(4):c.tick()
                self.assertFalse(c.state['paused'])
                self.assertEqual(len(c.state['uncertain']),1)
                self.assertEqual(c.state['history'][-1]['status'],'blocked')
    def test_false_arrival_does_not_advance_to_mining(self):
        game=Game();original=game.request
        def request(op,args=None,identity=None):
            if op=='approach':
                game.job={'status':'done','action_id':identity}
                return {'status':'running'}
            if op=='entity':return {'name':'iron-ore','position':{'x':1,'y':0},'reachable':False}
            return original(op,args,identity)
        game.request=request
        with tempfile.TemporaryDirectory() as root:
            c=Controller(game,root);c.submit('gather',{'resource':'iron-ore','position':{'x':1,'y':0},'count':2},'Gather')
            for _ in range(5):
                c.tick()
                if not c.state['active']:break
            self.assertEqual(c.state['history'][-1]['status'],'blocked')
            self.assertFalse(any(op=='mine' for op,_,_ in game.calls))
    def test_transfer_rejection_reapproaches_without_duplicate_insert(self):
        game=Game();game.entities[20]={'name':'stone-furnace','unit_number':20,'position':{'x':2,'y':0},
            'inventories':[{'name':'fuel','items':{}},{'name':'crafter_input','items':{}},{'name':'crafter_output','items':{}}]}
        original=game.request;failed=[]
        def request(op,args=None,identity=None):
            if op=='transfer' and not failed:
                failed.append(identity);game.receipts[identity]={'status':'failed','error_code':'out_of_reach','outcome':'not_started'}
                raise BridgeRejected('Out of reach','out_of_reach','not_started')
            return original(op,args,identity)
        game.request=request
        with tempfile.TemporaryDirectory() as root:
            c=Controller(game,root);c.submit('supply',{'unit_number':20,'inventory':'fuel','item':'coal','count':5},'Fuel furnace')
            for _ in range(20):
                c.tick()
                if not c.state['active']:break
            self.assertEqual(c.state['history'][-1]['status'],'completed')
            self.assertEqual(game.inventory['coal'],15)
            self.assertEqual(game.entities[20]['inventories'][0]['items']['coal'],5)
    def test_repeated_known_reach_rejection_is_bounded(self):
        game=Game();original=game.request;attempts=[]
        def request(op,args=None,identity=None):
            if op=='mine':
                attempts.append(identity);game.receipts[identity]={'status':'failed','error_code':'out_of_reach','outcome':'not_started'}
                raise BridgeRejected('Out of reach','out_of_reach','not_started')
            return original(op,args,identity)
        game.request=request
        with tempfile.TemporaryDirectory() as root:
            c=Controller(game,root);c.submit('gather',{'resource':'iron-ore','position':{'x':1,'y':0},'count':2},'Gather')
            for _ in range(25):
                c.tick()
                if not c.state['active']:break
            self.assertEqual(len(attempts),3);self.assertEqual(len(set(attempts)),3)
            self.assertEqual(c.state['history'][-1]['status'],'blocked')
    def test_session_id_remains_consistent_from_resume_into_loop(self):
        from factorio_runner.autonomy.runtime import loop,DEFAULTS
        events=[]
        with tempfile.TemporaryDirectory() as root:
            c=Controller(Game(),root,events.append,run_id='one-session');c.resume();c.pause('Test pause')
            loop(c,None,'Play',{**DEFAULTS,'tick_seconds':0},root,max_cycles=1,run_id='one-session')
        self.assertEqual({e['run_id'] for e in events},{'one-session'})
    def test_restart_reconciles_persisted_known_rejection_before_retry(self):
        game=Game()
        with tempfile.TemporaryDirectory() as root:
            c=Controller(game,root);c.submit('gather',{'resource':'iron-ore','position':{'x':1,'y':0},'count':2},'Gather');c.tick()
            a=c.state['active'];a['sequence']+=1;identity=a['id']+'-'+str(a['sequence'])
            a['pending']={'id':identity,'operation':'mine','arguments':{'name':'iron-ore','position':{'x':1,'y':0},'ticks':600,'item':'iron-ore','count':2},
                          'receipt':{'reach_rejected':True,'failed_action_id':identity,'error':'Out of reach'}}
            game.receipts[identity]={'status':'failed','error_code':'out_of_reach','outcome':'not_started'};c.save()
            c=Controller(game,root)
            for _ in range(20):
                c.tick()
                if not c.state['active']:break
            self.assertEqual(c.state['history'][-1]['status'],'completed')
            self.assertEqual(game.receipts[identity]['status'],'failed')

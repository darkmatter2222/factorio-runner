import tempfile
import unittest
from unittest.mock import patch

from factorio_runner.autonomy import runtime
from factorio_runner.autonomy.controller import Controller
from factorio_runner.autonomy.preflight import ore_target
from factorio_runner.autonomy.prerequisites import next_step
from factorio_runner.rcon import BridgeRejected
from test_autonomy import Game
from test_prerequisites import Factory, InspectionLoop, recipe


class LiveChecks(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.game=Game()
        self.c=Controller(self.game,tmp.name)
        self.original=self.game.request

    def drive(self):
        for _ in range(45):
            self.c.tick()
            if not self.c.state['active']:
                self.assertEqual(self.c.state['history'][-1]['status'],'completed',self.c.state['history'])
                return
        self.fail('skill stalled')

    def test_ore_retarget_before_travel_and_after_depletion(self):
        empty={'x':0.5,'y':0.5}
        first={'x':1.5,'y':0.5}
        second={'x':2.5,'y':0.5}
        def request(op,args=None,identity=None):
            target=first if self.game.inventory['iron-ore']==0 else second
            if op=='entity':
                if args['position']!=target:
                    raise BridgeRejected('Entity missing or changed; observe again','precondition','not_started')
                return {'name':'iron-ore','position':target,'amount':4}
            if op=='resources':
                return {'resources':{'iron-ore':{'nearest':[{'name':'iron-ore','position':target,'amount':4}]}}}
            return self.original(op,args,identity)
        self.game.request=request
        self.c.submit('gather',{'resource':'iron-ore','position':empty,'count':8},'Get ore')
        self.drive()
        for operation in ('approach','mine'):
            positions=[a['position'] for op,a,_ in self.game.calls if op==operation]
            self.assertEqual(positions,[first,second])
        self.assertEqual(self.game.inventory['iron-ore'],8)

    def test_stale_tile_cannot_send_character_to_distant_or_wrong_resource(self):
        def request(op,args=None,identity=None):
            if op=='entity':raise BridgeRejected('Entity missing or changed; observe again','precondition','not_started')
            if op=='resources':
                return {'resources':{'iron-ore':{'nearest':[
                    {'name':'copper-ore','position':{'x':1,'y':1},'amount':100},
                    {'name':'iron-ore','position':{'x':99,'y':0},'amount':100}]}}}
            return self.original(op,args,identity)
        self.game.request=request
        with self.assertRaisesRegex(ValueError,'No live iron-ore'):
            self.c.submit('gather',{'resource':'iron-ore','position':{'x':0,'y':0},'count':8},'Get ore')
        self.assertFalse(self.c.state['active'])
        self.assertFalse(any(i for _,_,i in self.game.calls))

    def test_nearby_patch_prefers_tile_that_can_finish_batch(self):
        def request(op,args=None,identity=None):
            if op=='entity':return {'name':'iron-ore','amount':2}
            if op=='resources':
                return {'resources':{'iron-ore':{'nearest':[
                    {'name':'iron-ore','position':{'x':1,'y':0},'amount':2},
                    {'name':'iron-ore','position':{'x':2,'y':0},'amount':107}]}}}
        self.game.request=request
        self.assertEqual(ore_target(self.game,'iron-ore',{'x':1,'y':0},20),{'x':2,'y':0})

    def test_resource_alias_has_single_unambiguous_meaning(self):
        self.c.inspect('resources',{'resource':'iron-ore','radius':8})
        self.assertEqual(self.game.calls[-1][:2],('resources',{'name':'iron-ore','radius':8}))
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            self.c.inspect('resources',{'name':'coal','resource':'iron-ore'})

    def test_far_machine_hands_final_leg_to_approach(self):
        self.game.entities[42]={'unit_number':42,'name':'lab','position':{'x':110,'y':0},
                                'inventories':[{'name':'lab_input','items':{}},{'name':'extra','items':{}},{'name':'extra2','items':{}}]}
        args={'unit_number':42,'inventory':'lab_input','item':'automation-science-pack','count':1}
        with self.assertRaisesRegex(ValueError,'carrying 0'):
            self.c.submit('supply',args,'Supply')
        with self.assertRaisesRegex(ValueError,'requested 1'):
            self.c.submit('collect',args,'Collect')
        self.assertFalse(any(i for _,_,i in self.game.calls))
        self.game.inventory['automation-science-pack']=1
        self.c.tick()
        self.c.submit('supply',args,'Supply')
        self.drive()
        self.assertEqual([a['position'] for op,a,_ in self.game.calls if op=='walk'],[{'x':48,'y':0}])
        self.assertEqual([a['unit_number'] for op,a,_ in self.game.calls if op=='approach'],[42])

    def test_locked_recipe_inside_order_rejected_before_first_walk(self):
        with self.assertRaisesRegex(ValueError,'automation-science-pack'):
            self.c.submit('work_order',{'actions':[
                {'operation':'walk','arguments':{'position':{'x':80,'y':1}}},
                {'operation':'craft','arguments':{'recipe':'automation-science-pack','count':1}}],
                'checks':[{'kind':'inventory','item':'automation-science-pack','minimum':1}]},'Invalid')
        self.assertFalse(any(i for _,_,i in self.game.calls))


class PlanningTests(unittest.TestCase):
    def test_recycling_products_do_not_lock_ore_or_create_supply_cycles(self):
        from factorio_runner.factory_plan import material_plan
        game=Factory()
        reverse=recipe('copper-ore',{'copper-ore':1},category='recycling')
        reverse['name']='copper-ore-recycling'
        for enabled in (False,True):
            reverse['enabled']=enabled
            plan=material_plan('copper-plate',5,game.recipes+[reverse],{})
            self.assertEqual(plan['shortages'],{'copper-ore':5})
            self.assertEqual(plan['blocked'],[])
        locked=recipe('part',{'copper-plate':1})
        locked['enabled']=False
        self.assertEqual(material_plan('part',1,[locked],{})['blocked'][0]['reason'],'recipe_locked')

    def test_plate_trigger_uses_measured_production_not_inventory(self):
        game=Factory()
        game.tech[1]['trigger']=dict(type='craft-item',item='iron-plate',count=50)
        game.inventory.update({'iron-ore':3,'iron-plate':100})
        with tempfile.TemporaryDirectory() as root:
            c=Controller(game,root)
            c.observation['production']={'iron-plate':47}
            task=next_step(c)
            self.assertEqual(task['remaining'],3)
            self.assertEqual(task['step']['name'],'smelt')
            self.assertEqual(task['step']['arguments']['count'],3)
            c.observation['production']['iron-plate']=50
            self.assertNotIn('step',next_step(c))

    def test_actual_model_request_includes_lock_cost_and_bounded_preparation(self):
        game=Factory()
        game.inventory['iron-plate']=20
        game.inventory.update({'copper-plate':10, 'lab':3})
        game.tech[1]['effects']=[{'type':'unlock-recipe','recipe':'automation-science-pack'}]
        pack=recipe('automation-science-pack',{'copper-plate':1,'iron-gear-wheel':1})
        pack['enabled']=False
        game.recipes.append(pack)
        requests=[]
        class Capture(InspectionLoop):
            def request(self,goal,context,token):
                requests.append(context['planning'])
                super().request(goal,context,token)
        with tempfile.TemporaryDirectory() as root,patch.object(runtime,'PlannerWorker',Capture):
            c=Controller(game,root)
            c.state['trigger_attempts']={'automation-science-pack':{'item':'lab','recipe':'lab','method':'player','credited':False}}
            c.state['steam_plant']={'status':'awaiting_load','lab':42}
            runtime.loop(c,None,'[rocket-prerequisites]',{**runtime.DEFAULTS,'tick_seconds':0},root,max_cycles=1)
            planning=requests[0]
            hints=planning['crafting']
            self.assertEqual(hints['direct_crafts']['iron-gear-wheel'],10)
            self.assertNotIn('automation-science-pack',hints['direct_crafts'])
            self.assertNotIn('lab',hints['direct_crafts'])
            self.assertIn('automation-science-pack',hints['locked_by_trigger'])
            self.assertEqual(planning['prerequisite']['step']['arguments'],{'recipe':'iron-gear-wheel','count':10})
            game.inventory['iron-gear-wheel']=10
            c.tick()
            self.assertNotIn('step',next_step(c))
            self.assertFalse(game.tech[1]['researched'])
            # Full batch, sole gate uncredited. No fresh Qwen request can
            # repurpose the reserved plates for another cable batch.
            requests.clear()
            runtime.loop(c,None,'[rocket-prerequisites]',{**runtime.DEFAULTS,'tick_seconds':0},root,max_cycles=20)
            self.assertEqual(requests,[])
            self.assertEqual(game.inventory['copper-plate'],10)
            self.assertFalse(c.state['paused'])
            game.tech[1]['researched']=True
            runtime.loop(c,None,'[rocket-prerequisites]',{**runtime.DEFAULTS,'tick_seconds':0},root,max_cycles=2)
            self.assertTrue(requests)

"""Replay the shore stall with real Lua bridge code and simulated engine objects."""
import tempfile
import unittest
from pathlib import Path

import test_bridge
from test_prerequisites import Factory, run_loop
from factorio_runner.autonomy.controller import Controller
from factorio_runner.autonomy.prerequisites import next_step
from factorio_runner.autonomy.steam import template
from factorio_runner.autonomy.layout import validate_layout
from factorio_runner.rcon import BridgeRejected

GEOMETRY = """
char.reach_distance=10
local function part(name,kind,w,h,bx,by)
  local p={name=name,type=kind,tile_width=w,tile_height=h,fluidbox_prototypes={},
           collision_box={left_top={x=-bx,y=-by},right_bottom={x=bx,y=by}}}
  prototypes.item[name]={place_result=p}
  return p
end
local function port(x,y,d,flow)
  return {direction=d,flow_direction=flow or 'input-output',connection_type='normal',
          connection_category={'default'},
          positions={{x=x,y=y},{x=-y,y=x},{x=-x,y=-y},{x=y,y=-x}}}
end
local pump=part('offshore-pump','offshore-pump',1,1,.6,.5)
pump.fluidbox_prototypes={{index=1,pipe_connections={port(0,0,8,'output')}}}
local boiler=part('boiler','boiler',3,2,1.29,.79)
boiler.fluidbox_prototypes={
  {index=1,filter={name='water'},pipe_connections={port(-1,.5,12),port(1,.5,4)}},
  {index=2,filter={name='steam'},pipe_connections={port(0,-.5,0,'output')}}}
local engine=part('steam-engine','generator',3,5,1.25,2.35)
engine.fluidbox_prototypes={{index=1,filter={name='steam'},pipe_connections={port(0,-2,0),port(0,2,8)}}}
local pipe=part('pipe','pipe',1,1,.29,.29)
pipe.fluidbox_prototypes={{index=1,pipe_connections={port(0,0,0),port(0,0,4),port(0,0,8),port(0,0,12)}}}
local pole=part('small-electric-pole','electric-pole',1,1,.15,.15)
pole.get_supply_area_distance=function() return 2.5 end
pole.get_max_wire_distance=function() return 7.5 end
part('lab','lab',3,3,1.2,1.2).electric_energy_source_prototype={}
surface.create_entity=function() error('Construction during projection') end
surface.can_place_entity=function(spec)
  if blocked or spec.position.y<0 then return false end
  return not (spec.name=='offshore-pump' and spec.position.x==0.5)
end
"""


class Plant(Factory):
    def __init__(self,bridge):
        super().__init__()
        self.bridge=bridge
        self.inventory.update({'lab':2,'boiler':1,'steam-engine':1,'offshore-pump':1,
                               'pipe':6,'small-electric-pole':4,'coal':7})
        self.next_unit=80
        self.credit=False
        self.live_load=False

    def request(self,op,args=None,identity=None):
        args=args or {}
        if op=='build_sites':
            return {'sites':[{'position':{'x':x,'y':.5},'direction':0} for x in (.5,9.5)]}
        if op=='layout':
            reply=self.bridge.call(op,args)
            if not reply['ok']:raise BridgeRejected(reply['error'])
            return reply['result']
        result=super().request(op,args,identity)
        if op=='observe':
            result.update(steam_layout=True,shore_survey=True,player_trigger=True,trigger_craft_available=True)
            result['diagnostics']['blockers'].append({'type':'lab','unit_number':22,'status':'no_power'})
        if op=='entity' and result['name'] in ('steam-engine','lab'):
            result.update(electric_network_id=4,force='player',energy=100,status_name='working' if self.live_load else 'no_research_in_progress')
            if result['name']=='steam-engine':result['fluids']=[{'fluid':{'name':'steam','amount':40}}]
            else:result['inventories']=[{'name':'lab_input','items':{}}]
        return result


@unittest.skipUnless(test_bridge.LuaRuntime,'Install test extras')
class SteamTests(unittest.TestCase):
    def setUp(self):
        self.b=test_bridge.BridgeTests()
        self.b.setUp()
        self.b.lua.execute(GEOMETRY)
        self.game=Plant(self.b)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.c=Controller(self.game,self.root)
        self.c.state.update(shore_survey={'position':{'x':.5,'y':.5},'stand':{'x':.5,'y':.5},'direction':0},
            trigger_attempts={'automation-science-pack':{'item':'lab','recipe':'lab','method':'associated','credited':False}})

    def test_both_mirrors_all_rotations_with_and_without_pipes(self):
        for d in (0,4,8,12):
            for side in (-1,1):
                for length in (0,2,4):
                    with self.subTest(direction=d,side=side,length=length):
                        entries=template({'position':{'x':50.5,'y':50.5},'direction':d},side,length)
                        result=self.game.request('layout',{'entities':entries,'access':True})
                        validate_layout(result['nodes'],power=True)
                        x,y=(result['stand'][k] for k in ('x','y'))
                        for node in result['nodes']:
                            l,t,r,b=node['bounds']
                            self.assertFalse(l-1.34<x<r+1.34 and t-1.34<y<b+1.34)
        self.assertEqual(self.b.g.consumed,0)

    def test_old_occupied_pump_site_resurvey_build_and_no_duplicate_after_restart(self):
        run_loop(self.c,cycles=45)
        plant=self.c.state['steam_plant']
        self.assertEqual(plant['status'],'awaiting_load')
        self.assertEqual(len(plant['members']),5)
        builds=[a for op,a,_ in self.game.calls if op=='build']
        self.assertEqual(builds[0]['position']['x'],9.5)
        self.assertEqual(self.game.entities[plant['boiler']]['inventories'][0]['items']['coal'],5)
        self.assertNotEqual(self.game.position,builds[0]['position'])
        again=Controller(self.game,self.root)
        self.assertNotEqual(next_step(again).get('mode'),'steam installation')
        self.assertEqual(len(builds),5)

    def test_sustained_demand_after_installation_and_restart(self):
        task=next_step(self.c)
        self.c.submit('power_cell',task['step']['arguments'],'Install',prerequisite=task)
        for _ in range(50):
            self.c.tick()
            if not self.c.state['active']:break
        plant=self.c.state['steam_plant']
        self.assertEqual(plant['status'],'awaiting_load')
        self.game.tech=[{'name':'automation','enabled':True,'researched':False,'research_mode':'science'}]
        self.c.submit('research',{'technology':'automation'},'Research')
        self.game.live_load=True
        for _ in range(4):self.c.tick()
        self.assertEqual(plant['status'],'awaiting_load')
        self.game.live_load=False
        self.c.tick()
        self.game.live_load=True
        for _ in range(5):self.c.tick()
        self.assertEqual(plant['status'],'verified')
        self.assertEqual(Controller(self.game,self.root).state['steam_plant']['status'],'verified')

    def test_preflight_is_repeated_and_no_partial_build_if_site_changes(self):
        task=next_step(self.c)
        self.assertEqual(task['mode'],'steam installation')
        self.b.lua.execute('blocked=true')
        with self.assertRaisesRegex(ValueError,'placement blocked'):
            self.c.submit('power_cell',task['step']['arguments'],'changed',prerequisite=task)
        self.assertFalse(any(op in ('walk','build','transfer') for op,_,_ in self.game.calls))
        self.assertNotEqual(next_step(self.c).get('mode'),'steam installation')

    def test_change_during_walk_blocks_before_consuming_pump(self):
        task=next_step(self.c)
        self.c.submit('power_cell',task['step']['arguments'],'Install',prerequisite=task)
        self.b.lua.execute('blocked=true')
        for _ in range(15):
            self.c.tick()
            if not self.c.state['active']:break
        self.assertEqual(self.c.state['history'][-1]['status'],'blocked')
        self.assertEqual(self.game.inventory['offshore-pump'],1)
        self.assertFalse(any(op=='build' for op,_,_ in self.game.calls))
        self.assertNotIn('steam_plant',self.c.state)
        self.assertFalse(self.c.state['paused'])

    def test_one_real_player_method_after_association_did_not_credit(self):
        self.c.state['steam_plant']={'status':'awaiting_load'}
        run_loop(self.c,cycles=240)
        crafts=[args for op,args,_ in self.game.calls if op=='craft' and args.get('player_craft')]
        self.assertEqual(crafts,[{'recipe':'lab','count':1,'trigger_technology':'automation-science-pack','player_craft':True}])
        record=self.c.state['trigger_attempts']['automation-science-pack']
        self.assertFalse(record['credited'])
        self.assertEqual(record['method'],'player')
        self.assertNotIn('step',next_step(Controller(self.game,self.root)))

    def test_previous_player_attempt_allows_only_one_locked_followup(self):
        self.c.state['steam_plant']={'status':'awaiting_load'}
        self.c.state['trigger_attempts']['automation-science-pack']['method']='player'
        original=self.game.request
        def request(op,*args):
            result=original(op,*args)
            if op=='observe':result['locked_player_trigger']=True
            return result
        self.game.request=request
        run_loop(self.c,cycles=240)
        run_loop(Controller(self.game,self.root),cycles=40)
        crafts=[args for op,args,_ in self.game.calls if op=='craft' and args.get('locked_player')]
        self.assertEqual(crafts,[dict(recipe='lab',count=1,trigger_technology='automation-science-pack',
                                      player_craft=True,locked_player=True)])
        self.assertEqual(self.c.state['trigger_attempts']['automation-science-pack']['method'],'locked_player')
        self.assertTrue(next_step(self.c)['waiting_for_credit'])

    def test_energized_lab_receives_live_pack_shortfall(self):
        self.c.state['steam_plant']={'lab':81,'generator':80,'status':'awaiting_load'}
        self.game.entities[81]={'unit_number':81,'name':'lab'}
        self.game.tech[1]['researched']=True
        self.game.tech[0].update(research_mode='science',ingredients=[{'name':'automation-science-pack','amount':1}],count=10)
        self.c.observation['character']['inventory']['automation-science-pack']=4
        self.assertEqual(next_step(self.c)['step'],{'name':'supply','arguments':{
            'unit_number':81,'inventory':'lab_input','item':'automation-science-pack','count':4}})


@unittest.skipUnless(test_bridge.LuaRuntime,'Install test extras')
class PlayerCraftTests(unittest.TestCase):
    def setUp(self):
        self.b=test_bridge.BridgeTests()
        self.b.setUp()
        self.args={**self.b.trigger_fixture(),'player_craft':True}
        self.b.lua.execute("""
        viewer.valid=true
        defines.controllers.spectator=2;defines.controllers.character=1
        game.get_player=function(i) assert(i==7);return viewer end
        storage.runner.viewer_zoom={[7]=2}
        viewer.exit_cutscene=function()
          viewer.character=viewer.cutscene_character;viewer.cutscene_character=nil
          viewer.controller_type=viewer.character and 1 or 2
          events[6]({player_index=7})
        end
        viewer.set_controller=function(spec)
          if spec.type==1 then
            assert(spec.character==char)
            viewer.character=char;char.player=viewer
          elseif spec.type==3 then
            assert(spec.start_zoom==2 and spec.waypoints[1].target==char)
            viewer.cutscene_character=viewer.character;viewer.character=nil
          else
            assert(spec.type==2)
            viewer.character=nil;char.player=nil
          end
          viewer.controller_type=spec.type
        end
        viewer.begin_crafting=function(spec)
          if viewer.controller_type~=1 or viewer.character~=char then error('No manual crafter.') end
          crafted=crafted+spec.count;char.crafting_queue={{recipe=spec.recipe}};return spec.count
        end
        """)

    def test_camera_kept_and_actor_released_without_faking_unlock(self):
        for _ in range(2):
            reply=self.b.call('craft',self.args)
            self.assertTrue(reply['ok'],reply)
        self.assertEqual(self.b.g.crafted,1)
        self.assertEqual(self.b.g.viewer.controller_type,3)
        self.b.lua.execute('char.crafting_queue={};events[1]()')
        self.assertIsNone(self.b.g.char.player)
        self.assertEqual(self.b.g.viewer.controller_type,3)
        self.assertFalse(self.b.g.force.technologies.red.researched)

    def test_zero_queued_restores_spectator_camera(self):
        self.b.lua.execute("viewer.begin_crafting=function() return 0 end")
        reply=self.b.call('craft',self.args)
        self.assertFalse(reply['ok'])
        self.assertEqual(reply['outcome'],'not_started')
        self.assertIsNone(self.b.g.char.player)
        self.assertEqual(self.b.g.viewer.controller_type,3)

    def test_camera_failure_after_queue_must_not_replay_craft(self):
        self.b.lua.execute("""
        local switch=viewer.set_controller
        viewer.set_controller=function(spec)
          if spec.type==3 and viewer.character then error('Camera unavailable') end
          switch(spec)
        end
        """)
        for _ in range(2):
            reply=self.b.call('craft',self.args)
            self.assertFalse(reply['ok'])
            self.assertNotIn('outcome',reply)
        self.assertEqual(self.b.g.crafted,1)
        self.assertIsNone(self.b.g.char.player)
        self.assertEqual(self.b.g.viewer.controller_type,3)

    def test_cancel_or_disconnect_detaches_ai(self):
        for event in ('viewer.exit_cutscene()','events[5]({player_index=7})'):
            with self.subTest(event=event):
                self.assertTrue(self.b.call('craft',self.args,event)['ok'])
                self.b.lua.execute(event)
                self.assertIsNone(self.b.g.char.player)
                self.assertEqual(self.b.g.viewer.controller_type,2)
                self.b.lua.execute('viewer.controller_type=3;char.crafting_queue={}')

    def test_failed_queue_releases_camera_and_keeps_unknown_receipt(self):
        self.b.lua.execute("viewer.begin_crafting=function() error('engine failure') end")
        reply=self.b.call('craft',self.args)
        self.assertFalse(reply['ok'])
        self.assertNotIn('outcome',reply)
        self.assertIsNone(self.b.g.char.player)
        self.assertEqual(self.b.g.viewer.controller_type,3)


    def locked_setup(self):
        self.args.update(locked_player=True, trigger_technology='automation-science-pack')
        self.b.lua.execute('''
        force.technologies['automation-science-pack']=force.technologies.red
        defines.input_action={walk=1,craft=2}
        viewer.admin=false
        original={valid=true,add_player=function(p) p.permission_group=original end}
        viewer.permission_group=original
        group={valid=true,players={},denied={}}
        group.set_allows_action=function(id,value) group.denied[id]=not value end
        group.allows_action=function(id) return not group.denied[id] end
        group.add_player=function(p) p.permission_group=group end
        group.destroy=function() group.valid=false end
        game.permissions={create_group=function() return group end}
        ''')

    def test_locked_queue_releases_on_completion_timeout_and_disconnect(self):
        for event in ['char.crafting_queue={};events[1]()','game.tick=1901;events[1]()','events[5]({player_index=7})']:
            with self.subTest(event=event):
                self.setUp()
                self.locked_setup()
                self.assertTrue(self.b.call('observe')['result']['locked_player_trigger'])
                for _ in range(2):
                    reply=self.b.call('craft',self.args)
                    self.assertTrue(reply['ok'],reply)
                self.b.lua.execute('''
                    game.tick=180;events[1]()
                    assert(viewer.permission_group==group and group.denied[1] and group.denied[2])
                    assert(viewer.character==char and crafted==1)
                ''')
                self.assertTrue(self.b.call('viewers')['result']['viewers'][0]['following'])
                self.b.lua.execute(event)
                self.b.lua.execute('assert(viewer.permission_group==original and not group.valid and not char.player)')
                self.assertFalse(self.b.g.force.technologies.red.researched)

    def test_locked_queue_fails_closed_for_admin_or_unrestricted_controls(self):
        for statement in ['viewer.admin=true','group.allows_action=function() return true end',
                          'group.add_player=function() end','viewer.begin_crafting=function() return 0 end']:
            with self.subTest(statement=statement):
                self.setUp()
                self.locked_setup()
                self.b.lua.execute(statement)
                self.assertFalse(self.b.call('craft',self.args)['ok'])
                self.b.lua.execute('assert(viewer.permission_group==original and not char.player and crafted==0)')

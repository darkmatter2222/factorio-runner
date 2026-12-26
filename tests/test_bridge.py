"""Execute the real bridge in Lua with mocked Factorio objects. Not an engine test."""
import json
from pathlib import Path
import unittest
try:
    from lupa import LuaRuntime,lua_type
except ImportError:
    LuaRuntime=None

ROOT=Path(__file__).resolve().parents[1]

@unittest.skipUnless(LuaRuntime,'Install .[test] for Lua bridge tests')
class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.lua=LuaRuntime(unpack_returned_tuples=True)
        l=self.lua
        def from_lua(v):
            if lua_type(v)!='table':return v
            keys=list(v.keys())
            if keys and set(keys)==set(range(1,len(keys)+1)):
                return [from_lua(v[i]) for i in range(1,len(keys)+1)]
            return {k:from_lua(v[k]) for k in keys}
        l.globals().json_encode=lambda v:json.dumps(from_lua(v))
        l.globals().json_decode=lambda s:l.table_from(json.loads(s),recursive=True)
        l.execute('''
        helpers={table_to_json=json_encode,json_to_table=json_decode}
        defines={direction={north=0},events={on_tick=1,on_script_path_request_finished=2,on_rocket_launched=3}}
        events={};remote={add_interface=function(name, methods) api=methods end}
        script={active_mods={base='2.0.72',['factorio-runner']='0.1.0'},on_event=function(id,fn) events[id]=fn end}
        inv={valid=true,get_contents=function() return {{name='iron-plate',count=8}} end}
        force={name='player',current_research=nil,research_progress=0,
          is_chunk_charted=function() return true end,recipes={gear={enabled=true}},
          get_item_production_statistics=function() return {input_counts={}} end}
        crafted=0; consumed=0
        surface={name='nauvis',request_path=function(spec) return 9 end,can_place_entity=function() return true end}
        entity={valid=true,name='stone-furnace',type='furnace',position={x=2,y=0},unit_number=20,
          force=force,minable=true,energy=0,get_max_inventory_index=function() return 0 end,get_recipe=function() return nil end}
        surface.find_entity=function(name,p) return entity end
        surface.create_entity=function(spec) return entity end
        char={valid=true,health=250,position={x=0,y=0},unit_number=1,surface=surface,force=force,build_distance=10,
          get_main_inventory=function() return inv end,crafting_queue={},
          begin_crafting=function(spec) crafted=crafted+spec.count;return spec.count end,
          can_reach_entity=function() return true end,
          get_item_count=function() return 1 end,
          remove_item=function() consumed=consumed+1;return 1 end,
          insert=function() consumed=consumed-1;return 1 end,
          prototype={collision_box={},collision_mask={}},update_selected_entity=function() end}
        prototypes={item={['stone-furnace']={place_result={name='stone-furnace',collision_box={left_top={x=-.9,y=-.9},right_bottom={x=.9,y=.9}}}}}}
        storage={runner={world_id='world-1234567890123456',character=char,modules={},owned={},receipts={},launches={}}}
        game={tick=100,server_save=function() saved=true end}
        ''')
        l.execute((ROOT/'bridge/factorio-runner/control.lua').read_text())
        self.g=l.globals()

    def call(self,op,args=None,ident='test',world='world-1234567890123456'):
        return json.loads(self.g.api.request(json.dumps({'op':op,'args':args or {},'id':ident,'world_id':world})))

    def test_wrong_world_cannot_mutate(self):
        self.assertFalse(self.call('craft',{'recipe':'gear','count':2},world='other')['ok'])
        self.assertEqual(self.g.crafted,0)
    def test_duplicate_action_is_not_reexecuted(self):
        a=self.call('craft',{'recipe':'gear','count':2})
        self.assertTrue(a['ok'],a)
        self.assertEqual(a,self.call('craft',{'recipe':'gear','count':2}))
        self.assertEqual(self.g.crafted,2)
    def test_id_conflict_rejected(self):
        self.call('craft',{'recipe':'gear','count':2})
        self.assertFalse(self.call('craft',{'recipe':'gear','count':3})['ok'])
        self.assertEqual(self.g.crafted,2)
    def test_failed_action_not_retried(self):
        args={'recipe':'not-unlocked','count':1}
        self.assertFalse(self.call('craft',args)['ok'])
        self.assertFalse(self.call('craft',args)['ok'])
        self.assertEqual(self.call('action_status',{'id':'test'})['result']['status'],'failed')
    def test_build_consumes_exactly_one_and_records_ownership(self):
        r=self.call('build',{'item':'stone-furnace','position':{'x':2,'y':0}})
        self.assertTrue(r['ok'],r);self.assertEqual(self.g.consumed,1)
        self.assertTrue(self.g.storage.runner.owned[20])
    def test_build_exception_refunds_item(self):
        self.lua.execute("surface.create_entity=function() error('engine placement failure') end")
        self.assertFalse(self.call('build',{'item':'stone-furnace','position':{'x':2,'y':0}})['ok'])
        self.assertEqual(self.g.consumed,0)
    def test_out_of_reach_build_rejected_before_consuming(self):
        self.assertFalse(self.call('build',{'item':'stone-furnace','position':{'x':200,'y':0}})['ok'])
        self.assertEqual(self.g.consumed,0)
    def test_protected_module_cannot_be_mined_or_built_over(self):
        self.lua.execute("storage.runner.modules.iron={entities={20},bounds={1,-1,3,1}}")
        self.assertFalse(self.call('mine',{'name':'stone-furnace','position':{'x':2,'y':0}})['ok'])
        self.assertFalse(self.call('build',{'item':'stone-furnace','position':{'x':2,'y':0}},ident='build')['ok'])
    def test_one_character_job_at_a_time(self):
        self.assertTrue(self.call('walk',{'position':{'x':1,'y':0}},ident='w1')['ok'])
        self.assertFalse(self.call('walk',{'position':{'x':2,'y':0}},ident='w2')['ok'])
    def test_path_failure_and_cancel(self):
        self.call('walk',{'position':{'x':1,'y':0}})
        self.lua.execute('events[2]({id=9})')
        self.assertEqual(self.call('job')['result']['status'],'blocked')
        self.assertTrue(self.call('walk',{'position':{'x':1,'y':0}},ident='new')['ok'])
        self.assertEqual(self.call('cancel',ident='cancel')['result']['status'],'cancelled')
    def test_no_progress_is_bounded(self):
        self.call('walk',{'position':{'x':1,'y':0}})
        self.lua.execute('events[2]({id=9,path={{position={x=1,y=0}}}}); game.tick=300;events[1]()')
        self.assertEqual(self.call('job')['result']['reason'],'no_progress')
    def test_only_runner_owned_silo_launch_is_recorded(self):
        self.lua.execute('events[3]({rocket_silo=entity,tick=150})')
        self.assertEqual(len(self.call('evidence')['result']['launches']),0)
        self.lua.execute('storage.runner.owned[20]=true;entity.surface=surface;events[3]({rocket_silo=entity,tick=160})')
        self.assertEqual(self.call('evidence')['result']['launches'][0]['tick'],160)
    def test_observe_does_not_serialize_raw_job_entity(self):
        self.lua.execute("storage.runner.job={kind='mine',status='running',entity=entity,deadline=300}")
        self.assertTrue(self.call('observe')['ok'])
        self.assertNotIn('entity',self.call('job')['result'])
    def test_invalid_numeric_input_rejected(self):
        self.assertFalse(self.call('craft',{'recipe':'gear','count':-1})['ok'])
        self.assertFalse(self.call('walk',{'position':{'x':'north','y':0}},ident='walk')['ok'])

    def test_factorio_21_recipe_categories(self):
        self.lua.execute("""
        script.active_mods.base='2.1.28'
        force.recipes={gear=setmetatable({enabled=true,categories={'crafting'},energy=.5,
          ingredients={},products={}}, {__index=function(_,k) error('Invalid 2.1 recipe property: '..k) end})}
        """)
        reply=self.call('recipes',{'name':'gear'})
        self.assertTrue(reply['ok'],reply)
        self.assertEqual(reply['result'][0]['categories'],['crafting'])

    def test_factorio_20_recipe_categories(self):
        self.lua.execute("""
        force.recipes={gear=setmetatable({enabled=true,category='crafting',additional_categories={},
          energy=.5,ingredients={},products={}}, {__index=function(_,k) error('Invalid 2.0 recipe property: '..k) end})}
        """)
        reply=self.call('recipes',{'name':'gear'})
        self.assertTrue(reply['ok'],reply)
        self.assertEqual(reply['result'][0]['categories'],['crafting'])

if __name__=='__main__':unittest.main()

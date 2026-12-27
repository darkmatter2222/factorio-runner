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
        defines={entity_status={no_power=1,no_fuel=2,working=3},direction={north=0},events={on_tick=1,on_script_path_request_finished=2,on_rocket_launched=3,on_player_joined_game=4,on_pre_player_left_game=5,on_cutscene_cancelled=6,on_cutscene_finished=7}}
        events={};remote={add_interface=function(name, methods) api=methods end}
        script={active_mods={base='2.0.72',['factorio-runner']='0.1.0'},on_event=function(id,fn) events[id]=fn end}
        inv={valid=true,get_contents=function() return {{name='iron-plate',count=8}} end}
        force={name='player',current_research=nil,research_progress=0,
          is_chunk_charted=function() return true end,recipes={gear={enabled=true}},
          get_item_production_statistics=function() return {input_counts={}} end}
        crafted=0; consumed=0
        surface={name='nauvis',find_entities_filtered=function() return {} end,request_path=function(spec) return 9 end,can_place_entity=function() return true end}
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
        game={get_entity_by_unit_number=function(id) if id==20 then return entity end end,connected_players={},tick=100,server_save=function() saved=true end}
        ''')
        l.execute((ROOT/'bridge/factorio-runner/control.lua').read_text())
        self.g=l.globals()

    def call(self,op,args=None,ident='test',world='world-1234567890123456'):
        return json.loads(self.g.api.request(json.dumps({'op':op,'args':args or {},'id':ident,'world_id':world})))

    def test_mining_typo_rejected_before_receipt(self):
        reply=self.call('mine',{'name':'iron-ore','position':{'x':0,'y':0},'max_ticks':100})
        self.assertFalse(reply['ok']);self.assertIn('Unknown mine argument',reply['error'])
        self.assertTrue(self.call('action_status',{'id':'test'})['result']['unknown'])

    def make_hud(self):
        self.lua.execute("""
        data={raw={font={default={size=14},['heading-1']={size=18}}}}
        function data:extend(items)
          for _,font in ipairs(items) do self.raw.font[font.name]=font end
        end
        local function widget(spec)
          spec.style={}
          spec.add=function(child)
            spec[child.name]=widget(child)
            return spec[child.name]
          end
          return spec
        end
        panel=widget({})
        chats=0;viewer={gui={screen=panel},game_view_settings={},print=function() chats=chats+1 end,
          display_scale=1,display_resolution={width=3840,height=2160}}
        game.connected_players={viewer}
        """)
        self.lua.execute((ROOT/'bridge/factorio-runner/data.lua').read_text())

    def test_hud_upgrades_saved_panel_and_tracks_display_scale(self):
        self.make_hud()
        self.lua.execute("panel.runner_status={runner_body={},destroy=function() removed=true;panel.runner_status=nil end}")
        for i,(width,height,scale) in enumerate(((3840,2160,1),(960,1000,1),(1920,1080,1.5),(960,1000,1.5),(720,800,2))):
            with self.subTest(width=width,scale=scale):
                self.g.viewer.display_scale=scale
                self.g.viewer.display_resolution.width=width
                self.g.viewer.display_resolution.height=height
                result=self.call('announce',{'objective':'Gathering copper ore for lab crafting','action':'Executing gather'},'hud-'+str(i))
                self.assertTrue(result['ok'],result)
                self.assertNotIn('hud_error',result['result'])
                self.assertTrue(self.g.removed)
                dock=self.g.panel.runner_dock
                frame=dock.runner_status
                self.assertEqual(dock.location.x,int(8*scale))
                self.assertGreaterEqual(dock.location.y,height*0.60-1)
                self.assertLessEqual(dock.location.y+dock.style.height*scale,height)
                self.assertAlmostEqual(frame.style.width*scale,width-16*scale,delta=scale)
                self.assertIsNone(frame.style.height)
                self.assertTrue(dock.gap.style.vertically_stretchable)
                self.assertTrue(dock.gap.ignored_by_interaction)
                self.assertEqual(dock.style.vertical_align,'bottom')
                self.assertEqual(frame.body.vertical_scroll_policy,'auto')
                self.assertEqual(frame.body.style.maximal_height,dock.style.height-24)
                row=frame.body.ribbon
                self.assertEqual(row.direction,'horizontal')
                self.assertEqual(row.stats.visible,width/scale>=1236)
                self.assertEqual(row.brand.visible,width/scale>=466)
                self.assertFalse(row.story.headline.style.single_line)
                self.assertFalse(row.story.detail.style.single_line)
                fonts=self.g.data.raw.font
                self.assertEqual(fonts[row.story.headline.style.font].size,27 if width/scale>=736 else 20)
                if width/scale>=736:
                    self.assertEqual(row.brand.headline.caption,'Factorio AI')
                    self.assertEqual(fonts[row.brand.headline.style.font].size,35)
                    self.assertEqual(row.story.headline.caption,'Gathering copper ore for lab crafting')

    def test_hud_replaces_fixed_ribbon_and_keeps_complete_lab_objective(self):
        self.make_hud()
        self.lua.execute("""
        panel.runner_status={ribbon={},destroy=function() removed=true;panel.runner_status=nil end}
        viewer.display_resolution={width=960,height=1000};viewer.display_scale=0.75
        """)
        objective='Supplying the lab with automation science packs to start researching automation'
        result=self.call('announce',{'objective':objective,'outcome':'+1 lab'},'lab')
        self.assertNotIn('hud_error',result['result'])
        self.assertTrue(self.g.removed)
        frame=self.g.panel.runner_dock.runner_status
        row=frame.body.ribbon
        self.assertTrue(row.stats.visible)
        self.assertEqual(row.story.headline.caption,objective)
        self.assertIn('+1 lab',row.story.detail.caption)
        for column in (row.brand,row.story,row.stats):
            for label in (column.headline,column.detail):
                self.assertFalse(label.style.single_line)
                self.assertFalse(label.style.vertically_squashable)
                self.assertIsNone(label.style.height)
        self.call('announce',{'objective':'Research automation'},'short')
        self.assertEqual(row.story.headline.caption,'Research automation')
        self.assertIsNone(frame.style.height)

    def test_hud_preserves_full_protocol_length_from_controller(self):
        from unittest.mock import Mock
        from factorio_runner.autonomy.controller import Controller
        self.make_hud()
        controller=Mock()
        def announce(op,args,identity):
            result=self.call(op,args,identity)
            self.assertTrue(result['ok'],result)
            return result['result']
        controller.client.request.side_effect=announce
        objective='銅'*80
        blocker='Waiting for supplies ' + 'a'*219
        self.assertEqual(len(blocker.encode()),240)
        Controller.public(controller,'Planning',objective,blocker=blocker)
        controller.event.assert_not_called()
        story=self.g.panel.runner_dock.runner_status.body.ribbon.story
        self.assertEqual(story.headline.caption,objective)
        self.assertEqual(story.detail.caption,blocker)

    def test_hud_prioritizes_blockers_and_live_jobs_over_stale_state(self):
        self.make_hud()
        self.lua.execute("viewer.display_resolution.width=1440;force.current_research={name='steam-power'};force.research_progress=0.45")
        objective='Mining '+'銅'*65
        self.call('announce',{'objective':objective,'outcome':'+10 copper-plate','blocker':'No fuel'},'a')
        row=self.g.panel.runner_dock.runner_status.body.ribbon
        self.assertEqual(row.brand.detail.caption,'BLOCKED')
        self.assertEqual(row.story.detail.caption,'No fuel')
        self.assertEqual(row.story.detail.style.font_color.r,1)
        self.assertIn('45%',row.stats.detail.caption)
        self.assertIn(objective,row.story.headline.tooltip)
        self.assertEqual(row.story.headline.caption,objective)
        self.lua.execute("storage.runner.job={kind='mine',status='running'}")
        self.call('announce',{'action':'Executing gather','blocker':''},'b')
        self.assertEqual(row.brand.detail.caption,'MINING')
        self.assertIn('+10 copper plate',row.story.detail.caption)
        self.assertEqual(row.story.detail.style.font_color.g,1)
        self.lua.execute("storage.runner.job.status='done'")
        self.call('announce',{'action':'Completed gather'},'c')
        self.assertEqual(row.brand.detail.caption,'DONE')

    def test_hud_merges_status_and_rate_limits_chat(self):
        self.make_hud()
        a=self.call('announce',{'objective':'Build power','action':'Supply coal','chat':True},'public-1')
        self.assertTrue(a['ok'],a);self.assertNotIn('hud_error',a['result'])
        self.lua.execute('game.tick=200')
        self.call('announce',{'action':'Walking','chat':True},'public-2')
        self.assertIn('Build power',self.g.panel.runner_dock.runner_status.body.ribbon.story.headline.caption)
        self.assertEqual(self.g.chats,1)
        self.lua.execute('game.tick=400')
        self.call('announce',{'action':'Arrived','chat':True},'public-3')
        self.assertEqual(self.g.chats,2)

    def test_approach_in_reach_does_not_create_job(self):
        self.lua.execute('entity.surface=surface')
        reply=self.call('approach',{'unit_number':20})
        self.assertTrue(reply['ok'],reply);self.assertTrue(reply['result']['already_in_reach'])
        self.assertIsNone(self.g.storage.runner.job)

    def test_build_sites_are_bounded_serializable_and_do_not_build(self):
        reply=self.call('build_sites',{'item':'stone-furnace','radius':4})
        self.assertTrue(reply['ok'],reply);self.assertEqual(len(reply['result']['sites']),8)
        self.assertEqual(self.g.consumed,0)

    def test_spatial_returns_actual_edges_and_missing_metadata_warning(self):
        self.lua.execute("entity.surface=surface;script.active_mods.base='2.1.28';entity.fluidbox_neighbours={{entity}}")
        reply=self.call('spatial',{'entities':[{'unit_number':20}]})
        self.assertTrue(reply['ok'],reply)
        self.assertEqual(reply['result']['edges'][0]['kind'],'fluid')
        self.lua.execute('entity.fluidbox_neighbours=nil')
        self.assertEqual(len(self.call('spatial',{'entities':[{'unit_number':20}]})['result']['warnings']),1)

    def test_build_receipt_resolves_furnace_without_lookup_flag(self):
        self.lua.execute('entity.surface=surface;game.get_entity_by_unit_number=function() return nil end')
        built=self.call('build',{'item':'stone-furnace','position':{'x':2,'y':0}},'build-furnace')
        self.assertTrue(built['ok'],built)
        self.lua.execute('storage.runner.entity_index=nil')  # Old-save migration through build receipt.
        reply=self.call('approach',{'unit_number':20},'approach-old-furnace')
        self.assertTrue(reply['ok'],reply);self.assertTrue(reply['result']['already_in_reach'])

    def test_explicit_inspection_caches_unflagged_existing_entity(self):
        self.lua.execute('entity.surface=surface;game.get_entity_by_unit_number=function() return nil end')
        self.assertTrue(self.call('inspect',{'name':'stone-furnace','position':{'x':2,'y':0}})['ok'])
        self.assertTrue(self.call('approach',{'unit_number':20})['ok'])
        self.lua.execute('entity.valid=false;surface.find_entity=function() return nil end')
        self.assertFalse(self.call('approach',{'unit_number':20},'invalid-target')['ok'])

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

    def test_21_dry_entity_never_reads_removed_fluidbox(self):
        self.lua.execute("""
        script.active_mods.base='2.1.28';entity.fluids_count=0
        setmetatable(entity,{__index=function(_,k)
          if k=='fluidbox' then error('removed fluidbox') end
        end})
        """)
        reply=self.call('inspect',{'name':'stone-furnace','position':{'x':2,'y':0}})
        self.assertTrue(reply['ok'],reply)
        self.assertNotIn('inspection_warnings',reply['result'])

    def test_build_receipt_survives_optional_inspection_failure(self):
        self.lua.execute("entity.get_recipe=function() error('telemetry unavailable') end")
        args={'item':'stone-furnace','position':{'x':2,'y':0}}
        reply=self.call('build',args)
        self.assertTrue(reply['ok'],reply)
        self.assertTrue(reply['result']['committed'])
        self.assertIn('inspection_warnings',reply['result'])
        self.assertEqual(self.call('build',args),reply)
        self.assertEqual(self.g.consumed,1)

    def test_technology_reads_prototype_effects(self):
        self.lua.execute("""
        force.technologies={automation=setmetatable({researched=false,enabled=true,
        prerequisites={},research_unit_ingredients={},research_unit_count=10,
        research_unit_energy=30,prototype={effects={{type='unlock-recipe',recipe='assembler'}}}},
        {__index=function(_,k) error('Invalid technology member: '..k) end})}
        """)
        reply=self.call('technology',{'name':'automation'})
        self.assertTrue(reply['ok'],reply)
        self.assertEqual(reply['result'][0]['effects'][0]['recipe'],'assembler')

    def test_recipe_discovery_by_substring_and_product(self):
        self.lua.execute("""
        force.recipes={['wooden-chest']={enabled=true,category='crafting',energy=.5,
          ingredients={},products={{name='wooden-chest',amount=1}}}}
        """)
        self.assertEqual(self.call('recipes',{'query':'chest'})['result'][0]['name'],'wooden-chest')
        self.assertEqual(self.call('recipes',{'product':'wooden-chest'})['result'][0]['name'],'wooden-chest')

    def test_pickup_partial_capacity_and_replay(self):
        self.lua.execute("""
        entity.name='item-on-ground';entity.type='item-entity';entity.position={x=0,y=0}
        entity.stack={valid_for_read=true,name='coal',count=8}
        char.item_pickup_distance=1;char.insert=function(stack) return 3 end
        entity.destroy=function() error('Must retain remainder') end
        """)
        args={'name':'item-on-ground','position':{'x':0,'y':0}}
        reply=self.call('pickup',args)
        self.assertTrue(reply['ok'],reply)
        self.assertEqual(reply['result']['moved'],3)
        self.assertEqual(self.g.entity.stack.count,5)
        self.call('pickup',args)
        self.assertEqual(self.g.entity.stack.count,5)

    def test_pickup_rejects_out_of_reach(self):
        self.lua.execute("entity.type='item-entity';char.item_pickup_distance=1")
        self.assertFalse(self.call('pickup',{'name':'stone-furnace','position':{'x':2,'y':0}})['ok'])

    def test_resources_exclude_uncharted_and_limit_nearest(self):
        self.lua.execute("""
        surface.find_entities_filtered=function()
          local out={};for i=1,10 do out[i]={name='iron-ore',type='resource',amount=100,position={x=i,y=0}} end;return out
        end
        force.is_chunk_charted=function(surface,chunk) return chunk[1]==0 end
        """)
        reply=self.call('resources')['result']['resources']['iron-ore']
        self.assertEqual(reply['amount'],1000)
        self.assertEqual(len(reply['nearest']),5)
        self.lua.execute('force.is_chunk_charted=function() return false end')
        self.assertEqual(self.call('resources')['result']['resources'],{})

    def test_follow_join_expiry_and_unfollow_never_control_ai(self):
        self.lua.execute("""
        defines.controllers={spectator=3,cutscene=4,character=1}
        viewer={name='Ryan',index=1,connected=true,controller_type=1}
        viewer.set_controller=function(spec)
          assert(spec.type~=1,'Must not return to a human character')
          viewer.controller_type=spec.type
          if spec.waypoints then
            assert(spec.waypoints[1].target==char)
            viewer.last_zoom=spec.waypoints[1].zoom;viewer.start_zoom=spec.start_zoom
          end
        end
        viewer.exit_cutscene=function() viewer.controller_type=3 end
        viewer.teleport=function() return true end
        game.connected_players={viewer};game.get_player=function() return viewer end
        events[4]({player_index=1})
        """)
        self.assertTrue(self.call('viewers')['result']['viewers'][0]['following'])
        self.lua.execute('viewer.controller_type=3;game.tick=180;events[1]()')
        self.assertTrue(self.call('viewers')['result']['viewers'][0]['following'])
        self.assertTrue(self.call('unfollow')['ok'])
        self.lua.execute('game.tick=300;events[1]()')
        self.assertEqual(self.g.viewer.controller_type,3)
        self.assertFalse(self.call('viewers')['result']['viewers'][0]['following'])
        self.assertEqual(self.g.char.unit_number,1)
        zoomed=self.call('follow',{'zoom':2},ident='zoom-2')
        self.assertTrue(zoomed['ok'],zoomed)
        self.assertEqual(zoomed['result']['viewers'][0]['zoom'],2)
        self.assertEqual(self.g.viewer.last_zoom,2)
        self.assertEqual(self.g.viewer.start_zoom,2)
        self.lua.execute('viewer.controller_type=3;game.tick=420;events[1]()')
        self.assertEqual(self.g.viewer.last_zoom,2)
        self.lua.execute('events[4]({player_index=1})')
        self.assertEqual(self.g.viewer.last_zoom,2)
        self.call('follow',ident='follow-without-zoom')
        self.assertEqual(self.g.viewer.last_zoom,2)
        for value in [0,5,'2',True]:
            reply=self.call('follow',{'zoom':value},ident='bad-zoom-'+str(value))
            self.assertFalse(reply['ok'],reply)
            self.assertEqual(self.g.storage.runner.viewer_zoom[1],2)


    def test_job_carries_its_action_identity(self):
        self.call('walk',{'position':{'x':1,'y':0}},ident='walk-001')
        self.assertEqual(self.call('job')['result']['action_id'],'walk-001')

    def test_21_fluid_storage_contents(self):
        self.lua.execute("""
        script.active_mods.base='2.1.28';entity.fluids_count=1
        entity.get_fluid=function(index) return {name='water',amount=100} end
        """)
        reply=self.call('inspect',{'name':'stone-furnace','position':{'x':2,'y':0}})
        self.assertEqual(reply['result']['fluids'][0]['fluid']['amount'],100)

    def test_named_inventory_transfer_respects_partial_capacity(self):
        self.lua.execute("""
        inv.get_item_count=function() return 8 end;removed=0;refunded=0
        inv.remove=function(stack) removed=stack.count;return stack.count end
        inv.insert=function(stack) refunded=stack.count;return stack.count end
        target={insert=function(stack) return 3 end}
        entity.get_max_inventory_index=function() return 2 end
        entity.get_inventory_name=function(i) if i==2 then return 'fuel' end end
        entity.get_inventory=function(i) if i==2 then return target end end
        """)
        reply=self.call('transfer',{'name':'stone-furnace','position':{'x':2,'y':0},
          'inventory':'fuel','direction':'insert','item':'coal','count':8})
        self.assertTrue(reply['ok'],reply)
        self.assertEqual(reply['result']['moved'],3)
        self.assertEqual(self.g.removed-self.g.refunded,3)

    def test_observe_surfaces_unpowered_lab_as_separate_dependency(self):
        self.lua.execute("entity.type='lab';entity.name='lab';entity.status=1;storage.runner.owned[20]=true")
        diagnostics=self.call('observe')['result']['diagnostics']
        self.assertEqual(diagnostics['blockers'][0]['status'],'no_power')
        self.assertIn('does not explain',diagnostics['blockers'][0]['next_check'])
        self.assertEqual(diagnostics['checked'],1)

    def test_live_trigger_and_prerequisites_are_exposed(self):
        self.lua.execute("""
        force.technologies={science={researched=false,enabled=true,
          prerequisites={power={researched=false}},research_unit_ingredients={},
          research_unit_count=0,research_unit_energy=0,
          prototype={effects={},research_trigger={type='craft-item',item='lab',count=1}}}}
        """)
        reply=self.call('technology',{'name':'science'})['result'][0]
        self.assertEqual(reply['research_mode'],'trigger')
        self.assertEqual(reply['trigger']['item'],'lab')
        self.assertEqual(reply['missing_prerequisites'],['power'])
        self.lua.execute("force.add_research=function() error('must not queue') end")
        failure=self.call('research',{'technology':'science'})
        self.assertFalse(failure['ok'])
        self.assertIn('Trigger technology cannot be queued',failure['error'])
        self.assertNotIn('must not queue',failure['error'])

    def test_craft_reports_partial_batch(self):
        self.lua.execute('char.begin_crafting=function() return 2 end')
        result=self.call('craft',{'recipe':'gear','count':5})['result']
        self.assertEqual(result['queued'],2)
        self.assertEqual(result['requested'],5)
        self.assertTrue(result['partial'])


    def test_layout_uses_live_rotated_ports_without_creating_entities(self):
        self.lua.execute('''
        local p=prototypes.item['stone-furnace'].place_result
        p.type='boiler';p.tile_width=3;p.tile_height=2
        p.fluidbox_prototypes={{index=1,filter={name='water'},pipe_connections={{
          positions={{x=1,y=0.5},{x=-0.5,y=1},{x=-1,y=-0.5},{x=0.5,y=-1}},
          direction=4,connection_type='normal',flow_direction='input-output',connection_category={'default'}}}}}
        surface.create_entity=function() error('Read-only layout attempted construction') end
        ''')
        reply=self.call('layout',{'entities':[{'item':'stone-furnace','position':{'x':4,'y':4},'direction':4}]})
        self.assertTrue(reply['ok'],reply)
        node=reply['result']['nodes'][0];port=node['ports'][0]
        self.assertEqual(node['position'],{'x':4,'y':4.5})
        self.assertEqual(port['position'],{'x':3.5,'y':5.5})
        self.assertEqual(port['direction'],8)
        self.assertEqual(port['filter'],'water')
        self.assertEqual(self.g.consumed,0)

    def test_layout_rejects_uncharted_and_protected_sites(self):
        self.lua.execute("char.force.is_chunk_charted=function() return false end")
        args={'entities':[{'item':'stone-furnace','position':{'x':4,'y':4}}]}
        self.assertIn('charted',self.call('layout',args)['error'])
        self.lua.execute('''
        char.force.is_chunk_charted=function() return true end
        local p=prototypes.item['stone-furnace'].place_result;p.tile_width=2;p.tile_height=2
        storage.runner.modules={protected={bounds={2,2,6,6},entities={}}}
        ''')
        self.assertIn('protected',self.call('layout',args)['error'])

    def trigger_fixture(self):
        self.lua.execute("""
        defines.controllers={cutscene=3}
        viewer={index=7,connected=true,force=force,controller_type=3,cheat_mode=false}
        game.connected_players={viewer}
        storage.runner.followers={[7]=1}
        force.technologies={red={enabled=true,researched=false,prerequisites={},
            prototype={research_trigger={type='craft-item',item={name='lab'},count=1}}}}
        force.recipes.lab={enabled=true,products={{type='item',name='lab',amount=1}},
            ingredients={{type='item',name='iron-plate',amount=1}}}
        -- Missing fields on ordinary Lua tables silently return nil. Factorio
        -- throws for player-only access, so model that boundary explicitly.
        setmetatable(char,{__index=function(_,key)
            if key=='cheat_mode' then error('Not a player.') end
        end})
        char.get_craftable_count=function() error('Player-only craft probe') end
        char.begin_crafting=function(spec)
            assert(char.associated_player==viewer and char.player==nil)
            crafted=crafted+spec.count
            char.crafting_queue={{recipe=spec.recipe}}
            return spec.count
        end
        """)
        return {'recipe':'lab','count':1,'trigger_technology':'red'}

    def test_observation_survives_follower_join_and_reconnect(self):
        self.trigger_fixture()
        self.lua.execute('game.connected_players={}')
        self.assertFalse(self.call('observe')['result']['trigger_craft_available'])
        for _ in range(2):
            self.lua.execute('game.connected_players={viewer}')
            self.assertTrue(self.call('viewers')['result']['viewers'][0]['following'])
            reply=self.call('observe')
            self.assertTrue(reply['ok'],reply)
            self.assertTrue(reply['result']['trigger_craft_available'])
            self.assertEqual(reply['result']['character']['unit_number'],1)
            self.lua.execute('events[5]({player_index=7});game.connected_players={}')
            self.assertFalse(self.call('observe')['result']['trigger_craft_available'])

    def test_failed_optional_viewer_read_disables_only_trigger_crafting(self):
        args=self.trigger_fixture()
        self.lua.execute("""
        viewer.cheat_mode=nil
        setmetatable(viewer,{__index=function(_,key)
            if key=='cheat_mode' then error('Not a player.') end
        end})
        """)
        reply=self.call('observe')
        self.assertTrue(reply['ok'],reply)
        self.assertFalse(reply['result']['trigger_craft_available'])
        self.assertIn('Not a player.',reply['result']['trigger_craft_warning'])
        self.assertEqual(reply['result']['character']['inventory'][0]['count'],8)
        blocked=self.call('craft',args,'blocked')
        self.assertEqual(blocked['outcome'],'not_started')
        self.assertEqual(self.g.crafted,0)
        self.assertIsNone(self.g.char.associated_player)
        self.assertTrue(self.call('walk',{'position':{'x':1,'y':0}},'walk')['ok'])
        self.lua.execute('viewer.cheat_mode=false')
        recovered=self.call('observe')['result']
        self.assertTrue(recovered['trigger_craft_available'])
        self.assertNotIn('trigger_craft_warning',recovered)

    def test_standalone_controller_binds_with_failed_optional_player_property(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch
        from factorio_runner.autonomy import runtime
        from factorio_runner.rcon import BridgeRejected
        self.trigger_fixture()
        self.lua.execute("""
        viewer.cheat_mode=nil
        setmetatable(viewer,{__index=function(_,key)
            if key=='cheat_mode' then error('Not a player.') end
        end})
        """)
        calls=[]
        def request(op,args=None,identity=None):
            reply=self.call(op,args,identity or 'read')
            calls.append(op)
            if not reply['ok']:raise BridgeRejected(reply['error'])
            return reply['result']
        events=[]
        def emit(event):
            events.append(event['event'])
            if event['event']=='game_ready':self.assertIn('observe',calls)
        class Worker:
            def __init__(self,model):self.busy=False
            def poll(self):return None
            def request(self,*args):pass
        args=SimpleNamespace(goal='goal.md',check=False,attach=False,no_watch=False)
        real_loop=runtime.loop
        def limited(*args,**kwargs):
            args[3]['tick_seconds']=0
            return real_loop(*args,max_cycles=3,**kwargs)
        client=SimpleNamespace(request=request)
        with TemporaryDirectory() as root, patch.object(runtime,'Model') as model, \
                patch.object(runtime,'Client',return_value=client), patch.object(runtime,'PlannerWorker',Worker), \
                patch.object(runtime,'start',return_value={'state':'attached','hello':request('hello')}), \
                patch.object(runtime,'loop',limited):
            Path(root,'goal.md').write_text('Observe')
            model.return_value.probe.return_value={}
            runtime._run(args,root,SimpleNamespace(emit=emit))
        self.assertIn('world_bound',events)
        self.assertIn('resumed',events)
        self.assertEqual(events.count('trigger_craft_warning'),1)
        self.assertGreaterEqual(calls.count('observe'),4)
        self.assertIn('checkpoint',calls)

    def test_trigger_missing_ingredient_cannot_start_or_attach(self):
        args=self.trigger_fixture()
        self.lua.execute('char.get_item_count=function() return 0 end')
        reply=self.call('craft',args)
        self.assertEqual(reply.get('outcome'),'not_started',reply)
        self.assertEqual(self.g.crafted,0)
        self.assertIsNone(self.g.char.associated_player)

    def test_associated_craft_keeps_camera_and_releases_without_unlocking_research(self):
        args=self.trigger_fixture()
        self.assertTrue(self.call('observe')['result']['trigger_craft_available'])
        self.assertTrue(self.call('craft',args)['ok'])
        self.assertTrue(self.call('craft',args)['ok'])
        self.assertEqual(self.g.crafted,1)
        self.lua.execute('events[1]()')
        self.assertEqual(self.g.char.associated_player.index,7)
        self.assertEqual(self.g.viewer.controller_type,3)
        self.assertFalse(self.call('observe')['result']['trigger_craft_available'])
        self.lua.execute('char.crafting_queue={};events[1]()')
        self.assertIsNone(self.g.char.associated_player)
        self.assertFalse(self.g.force.technologies.red.researched)

    def test_disconnect_and_failed_craft_release_ai(self):
        args=self.trigger_fixture()
        self.assertTrue(self.call('craft',args)['ok'])
        self.lua.execute('events[5]({player_index=2})')
        self.assertIsNotNone(self.g.char.associated_player)
        self.lua.execute('events[5]({player_index=7})')
        self.assertIsNone(self.g.char.associated_player)
        self.lua.execute("char.crafting_queue={};char.begin_crafting=function() error('engine error') end")
        reply=self.call('craft',args,'error')
        self.assertFalse(reply['ok'])
        self.assertNotIn('outcome',reply)
        self.assertIsNone(self.g.char.associated_player)

    def test_trigger_only_uses_one_eligible_follower_and_matching_live_trigger(self):
        for i,change in enumerate(('viewer.force={}', 'viewer.cheat_mode=true', 'game.connected_players={}',
                'game.connected_players={viewer,viewer}', 'viewer.controller_type=0',
                'force.technologies.red.researched=true','force.recipes.lab.products[1].name="other"',
                'force.technologies.red.prerequisites={iron={researched=false}}',
                'char.crafting_queue={{}}','char.player=viewer')):
            with self.subTest(change=change):
                self.lua.execute('char.crafting_queue={};char.player=nil')
                args=self.trigger_fixture()
                self.lua.execute(change)
                result=self.call('craft',args,str(i))
                self.assertEqual(result.get('outcome'),'not_started')
                receipt=self.call('action_status',{'id':str(i)})['result']
                self.assertEqual(receipt['error_code'],'precondition')
                self.assertIsNone(self.g.char.associated_player)
                self.assertEqual(self.g.crafted,0)

    def test_common_preconditions_are_confirmed_by_receipts(self):
        self.lua.execute('entity.surface=surface;surface.can_place_entity=function() return false end;force.technologies={}')
        for op,args in [('craft',{'recipe':'locked'}),('research',{'technology':'locked'}),
                        ('build',{'item':'stone-furnace','position':{'x':1,'y':0}}),
                        ('transfer',{'unit_number':20,'direction':'insert','inventory':'invalid','item':'coal','count':1})]:
            reply=self.call(op,args,op)
            self.assertEqual(reply.get('error_code'),'precondition',reply)
            receipt=self.call('action_status',{'id':op})['result']
            self.assertEqual(receipt['outcome'],'not_started')
        self.assertEqual(self.g.consumed,0)

    def test_shore_survey_only_reports_charted_placeable_sites_and_never_builds(self):
        self.lua.execute("""
        force.get_spawn_position=function() return {x=0,y=0} end
        force.is_chunk_charted=function(surface,chunk) return chunk[1]==0 end
        surface.find_tiles_filtered=function(spec)
          assert(spec.collision_mask=='water_tile' and spec.radius==64)
          return {{position={x=18,y=4}},{position={x=33,y=4}}}
        end
        surface.get_tile=function(p) return {collides_with=function() return false end} end
        surface.find_non_colliding_position=function(name,p) return p end
        surface.can_place_entity=function(spec)
          assert(spec.position.x<32)
          return spec.name=='character' or (spec.position.x==19.5 and spec.direction==4)
        end
        """)
        args={'item':'offshore-pump','survey':True}
        result=self.call('build_sites',args)['result']
        self.assertEqual(len(result['sites']),1)
        self.assertEqual(result['sites'][0]['direction'],4)
        self.assertEqual(result['sites'][0]['stand'],{'x':22.5,'y':4.5})
        self.lua.execute("storage.runner.modules={line={bounds={19,4,21,6}}}")
        self.assertFalse(self.call('build_sites',args)['result']['sites'])
        self.assertEqual(self.g.consumed,0)

if __name__=='__main__':unittest.main()

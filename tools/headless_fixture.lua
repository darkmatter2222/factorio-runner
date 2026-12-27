-- Loaded ONLY as a separate test mod in a newly created temporary benchmark.
-- The gameplay bridge never loads this file or provides a fixture command.
local function request(op,args,id)
  local raw=remote.call('factorio_runner','request',helpers.table_to_json{
    op=op,args=args,id=id,world_id='disposable-engine-regression'})
  local reply=helpers.json_to_table(raw)
  assert(reply.ok,op..' failed: '..tostring(reply.error))
  return reply.result
end

script.on_init(function()
  local s=game.surfaces.nauvis
  local f=game.forces.player
  local hello=request('bootstrap')
  assert(hello.game_version=='2.1.28' and #game.players==0)
  local c=assert(s.find_entities_filtered{type='character',force=f}[1])
  storage.c=c
  local function place(name,pos,dir)
    local spec={name=name,position=pos,direction=dir or 0,force=f}
    assert(s.can_place_entity(spec),'Invalid fixture placement '..name)
    return assert(s.create_entity(spec))
  end
  local pos={x=2.5,y=0.5}
  storage.ore=assert(s.create_entity{name='copper-ore',position=pos,amount=100})
  storage.cover=place('lab',pos)
  storage.coal=assert(s.create_entity{name='coal',position={-1.5,-1.5},amount=100})
  c.update_selected_entity(pos)
  assert(c.selected==storage.cover,'Fixture did not reproduce cursor collision')
  for _,part in ipairs(helpers.json_to_table([=[@LAYOUT@]=])) do
    storage[part.item]=place(part.item,part.position,part.direction)
  end
  -- Add a separate demand so an idle lab cannot mask an empty generator.
  -- Isolated test equipment. The gear recipe is available without a tech grant.
  local a=helpers.json_to_table([=[@ASSEMBLER@]=])
  place(a[1].item,a[1].position,a[1].direction)
  storage.gears=place(a[2].item,a[2].position,a[2].direction)
  storage.gears.set_recipe('iron-gear-wheel')
  assert(storage.gears.get_inventory(defines.inventory.crafter_input).insert{name='iron-plate',count=8}==8)
  storage.lines={}
  for i,parts in ipairs(helpers.json_to_table([=[@OUTLETS@]=])) do
    local offset=s.find_non_colliding_position('rocket-silo',{18,12*i-52},40,1)
    local x,y=math.floor(offset.x),math.floor(offset.y)
    local coal=parts[1].item=='iron-chest'
    local ore=coal and 'coal' or 'iron-ore'
    assert(s.create_entity{name=ore,position={x-.5,y-.5},amount=500})
    local function install(part)
      local e=place(part.item,{x+part.position.x,y+part.position.y},part.direction)
      if e.get_fuel_inventory() then e.get_fuel_inventory().insert{name='coal',count=4} end
      return e
    end
    local receiver=install(parts[1])
    local drill=install(parts[2])
    storage.lines[i]={receiver,drill,coal and 'coal' or 'iron-plate'}
  end
  storage.load=place('radar',{x=51.5,y=-21.5})
  local group=assert(game.permissions.create_group())
  for _,action in pairs(defines.input_action) do
    group.set_allows_action(action,false)
    assert(not group.allows_action(action))
  end
  assert(group.destroy())
  storage.boiler.get_fuel_inventory().insert{name='coal',count=5}
  -- Independent machines supply real smelting triggers on this test map.
  for i,ore in ipairs({'iron-ore','copper-ore'}) do
    local machine=place('stone-furnace',s.find_non_colliding_position('stone-furnace',{-8,i*6},20,1))
    storage[ore]=machine
    machine.get_fuel_inventory().insert{name='coal',count=20}
    machine.get_inventory(defines.inventory.crafter_input).insert{name=ore,count=i==1 and 55 or 20}
  end
end)

script.on_event(defines.events.on_tick,function()
  local c=storage.c
  if not c then return end
  local f=c.force
  local t=game.tick
  if t==130 then
    local args={name='copper-ore',position=storage.ore.position,item='copper-ore',count=2,ticks=500}
    assert(request('resources',{radius=12}).resources['copper-ore'])
    request('mine',args,'under-lab')
    request('mine',args,'under-lab')
  elseif t==650 then
    assert(storage.cover.valid and c.get_item_count('lab')==0,'Mined the lab')
    assert(c.get_item_count('copper-ore')==2 and request('job').status=='done','Incorrect mining result')
    log('RUNNER_TEST Covered mining and duplicate receipt passed')
    assert(storage.lab.energy>0 and storage.lab.electric_network_id==storage['steam-engine'].electric_network_id)
    assert((storage['steam-engine'].get_fluid_count('steam') or 0)>0)
    assert(storage.load.energy>0 and storage.load.electric_network_id==storage.lab.electric_network_id)
    assert(storage['steam-engine'].status==defines.entity_status.working)
    log('RUNNER_TEST Pump, boiler, working steam engine, radar load and lab energy passed')
  elseif t==700 then
    request('mine',{name='coal',position=storage.coal.position,item='coal',count=3,ticks=650},'coal')
  elseif t==1400 then
    assert(storage.gears.get_output_inventory().get_item_count('iron-gear-wheel')==4)
    assert(storage.gears.electric_network_id==storage.lab.electric_network_id)
    for i,line in ipairs(storage.lines) do
      local receiver,drill,item=table.unpack(line)
      assert(receiver.get_output_inventory().get_item_count(item)>0,
        'No production on line '..i..' '..helpers.table_to_json(drill.drop_position))
      assert(drill.drop_target==receiver,'Wrong receiver '..i)
    end
    log('RUNNER_TEST Dedicated gear assembler and eight cardinal drill outlets passed')
    assert(c.get_item_count('coal')==3)
    request('walk',{position={x=57.5,y=-22.5}},'walk-to-boiler')
  elseif t==8700 then
    assert(request('job').status=='done','Travel to power station failed')
    local boiler=request('entity',{name='boiler',position=storage.boiler.position})
    local lab=request('entity',{name='lab',position=storage.lab.position})
    -- An idle lab can retain charge through an outage. Test the actual load.
    assert(storage.load.energy==0 and storage['steam-engine'].get_fluid_count('steam')==0,
           'Expected radar outage and exhausted steam')
    assert(boiler.status_name=='no_fuel','Expected boiler out of fuel')
    log('RUNNER_OUTAGE '..helpers.table_to_json{boiler=boiler,lab=lab,generator=storage['steam-engine'].unit_number,coal=c.get_item_count('coal')})
    local fill={unit_number=boiler.unit_number,inventory='fuel',item='coal',count=3,direction='insert'}
    assert(request('transfer',fill,'refuel').moved==3)
    assert(request('transfer',fill,'refuel').moved==3)
  elseif t==9050 then
    assert(storage.load.energy>0 and storage.lab.energy>0 and storage['steam-engine'].status==defines.entity_status.working)
    assert(c.get_item_count('coal')==0)
    log('RUNNER_TEST Grid outage, character refuel and power recovery passed')
    request('approach',{name=storage.gears.name,position=storage.gears.position},'visit-gears')
  elseif t==9550 then
    assert(request('job').status=='done')
    local gear=request('entity',{unit_number=storage.gears.unit_number})
    assert(gear.recipe=='iron-gear-wheel' and gear.energy>0 and gear.reachable)
    local batch={unit_number=gear.unit_number,inventory='crafter_input',item='iron-plate',count=2,direction='insert'}
    assert(request('transfer',batch,'feed-gears').moved==2)
  elseif t==9800 then
    local batch={unit_number=storage.gears.unit_number,inventory='crafter_output',item='iron-gear-wheel',count=5,direction='extract'}
    assert(request('transfer',batch,'take-gears').moved==5)
    assert(c.get_item_count('iron-gear-wheel')==5)
    log('RUNNER_TEST Character loaded and collected from a live powered assembler')
  elseif t==11500 then
    assert(f.technologies['steam-power'].researched and f.technologies.electronics.researched)
    for _,ore in ipairs({'iron-ore','copper-ore'}) do
      local inv=storage[ore].get_output_inventory()
      for _,item in pairs(inv.get_contents()) do
        assert(c.insert{name=item.name,count=inv.remove(item)}==item.count)
      end
    end
    log('RUNNER_TEST Steam power and electronics unlocked by production')
    assert(request('craft',{recipe='lab',count=1},'real-craft').queued==1)
  elseif t==14400 then
    assert(c.get_item_count('lab')==1 and storage.cover.valid)
    local credited=f.technologies['automation-science-pack'].researched
    assert(request('technology',{name='automation-science-pack'})[1].researched==credited)
    log('RUNNER_TEST Lab produced, native automation science credit='..tostring(credited))
    log('RUNNER_TEST PASS (fixture checks only)')
  end
end)

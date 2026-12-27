-- The bridge owns observations, inventory accounting, jobs and launch evidence.
-- All mutations are bounded and have world-scoped deduplication receipts.
local PROTOCOL = 1
local REVISION = 16
local reads = {hello=true, observe=true, scan=true, inspect=true, recipes=true,
  technology=true, job=true, modules=true, evidence=true, action_status=true, placement=true, resources=true, viewers=true, entity=true, build_sites=true, spatial=true,layout=true}
local function state()
  assert(storage.runner, 'World not initialized: use runner start')
  local s=storage.runner
  s.followers=s.followers or {}
  s.viewer_zoom=s.viewer_zoom or {}
  s.viewer_disabled=s.viewer_disabled or {}
  return s
end
local function finite(n) return type(n)=='number' and n==n and math.abs(n)<1000000 end
local function pos(p)
  assert(type(p)=='table' and finite(p.x) and finite(p.y), 'Invalid position')
  return {x=p.x,y=p.y}
end
local function integer(n, lo, hi)
  assert(type(n)=='number' and n%1==0 and n>=lo and n<=hi, 'Integer out of bounds')
  return n
end
local function actor()
  local c=state().character
  assert(c and c.valid and c.health>0, 'Character unavailable/dead; stop actions and diagnose')
  return c
end
local function distance(a,b) return ((a.x-b.x)^2+(a.y-b.y)^2)^0.5 end
local function charted(p)
  local c=actor()
  local x,y=math.floor(p.x/32),math.floor(p.y/32)
  if c.force.is_chunk_charted(c.surface,{x,y}) then return true end
  local seen=state().explored
  return seen and seen[c.surface.index] and seen[c.surface.index][x..','..y] or false
end
-- With zero players 2.1 can leave chart requests pending indefinitely.
-- Remember only generated chunks physically surveyed by the runner, within
-- the same 32-tile chart request. Never expand visibility from a query.
local function survey(c)
  local p=c.position
  c.force.chart(c.surface,{{p.x-32,p.y-32},{p.x+32,p.y+32}})
  if not game.players or #game.players~=0 then return end
  local s=state();s.explored=s.explored or {}
  local seen=s.explored[c.surface.index] or {}
  s.explored[c.surface.index]=seen
  for x=math.floor(p.x/32)-1,math.floor(p.x/32)+1 do
    for y=math.floor(p.y/32)-1,math.floor(p.y/32)+1 do
      if math.abs(x*32+16-p.x)<=32 and math.abs(y*32+16-p.y)<=32 and c.surface.is_chunk_generated({x,y}) then
        seen[x..','..y]=true
      end
    end
  end
end
local function find_unit(id)
  local s=state();local c=actor();s.entity_index=s.entity_index or {}
  local e=s.entity_index[id]
  if e and e.valid and e.unit_number==id then return e end
  e=game.get_entity_by_unit_number(id)
  -- Vanilla buildings need not have the get-by-unit-number prototype flag.
  -- Recover old-save references from immutable build receipts without a global scan.
  if not e then
    for _,receipt in pairs(s.receipts) do
      local ref=receipt.result
      if receipt.status=='done' and ref and ref.committed and ref.unit_number==id and ref.position and ref.name then
        local candidate=c.surface.find_entity(ref.name,ref.position)
        if candidate and candidate.valid and candidate.unit_number==id then e=candidate;break end
      end
    end
  end
  if e and e.valid then s.entity_index[id]=e;return e end
  s.entity_index[id]=nil
end
-- Use only before any gameplay side effect. Unknown failures stay uncertain.
local function require_before_action(ok,message)
  if not ok then error({runner_rejection=true,code='precondition',outcome='not_started',message=message}) end
end
local function entity(a)
  local c=actor()
  if a.unit_number and not a.position then
    local found=find_unit(integer(a.unit_number,1,1000000000))
    require_before_action(found and found.valid and found.surface==c.surface and charted(found.position),'Entity unavailable or uncharted')
    if a.name then require_before_action(found.name==a.name,'Entity identity changed') end
    return found
  end
  local p=pos(a.position)
  require_before_action(charted(p),'Unexplored position')
  require_before_action(type(a.name)=='string','Expected entity name is required')
  local e=c.surface.find_entity(a.name,p)
  require_before_action(e and e.valid, 'Entity missing or changed; observe again')
  if a.unit_number then require_before_action(e.unit_number==a.unit_number,'Entity identity changed') end
  if e.unit_number then local s=state();s.entity_index=s.entity_index or {};s.entity_index[e.unit_number]=e end
  return e
end
local function reachable(e)
  if not actor().can_reach_entity(e) then
    error({runner_rejection=true,code='out_of_reach',outcome='not_started',message='Out of reach; walk closer first'})
  end
end
local function inventory(inv) return inv and inv.valid and inv.get_contents() or {} end
local function reference(e)
  if e.unit_number then local s=state();s.entity_index=s.entity_index or {};s.entity_index[e.unit_number]=e end
  return {name=e.name,type=e.type,position=e.position,unit_number=e.unit_number}
end
local function describe(e)
  local v=reference(e)
  v.direction=e.direction;v.health=e.health;v.force=e.force.name;v.bounds=e.bounding_box
  local warnings={}
  local function capture(label,fn)
    local ok,err=pcall(fn)
    if not ok then warnings[#warnings+1]=label..': '..tostring(err) end
  end
  capture('reach',function() v.reachable=actor().can_reach_entity(e) end)
  if e.type=='resource' then v.amount=e.amount end
  capture('status',function()
    v.status=e.status;v.energy=e.energy;v.electric_network_id=e.electric_network_id
    if defines.entity_status then for label,code in pairs(defines.entity_status) do
      if code==e.status then v.status_name=label;break end
    end end
  end)
  if e.type~='resource' and e.type~='tree' and e.type~='item-entity' then
    capture('inventories',function()
      v.inventories={}
      for i=1,e.get_max_inventory_index() do
        local inv=e.get_inventory(i)
        if inv then v.inventories[#v.inventories+1]={index=i,name=e.get_inventory_name(i),items=inventory(inv)} end
      end
    end)
  end
  if e.type=='mining-drill' or e.type=='inserter' then
    capture('output',function()
      v.drop_position=e.drop_position
      local target=e.drop_target;v.drop_target=target and reference(target) or nil
      if e.type=='inserter' then v.pickup_position=e.pickup_position end
      if e.type=='mining-drill' then
        v.output_note='Mined items exit at drop_position. Inspect the receiver or use pickup for ground items; do not assume an internal output inventory.'
      end
    end)
  end
  if e.type=='item-entity' then
    capture('ground_stack',function()
      local st=e.stack
      if st.valid_for_read then v.stack={name=st.name,count=st.count,quality=st.quality.name} end
    end)
  end
  if e.type=='electric-pole' then capture('power',function()
    local stat=e.electric_network_statistics
    if stat then v.power_production=stat.input_counts;v.power_consumption=stat.output_counts end
  end) end
  if e.type=='assembling-machine' or e.type=='furnace' or e.type=='rocket-silo' then capture('recipe',function()
    local recipe=e.get_recipe();v.recipe=recipe and recipe.name or nil;v.crafting_progress=e.crafting_progress
  end) end
  capture('fluids',function()
    v.fluids={}
    if script.active_mods.base:match('^2%.1%.') then
      for i=1,e.fluids_count do v.fluids[#v.fluids+1]={index=i,fluid=e.get_fluid(i)} end
    else
      local box=e.fluidbox
      if box then for i=1,#box do v.fluids[#v.fluids+1]={index=i,fluid=box[i]} end end
    end
  end)
  if e.type=='transport-belt' or e.type=='underground-belt' or e.type=='splitter' then capture('belts',function()
    v.lines={};v.connections={inputs={},outputs={}}
    local neighbours=e.belt_neighbours
    if neighbours then for _,kind in ipairs({'inputs','outputs'}) do
      for _,n in pairs(neighbours[kind] or {}) do v.connections[kind][#v.connections[kind]+1]=reference(n) end
    end end
    for i=1,e.get_max_transport_line_index() do
      v.lines[#v.lines+1]={index=i,items=e.get_transport_line(i).get_contents()}
    end
  end) end
  if #warnings>0 then v.inspection_warnings=warnings end
  return v
end
local function committed(e)
  -- Mutation success must not be reclassified as failure by optional telemetry.
  local ok,result=pcall(describe,e)
  if not ok then local err=tostring(result);result=reference(e);result.inspection_warnings={err} end
  result.committed=true;result.tick=game.tick
  return result
end
local function module_owner(e)
  for id,m in pairs(state().modules) do
    for _,n in ipairs(m.entities) do if n==e.unit_number then return id end end
  end
end
local function editable(e)
  require_before_action(not module_owner(e),'Registered module is protected. Expand alongside it; do not mutate its entities.')
end
local function busy()
  local j=state().job
  assert(not j or j.status~='running','A character job is already running; poll or cancel it')
end
local function finish(status,reason)
  local s=state(); local c=s.character
  s.job.status=status; s.job.reason=reason; s.job.finished_tick=game.tick
  if c and c.valid then
    c.walking_state={walking=false,direction=defines.direction.north}
    c.mining_state={mining=false}
  end
end
local function newjob(kind, ticks)
  busy()
  local j={kind=kind,status='running',started_tick=game.tick,deadline=game.tick+ticks}
  state().job=j; return j
end
local function hello()
  local s=state();local c=actor()
  assert(s.initialized~=false,'Bootstrap incomplete; inspect server log before recovery')
  return {protocol=PROTOCOL,world_id=s.world_id,game_version=script.active_mods.base,
    bridge_version=script.active_mods['factorio-runner'],bridge_revision=REVISION,tick=game.tick,
    character=c.unit_number,surface=c.surface.name,force=c.force.name,
    rules='base-game, peaceful, bounded character actions, charted-map observations',
    capabilities={'observe','scan','inspect','placement','walk','mine','craft','build','transfer','set_recipe',
      'research','rotate','launch','recipes','technology','job','cancel','modules','register_module','evidence','checkpoint','action_status','pickup','resources','viewers','follow','unfollow','entity','build_sites','spatial','layout','approach','announce'}}
end
local function recipe_categories(recipe)
  -- 2.1 removed category/additional_categories in favor of categories.
  if script.active_mods.base:match('^2%.1%.') then return recipe.categories end
  local result={recipe.category}
  for _,category in ipairs(recipe.additional_categories or {}) do result[#result+1]=category end
  return result
end
-- Let Factorio measure the actual font and wrap the complete captions. A
-- transparent spacer absorbs unused height, so only the bottom bar is painted.
local function update_hud(p)
  local s=state();local c=actor()
  local root=p.gui.screen
  if root.runner_status then root.runner_status.destroy() end -- saved pre-15 frame
  local dock=root.runner_dock
  if not dock then
    dock=root.add{type='flow',name='runner_dock',direction='vertical'}
    dock.style.vertical_spacing=0
    dock.style.vertical_align='bottom'
    local gap=dock.add{type='empty-widget',name='gap',ignored_by_interaction=true}
    gap.style.vertically_stretchable=true
    gap.style.vertically_squashable=true
    local bar=dock.add{type='frame',name='runner_status',direction='vertical'}
    bar.style.padding=12
    bar.style.vertically_stretchable=false
    local pane=bar.add{type='scroll-pane',name='body',
      horizontal_scroll_policy='never',vertical_scroll_policy='auto'}
    pane.style.padding=0
    pane.style.vertically_stretchable=false
    local row=pane.add{type='flow',name='ribbon',direction='horizontal'}
    row.style.horizontal_spacing=12
    row.style.vertical_align='center'
    for _,name in ipairs({'brand','story','stats'}) do
      local column=row.add{type='flow',name=name,direction='vertical'}
      column.style.vertical_spacing=2
      for _,line in ipairs({'headline','detail'}) do
        local label=column.add{type='label',name=line,caption=''}
        label.style.single_line=false
        label.style.vertically_squashable=false
      end
    end
  end
  local scale=p.display_scale
  local screen=p.display_resolution
  local width=math.max(1,math.floor(screen.width/scale)-16)
  local compact=width<720 or screen.height/scale<560
  -- Cap only the scroll viewport for unusually long messages. The frame
  -- itself has no fixed height and shrinks again when the text gets shorter.
  local height=math.max(1,math.floor(screen.height/scale*0.40)-8)
  dock.style.width=width
  dock.style.height=height
  dock.location={x=math.floor(8*scale),y=math.max(0,screen.height-math.ceil((height+8)*scale))}
  local frame=dock.runner_status
  frame.style.width=width
  frame.body.style.width=math.max(1,width-24)
  frame.body.style.maximal_height=math.max(1,height-24)
  local row=frame.body.ribbon
  local brand=width>=450 and (compact and 132 or 194) or 0
  local stats=width>=1220 and 282 or 0
  row.brand.visible=brand>0
  row.stats.visible=stats>0
  -- Reserve room for frame padding and the optional vertical scrollbar.
  local space=width-52-(brand>0 and brand+12 or 0)-(stats>0 and stats+12 or 0)
  local n=s.narration or {}
  local job=s.job
  local green,amber,red={r=0.39,g=1,b=0.61},{r=1,g=0.75,b=0.32},{r=1,g=0.39,b=0.39}
  local white={r=0.97,g=0.97,b=0.96}
  local action=n.action or ''
  local objective=n.objective or ''
  if objective=='' then objective='Preparing the next work order' end
  local waiting=action:match('^awaiting_load:')
  local blocked=not waiting and n.blocker and n.blocker~=''
  local phase,tint='PLANNING',amber
  if waiting then phase='WAITING'
  elseif blocked then phase,tint='BLOCKED',red
  elseif job and job.status=='running' then phase=job.kind=='mine' and 'MINING' or 'WALKING'
  elseif action:match('^Completed ') then phase,tint='DONE',green
  elseif action:match('^Executing ') then
    phase=({gather='GATHER',craft='CRAFTING',smelt='SMELTING',navigate='MOVING',build_cell='BUILDING'})[action:sub(11)] or 'WORKING'
  end
  local coords=string.format('X %.1f    Y %.1f',c.position.x,c.position.y)
  local force=c.force
  local research=force.current_research and
    (string.format('%d%%  ',math.floor(force.research_progress*100))..force.current_research.name:gsub('%-',' ')) or 'No active research'
  local detail,color=action~='' and action or 'Observing the factory',tint
  if waiting then detail,color='Steam online. Waiting for science packs',amber
  elseif blocked then detail,color=n.blocker:gsub('__factorio%-runner__/control%.lua:%d+: ',''),red
  elseif n.outcome and n.outcome~='' then detail,color='Last  '..n.outcome:gsub('(%a)%-(%a)','%1 %2'),green
  elseif stats==0 and force.current_research then detail,color=research,amber end
  local tip=objective..'\n'..action..'\n'..detail..'\n'..coords..'\n'..research
  frame.tooltip=tip
  local function line(label,text,w,ink,role)
    label.style.font=compact and 'runner-hud-compact' or role=='title' and 'runner-hud-title' or 'runner-hud-body'
    label.style.width=w
    label.style.font_color=ink
    label.caption=text
    label.tooltip=tip
  end
  if brand>0 then
    line(row.brand.headline,'Factorio AI',brand,{r=1,g=0.88,b=0.69},'title')
    line(row.brand.detail,phase,brand,tint)
  end
  line(row.story.headline,brand>0 and objective or phase..'  '..objective,math.max(space,1),brand>0 and white or tint)
  line(row.story.detail,detail,math.max(space,1),color)
  if stats>0 then
    line(row.stats.headline,coords,stats,white)
    line(row.stats.detail,research,stats,amber)
  end
  p.game_view_settings.show_entity_info=true
  p.game_view_settings.show_research_info=true
  p.game_view_settings.show_minimap=true
end
local function start_camera(p,c,s)
  local zoom=s.viewer_zoom[p.index] or 1
  p.set_controller{type=defines.controllers.cutscene,start_position=c.position,start_zoom=zoom,
    waypoints={{target=c,transition_time=1,time_to_wait=216000,zoom=zoom}}}
  s.followers[p.index]=c.unit_number;s.viewer_error=nil
end
local function follow_player(p,force)
  local s=state();local c=actor()
  if not p.connected or s.viewer_disabled[p.index] then return end
  if s.craft_lock and s.craft_viewer==p.index then return end
  if not force and s.followers[p.index]==c.unit_number and p.controller_type==defines.controllers.cutscene then return end
  if p.controller_type==defines.controllers.cutscene then p.exit_cutscene() end
  -- Detach the human avatar; the camera returns to spectator, never human control.
  p.set_controller{type=defines.controllers.spectator}
  p.teleport(c.position,c.surface)
  start_camera(p,c,s)
end
-- Associate the AI character only for a real trigger craft. The viewer
-- must already be following the independent runner.
local function eligible_follower(c)
  local s=state()
  if s.craft_viewer or #game.connected_players~=1 or c.player or c.associated_player then return nil end
  local p=game.connected_players[1]
  -- Only the connected LuaPlayer supports this setting. Reading it from
  -- the independent character throws "Not a player." after a viewer joins.
  if p and p.connected and p.force==c.force and p.cheat_mode==false and
     not s.viewer_disabled[p.index] and s.followers[p.index]==c.unit_number and
     p.controller_type==defines.controllers.cutscene then return p end
end
local function trigger_viewer(c)
  -- Optional research support cannot prevent an authoritative world read.
  -- Fail closed on a capability error and recheck before the actual craft.
  local ok,p=pcall(eligible_follower,c)
  if not ok then return nil,string.sub(tostring(p),1,200) end
  return p
end
local function release_craft_viewer(s,leaving)
  local c=s.character
  local p=s.player_craft and game.get_player(s.craft_viewer)
  s.player_craft=nil -- exit_cutscene can immediately raise cancellation
  if p and p.valid and p.connected then
    if p.controller_type==defines.controllers.cutscene and p.cutscene_character==c then p.exit_cutscene() end
    if p.controller_type==defines.controllers.character and p.character==c then
      p.set_controller{type=defines.controllers.spectator}
    end
  end
  if c and c.valid and c.associated_player and c.associated_player.index==s.craft_viewer then
    c.associated_player=nil
  end
  local lock=s.craft_lock
  if lock and lock.group.valid then
    if p and p.valid and p.permission_group==lock.group then
      if lock.prior and lock.prior.valid then lock.prior.add_player(p)
      else lock.group.remove_player(p) end
    end
    if #lock.group.players==0 then lock.group.destroy() end
  end
  s.craft_lock=nil;s.craft_viewer=nil
  if p and p.valid and p.connected and not leaving and c and c.valid and c.health>0
      and p.controller_type==defines.controllers.spectator and not s.viewer_disabled[p.index] then
    start_camera(p,c,s)
  end
end
-- The engine can omit production credit if the player leaves character
-- control before the final crafting tick. Keep the sole non-admin follower
-- read-only for this one bounded queue. Never edit an existing group.
local function prepare_player_craft(p,c,s,locked)
  require_before_action(not p.cutscene_character and not p.character,'Viewer already has a character')
  p.exit_cutscene()
  s.craft_viewer=p.index;s.player_craft=true
  local ok,err=pcall(function()
    assert(p.controller_type==defines.controllers.spectator,'Expected spectator')
    if locked then
      assert(p.admin==false,'Cannot restrict admin controls')
      local group=assert(game.permissions.create_group(),'Cannot isolate viewer controls')
      s.craft_lock={group=group,prior=p.permission_group,deadline=game.tick+1800}
      for _,action in pairs(defines.input_action) do
        group.set_allows_action(action,false)
        assert(not group.allows_action(action),'Viewer controls not isolated')
      end
      group.add_player(p)
      assert(p.permission_group==group,'Failed to lock viewer controls')
    end
    p.set_controller{type=defines.controllers.character,character=c}
    if locked then p.zoom=s.viewer_zoom[p.index] or 1 end
    assert(p.controller_type==defines.controllers.character and p.character==c,'Runner character binding failed')
  end)
  if not ok then
    release_craft_viewer(s)
    require_before_action(false,'Player craft unavailable: '..tostring(err))
  end
end
local function viewer_status()
  local s=state();local out={}
  for _,p in pairs(game.connected_players) do
    out[#out+1]={name=p.name,index=p.index,controller=p.controller_type,
      following=s.followers[p.index]==actor().unit_number and
        (p.controller_type==defines.controllers.cutscene or
          (s.craft_lock~=nil and s.craft_viewer==p.index and p.character==s.character)),
      ai_character=actor().unit_number,zoom=s.viewer_zoom[p.index] or 1,disabled=s.viewer_disabled[p.index] or false}
  end
  return {tick=game.tick,mode='spectator-follow',viewers=out,error=s.viewer_error}
end
local function viewer(a)
  if a.player then local p=game.get_player(a.player);assert(p and p.connected,'Viewer not connected');return p end
  assert(#game.connected_players==1,'Specify player when there are zero or multiple viewers')
  return game.connected_players[1]
end
local handlers={}
handlers.announce=function(a)
  local s=state();local n=s.narration or {}
  for _,key in ipairs({'objective','action','blocker','outcome'}) do
    local value=a[key]
    assert(value==nil or (type(value)=='string' and #value<=240),'Public status fields must be <=240 bytes')
    if value then n[key]=value:gsub('[%c%[%]]',' ') end
  end
  s.narration=n
  s.hud_error=nil
  local chat_due=a.chat and (not s.last_chat_tick or game.tick-s.last_chat_tick>=300)
  for _,p in pairs(game.connected_players) do
    local ok,err=pcall(update_hud,p);if not ok then s.hud_error=tostring(err) end
    if chat_due then
      p.print('[AI] '..(n.action or n.objective or 'Status updated'))
    end
  end
  if chat_due then s.last_chat_tick=game.tick end
  return {published=true,tick=game.tick,status=n,hud_error=s.hud_error}
end
handlers.entity=function(a) return describe(entity(a)) end

handlers.viewers=function() return viewer_status() end
handlers.follow=function(a)
  local p=viewer(a);local s=state()
  if a.zoom~=nil then
    assert(finite(a.zoom) and a.zoom>=0.25 and a.zoom<=4,'Zoom must be a number from 0.25 to 4')
    s.viewer_zoom[p.index]=a.zoom
  end
  s.viewer_disabled[p.index]=nil
  if s.player_craft and s.craft_viewer==p.index then return viewer_status() end
  follow_player(p,true);return viewer_status()
end
handlers.unfollow=function(a)
  local p=viewer(a);local s=state()
  if s.craft_viewer==p.index then release_craft_viewer(s,true) end
  s.viewer_disabled[p.index]=true;s.followers[p.index]=nil
  if p.controller_type==defines.controllers.cutscene then p.exit_cutscene() end
  p.set_controller{type=defines.controllers.spectator};return viewer_status()
end
handlers.hello=function() return hello() end
local function machine_blockers()
  local ids={};for id,_ in pairs(state().owned) do ids[#ids+1]=id end
  -- Recent construction first, bounded independently of factory size.
  table.sort(ids,function(a,b) return a>b end)
  local out={};local warnings={}
  local hints={
    no_power='Connect a working electric supply; inspect poles and generation.',
    low_power='Check generation capacity and electric connections.',
    no_fuel='Supply compatible fuel.',
    no_ingredients='Supply the recipe ingredients; inspect named inventories.',
    full_output='Clear or route output before adding more input.',
    not_connected_to_electric_network='Connect this machine to the electric network.'}
  for i=1,math.min(#ids,128) do
    local ok,err=pcall(function()
      local e=find_unit(ids[i])
      if not e or not e.valid then return end
      local label=nil
      for name,code in pairs(defines.entity_status) do if e.status==code then label=name;break end end
      if hints[label] then
        local ref=reference(e);ref.status=label;ref.next_check=hints[label]
        if e.type=='lab' and label=='no_power' then
          ref.next_check='Build/connect electric power before expecting lab science research. This does not explain a separate craft-item technology trigger.'
        end
        out[#out+1]=ref
      end
    end)
    if not ok then warnings[#warnings+1]={unit_number=ids[i],error=tostring(err)} end
  end
  return {blockers=out,checked=math.min(#ids,128),total_owned=#ids,truncated=#ids>128,warnings=warnings,
    note='Known machine statuses, not a complete dependency diagnosis. Idle unused machines may be intentional. Inspect the machine needed for your current milestone.'}
end
handlers.observe=function()
  local c=actor();local s=state()
  local tech=c.force.current_research
  local follower,warning=trigger_viewer(c)
  return {world_id=s.world_id,tick=game.tick,trigger_craft_available=follower~=nil,
    locked_player_trigger=follower~=nil and follower.admin==false and game.permissions~=nil,
    trigger_craft_warning=warning,shore_survey=true,steam_layout=true,player_trigger=true,character={position=c.position,health=c.health,
    unit_number=c.unit_number,inventory=inventory(c.get_main_inventory()),crafting_queue=c.crafting_queue},
    research=tech and tech.name or nil,research_progress=c.force.research_progress,
    job=s.job and {kind=s.job.kind,status=s.job.status,deadline=s.job.deadline,reason=s.job.reason} or nil,launch_count=#s.launches,modules=s.modules,
    production=c.force.get_item_production_statistics(c.surface).input_counts,diagnostics=machine_blockers()}
end
handlers.scan=function(a)
  local c=actor();local center=pos(a.center or c.position)
  local radius=integer(a.radius or 16,1,64);local offset=integer(a.offset or 0,0,1000000)
  local limit=integer(a.limit or 200,1,500)
  local filter={area={{center.x-radius,center.y-radius},{center.x+radius,center.y+radius}}}
  if a.name then filter.name=a.name end
  if a.type then filter.type=a.type end
  local found={}
  for _,e in pairs(c.surface.find_entities_filtered(filter)) do
    if charted(e.position) then found[#found+1]=e end
  end
  table.sort(found,function(x,y)
    if x.position.x~=y.position.x then return x.position.x<y.position.x end
    if x.position.y~=y.position.y then return x.position.y<y.position.y end
    return x.name<y.name
  end)
  local out={}
  for i=offset+1, math.min(#found,offset+limit) do
    local e=found[i];reference(e) -- Cache charted entities for unit-ID tools.
    out[#out+1]={name=e.name,type=e.type,position=e.position,direction=e.direction,
      unit_number=e.unit_number,bounds=e.bounding_box,amount=e.type=='resource' and e.amount or nil}
  end
  local tiles={}
  if a.tiles then
    for x=math.floor(center.x-radius),math.floor(center.x+radius) do
      for y=math.floor(center.y-radius),math.floor(center.y+radius) do
        local p={x=x,y=y}
        if charted(p) then
          local t=c.surface.get_tile(x,y)
          if t.collides_with('water_tile') then tiles[#tiles+1]={position=p,name=t.name} end
        end
      end
    end
  end
  return {tick=game.tick,entities=out,water=tiles,total=#found,
    next_offset=offset+limit<#found and offset+limit or nil,
    note='Only charted chunks; absent unexplored tiles are unknown. Pagination is live, not a frozen snapshot.'}
end
handlers.inspect=function(a) return describe(entity(a)) end
handlers.pickup=function(a)
  busy();local c=actor();local e=entity(a)
  require_before_action(e.type=='item-entity','Expected a ground item')
  require_before_action(distance(c.position,e.position)<=c.item_pickup_distance,'Ground item out of pickup reach; walk closer')
  local st=e.stack;require_before_action(st.valid_for_read,'Ground item no longer exists')
  local item=st.name;local count=st.count
  local moved=c.insert(st)
  if moved==count then e.destroy() elseif moved>0 then st.count=count-moved end
  return {committed=true,item=item,moved=moved,remaining=count-moved,tick=game.tick}
end
handlers.resources=function(a)
  local c=actor();local center=pos(a.center or c.position)
  local radius=integer(a.radius or 256,1,512);local groups={}
  for _,e in pairs(c.surface.find_entities_filtered{type='resource',area={{center.x-radius,center.y-radius},{center.x+radius,center.y+radius}}}) do
    if charted(e.position) and (not a.name or a.name==e.name) then
      local g=groups[e.name] or {name=e.name,tiles=0,amount=0,bounds={e.position.x,e.position.y,e.position.x,e.position.y},nearest={}}
      groups[e.name]=g;g.tiles=g.tiles+1;g.amount=g.amount+e.amount
      local b=g.bounds;b[1]=math.min(b[1],e.position.x);b[2]=math.min(b[2],e.position.y);b[3]=math.max(b[3],e.position.x);b[4]=math.max(b[4],e.position.y)
      local ref=reference(e);ref.amount=e.amount;ref.distance=distance(c.position,e.position)
      g.nearest[#g.nearest+1]=ref
      table.sort(g.nearest,function(x,y) return x.distance<y.distance end)
      if #g.nearest>5 then table.remove(g.nearest) end
    end
  end
  return {tick=game.tick,resources=groups,note='Charted resources only. Nearest is geometric distance, not proof of a reachable path. Bounds may include separate patches.'}
end
handlers.recipes=function(a)
  local c=actor();local out={}
  for name,r in pairs(c.force.recipes) do
    local matches=(not a.name or a.name==name) and (not a.query or name:find(a.query,1,true))
    if a.product then
      local produces=false;for _,product in pairs(r.products) do if product.name==a.product then produces=true end end
      matches=matches and produces
    end
    if matches and (not a.enabled_only or r.enabled) then
      out[#out+1]={name=name,enabled=r.enabled,categories=recipe_categories(r),energy=r.energy,
        ingredients=r.ingredients,products=r.products}
    end
  end
  table.sort(out,function(x,y) return x.name<y.name end)
  return out
end
handlers.technology=function(a)
  local out={}
  for name,t in pairs(actor().force.technologies) do
    if not a.name or a.name==name then
      local prereqs={};local missing={}
      for k,prereq in pairs(t.prerequisites) do
        prereqs[#prereqs+1]=k;if not prereq.researched then missing[#missing+1]=k end
      end
      table.sort(missing)
      local trigger=t.prototype.research_trigger
      table.sort(prereqs)
      out[#out+1]={name=name,researched=t.researched,enabled=t.enabled,prerequisites=prereqs,
        ingredients=t.research_unit_ingredients,count=t.research_unit_count,energy=t.research_unit_energy,effects=t.prototype.effects,
        research_mode=trigger and 'trigger' or 'science',trigger=trigger,missing_prerequisites=missing}
    end
  end
  table.sort(out,function(x,y) return x.name<y.name end)
  return out
end
handlers.job=function() local j=state().job;if not j then return {status='idle'} end;return {action_id=j.action_id,kind=j.kind,status=j.status,deadline=j.deadline,reason=j.reason,target=j.target,finished_tick=j.finished_tick} end
handlers.cancel=function() if state().job and state().job.status=='running' then finish('cancelled','requested') end;return handlers.job() end
handlers.walk=function(a)
  local c=actor(); local target=pos(a.position)
  require_before_action(distance(c.position,target)<=128,'Walk in segments of at most 128 tiles')
  local j=newjob('walk',integer(a.max_ticks or 3600,60,7200))
  j.target=target;j.last_position=c.position;j.last_progress=game.tick
  j.path_id=c.surface.request_path{bounding_box=c.prototype.collision_box,
    collision_mask=c.prototype.collision_mask,start=c.position,goal=target,
    force=c.force,radius=0.5,entity_to_ignore=c,can_open_gates=true}
  return j
end
handlers.approach=function(a)
  local c=actor();local e=entity(a)
  if c.can_reach_entity(e) then return {status='done',already_in_reach=true,tick=game.tick} end
  local b=e.bounding_box;local candidates={};local seen={}
  local reach=e.type=='resource' and c.resource_reach_distance or c.reach_distance
  local function add(p)
    local nearest={x=math.max(b.left_top.x,math.min(p.x,b.right_bottom.x)),y=math.max(b.left_top.y,math.min(p.y,b.right_bottom.y))}
    local gap=e.type=='resource' and distance(p,e.position) or distance(p,nearest)
    -- Leave margin for the pathfinder's 0.5-tile goal radius. Engine reach at arrival
    -- remains authoritative; candidate geometry is only a conservative proposal.
    if gap>math.max(0,reach-0.6) then return end
    local key=p.x..','..p.y
    if not seen[key] and c.surface.can_place_entity{name='character',position=p,force=c.force} then
      seen[key]=true;candidates[#candidates+1]=p
    end
  end
  if e.type=='resource' then add(e.position) end
  local margin=0.6
  local x=math.max(b.left_top.x,math.min(c.position.x,b.right_bottom.x))
  local y=math.max(b.left_top.y,math.min(c.position.y,b.right_bottom.y))
  add{x=x,y=b.left_top.y-margin};add{x=x,y=b.right_bottom.y+margin}
  add{x=b.left_top.x-margin,y=y};add{x=b.right_bottom.x+margin,y=y}
  for x=math.floor(b.left_top.x)-1,math.ceil(b.right_bottom.x)+1 do
    for _,y in ipairs({math.floor(b.left_top.y)-1,math.ceil(b.right_bottom.y)+1}) do
      local p={x=x+0.5,y=y+0.5}
      add(p)
    end
  end
  for y=math.floor(b.left_top.y),math.ceil(b.right_bottom.y) do
    for _,x in ipairs({math.floor(b.left_top.x)-1,math.ceil(b.right_bottom.x)+1}) do
      local p={x=x+0.5,y=y+0.5}
      add(p)
    end
  end
  table.sort(candidates,function(x,y) return distance(c.position,x)<distance(c.position,y) end)
  local attempt=integer(a.attempt or 0,0,15)
  require_before_action(candidates[attempt+1],'No free approach candidate; inspect obstacles')
  local j=handlers.walk{position=candidates[attempt+1],max_ticks=a.max_ticks}
  j.approach_entity=e
  return {kind=j.kind,status=j.status,deadline=j.deadline,target=j.target,interaction_target=reference(e)}
end
handlers.mine=function(a)
  local c=actor();local e=entity(a);reachable(e);editable(e)
  require_before_action(e.type=='resource' or e.type=='tree' or e.type=='simple-entity' or state().owned[e.unit_number],
    'Can only mine natural resources or unregistered entities built by this runner')
  require_before_action(e.minable,'Entity is not mineable')
  local target_count=nil
  if a.item or a.count then
    require_before_action(type(a.item)=='string' and a.count,'Provide both item and count for bounded inventory mining')
    local products=e.prototype.mineable_properties.products or {};local found=false
    for _,product in pairs(products) do if product.name==a.item and (not product.type or product.type=='item') then found=true end end
    require_before_action(found,'Requested item is not a mining product of this entity')
    target_count=c.get_item_count{name=a.item,quality='normal'}+integer(a.count,1,500)
  end
  local j=newjob('mine',integer(a.ticks or 120,1,1800))
  j.target_item=a.item;j.target_count=target_count
  j.target=e.position;j.entity=e;j.entity_name=e.name
  -- Never hover by position. A lab or drill can cover the requested ore.
  c.selected=e
  if c.selected~=e then finish('blocked','mining_selection_mismatch') end
  return {status=j.status,kind=j.kind,deadline=j.deadline}
end
handlers.craft=function(a)
  local c=actor();local r=c.force.recipes[a.recipe]
  require_before_action(r and r.enabled,'Recipe unavailable')
  local spec={recipe=a.recipe,count=integer(a.count or 1,1,1000)}
  local s=state()
  local crafter=c
  require_before_action(not a.locked_player or (a.player_craft==true and a.recipe=='lab'
    and a.trigger_technology=='automation-science-pack'),'Locked follower only supports the lab trigger')
  require_before_action(not a.player_craft or a.trigger_technology,'Need a live craft trigger')
  if a.trigger_technology then
    local t=c.force.technologies[a.trigger_technology]
    local tr=t and t.prototype.research_trigger
    local item=tr and tr.item
    if type(item)=='table' then item=item.name end
    local product=r.products[1]
    require_before_action(t and t.enabled and not t.researched and tr and tr.type=='craft-item'
      and (tr.count or 1)==1 and spec.count==1 and #r.products==1 and product.type=='item'
      and product.name==item and product.amount==1 and (product.probability or 1)==1
      and (product.independent_probability or 1)==1,'Trigger or recipe changed')
    for _,prereq in pairs(t.prerequisites) do require_before_action(prereq.researched,'Prerequisite missing') end
    local p,warning=trigger_viewer(c)
    require_before_action(p and (not c.crafting_queue or #c.crafting_queue==0),
      warning or 'Need one eligible follower and an idle AI')
    -- The controller prepares direct ingredients first. Check those items on
    -- the AI itself, without asking a spectator for a craftable recipe count.
    local required={}
    for _,input in pairs(r.ingredients) do
      require_before_action(input.type=='item','Trigger requires non-item ingredients')
      required[input.name]=(required[input.name] or 0)+input.amount
    end
    for name,count in pairs(required) do
      require_before_action(c.get_item_count{name=name,quality='normal'}>=count,'Missing trigger ingredient: '..name)
    end
    if a.player_craft then
      prepare_player_craft(p,c,s,a.locked_player)
      crafter=p
    else
      -- Preserve the semantics of outstanding revision 12 receipts.
      c.associated_player=p
      s.craft_viewer=p.index
    end
  end
  -- A cutscene player has no manual crafter in 2.1. Queue while bound to
  -- the runner, then restore the camera immediately unless input is locked.
  local ok,n=pcall(function()
    local queued=crafter.begin_crafting(spec)
    if queued>0 and a.player_craft and not a.locked_player then
      start_camera(crafter,c,s)
      assert(crafter.controller_type==defines.controllers.cutscene and
             crafter.cutscene_character==c,'Follower camera binding failed after queue')
    end
    return queued
  end)
  -- A post-queue camera failure may have consumed ingredients. Preserve the
  -- unknown outcome and never submit a second craft automatically.
  if not ok or n==0 then
    if a.trigger_technology then release_craft_viewer(s) end
    if not ok then error(n) end
    require_before_action(false,'Crafting could not start; inspect inventory/recipe')
  end
  return {queued=n,requested=a.count or 1,partial=n<(a.count or 1),tick=game.tick}
end
local function build_spec(a)
  local c=actor();local p=pos(a.position)
  require_before_action(charted(p),'Cannot build in unexplored terrain')
  require_before_action(distance(c.position,p)<=c.build_distance,'Build is out of reach')
  local item=prototypes.item[a.item]
  require_before_action(item and item.place_result,'Item must place an entity')
  -- Match Factorio's placement grid before reach/protection checks and report it.
  local direction=integer(a.direction or 0,0,15)
  require_before_action(direction%4==0,'Use cardinal directions: north=0, east=4, south=8, west=12')
  local w=item.place_result.tile_width;local h=item.place_result.tile_height
  if direction==4 or direction==12 then w,h=h,w end
  if w and h then
    p.x=w%2==0 and math.floor(p.x+0.5) or math.floor(p.x)+0.5
    p.y=h%2==0 and math.floor(p.y+0.5) or math.floor(p.y)+0.5
    require_before_action(distance(c.position,p)<=c.build_distance,'Snapped build is out of reach')
  end
  local spec={name=item.place_result.name,position=p,direction=direction,force=c.force.name}
  if a.belt_to_ground_type then
    require_before_action(a.belt_to_ground_type=='input' or a.belt_to_ground_type=='output','Invalid underground belt endpoint')
    spec.type=a.belt_to_ground_type
  end
  for _,m in pairs(state().modules) do
    local b=m.bounds;local box=item.place_result.collision_box
    local reach=math.max(math.abs(box.left_top.x),math.abs(box.left_top.y),math.abs(box.right_bottom.x),math.abs(box.right_bottom.y))
    require_before_action(p.x+reach<b[1] or p.x-reach>b[3] or p.y+reach<b[2] or p.y-reach>b[4], 'Protected module footprint')
  end
  return spec
end
handlers.placement=function(a)
  local spec=build_spec(a)
  return {can_place=actor().surface.can_place_entity(spec),spec=spec,tick=game.tick}
end
-- Survey only. The normal build path still enforces character reach.
local function survey_shore(c,expanded)
  local sites,seen={},{}
  local function consider(p)
    local key=p.x..','..p.y
    if seen[key] or not charted(p) then return end
    seen[key]=true
    if c.surface.get_tile(p).collides_with('water_tile') then return end
    for _,m in pairs(state().modules) do
      local b=m.bounds
      if p.x>=b[1]-2 and p.x<=b[3]+2 and p.y>=b[2]-2 and p.y<=b[4]+2 then return end
    end
    for _,d in ipairs({0,4,8,12}) do
      if c.surface.can_place_entity{name='offshore-pump',position=p,direction=d,force=c.force} then
        -- The pump tile itself is often walkable until built. Keep the
        -- character and the pathfinder's arrival margin off the footprint.
        for _,step in ipairs({{3,0},{-3,0},{0,3},{0,-3},{3,3},{-3,3},{3,-3},{-3,-3}}) do
          local stand={x=p.x+step[1],y=p.y+step[2]}
          if charted(stand) and c.surface.can_place_entity{name='character',position=stand,force=c.force} then
            sites[#sites+1]={position=p,direction=d,stand=stand}
            return
          end
        end
      end
    end
  end
  for _,center in ipairs({c.position,c.force.get_spawn_position(c.surface)}) do
    local tiles=c.surface.find_tiles_filtered{collision_mask='water_tile',position=center,radius=64}
    for _,tile in ipairs(tiles) do
      local p=tile.position
      if charted(p) then
        for _,offset in ipairs({{0,-1},{1,0},{0,1},{-1,0}}) do
          consider{x=p.x+0.5+offset[1],y=p.y+0.5+offset[2]}
          if #sites>=(expanded and 48 or 8) then return {tick=game.tick,sites=sites} end
        end
      end
    end
  end
  return {tick=game.tick,sites=sites}
end
handlers.build_sites=function(a)
  if a.survey then
    assert(a.item=='offshore-pump','Shore survey supports offshore pumps only')
    return survey_shore(actor(),a.expanded)
  end
  local c=actor();local center=pos(a.center or c.position)
  local radius=integer(a.radius or 4,1,8);local found={};local seen={}
  for x=math.floor(center.x-radius),math.floor(center.x+radius) do
    for y=math.floor(center.y-radius),math.floor(center.y+radius) do
      local ok,spec=pcall(build_spec,{item=a.item,position={x=x,y=y},direction=a.direction})
      if ok and c.surface.can_place_entity(spec) then
        local key=spec.position.x..','..spec.position.y
        if not seen[key] then seen[key]=true;found[#found+1]=spec end
      end
    end
  end
  table.sort(found,function(x,y) return distance(center,x.position)<distance(center,y.position) end)
  while #found>8 do table.remove(found) end
  return {tick=game.tick,sites=found,note='Reachable build-distance candidates, not reserved. Recheck before construction.'}
end
-- Read-only projected geometry. Uses live prototypes, never temporary entities.
handlers.layout=function(a)
  if a.candidates then
    assert(#a.candidates>=1 and #a.candidates<=24,'Provide 1..24 layout candidates')
    local matches={};local last_error=nil
    for index,entries in ipairs(a.candidates) do
      assert(type(entries)=='table' and #entries<=12,'Expected small cell')
      local ok,result=pcall(handlers.layout,{entities=entries,access=true})
      if ok and result.stand then
        matches[#matches+1]={index=index,stand=result.stand,nodes=result.nodes}
        if #matches>=2 then break end
      elseif not ok then last_error=tostring(result) end
    end
    return {matches=matches,last_error=last_error,tick=game.tick}
  end
  assert(type(a.entities)=='table' and #a.entities>0 and #a.entities<=24,'Provide 1..24 layout entities')
  local c=actor();local nodes={}
  local function rotate(p,d)
    if d==4 then return {x=-p.y,y=p.x} end
    if d==8 then return {x=-p.x,y=-p.y} end
    if d==12 then return {x=p.y,y=-p.x} end
    return {x=p.x,y=p.y}
  end
  for i,v in ipairs(a.entities) do
    local item=prototypes.item[v.item];assert(item and item.place_result,'Unknown placeable item')
    local proto=item.place_result;local d=integer(v.direction or 0,0,15);assert(d%4==0,'Cardinal layout directions required')
    local p=pos(v.position);assert(charted(p),'Layout must be in charted terrain')
    local w,h=proto.tile_width,proto.tile_height
    if d==4 or d==12 then w,h=h,w end
    p.x=w%2==0 and math.floor(p.x+0.5) or math.floor(p.x)+0.5
    p.y=h%2==0 and math.floor(p.y+0.5) or math.floor(p.y)+0.5
    local l=rotate(proto.collision_box.left_top,d);local r=rotate(proto.collision_box.right_bottom,d)
    local b={p.x+math.min(l.x,r.x),p.y+math.min(l.y,r.y),p.x+math.max(l.x,r.x),p.y+math.max(l.y,r.y)}
    for _,m in pairs(state().modules) do local mb=m.bounds
      assert(b[3]<mb[1] or b[1]>mb[3] or b[4]<mb[2] or b[2]>mb[4],'Layout overlaps protected module')
    end
    local n={ref='cell'..(i-1),name=proto.name,type=proto.type,position=p,direction=d,bounds=b,ports={},
      can_place=c.surface.can_place_entity{name=proto.name,position=p,direction=d,force=c.force.name}}
    for _,box in pairs(proto.fluidbox_prototypes or {}) do
      for _,port in pairs(box.pipe_connections) do
        local offset=port.positions[d/4+1]
        assert(offset,'Missing cardinal port geometry')
        n.ports[#n.ports+1]={box=box.index,position={x=p.x+offset.x,y=p.y+offset.y},
          direction=(port.direction+d)%16,connection_type=port.connection_type,flow=port.flow_direction,
          categories=port.connection_category,filter=box.filter and box.filter.name or nil}
      end
    end
    if proto.type=='electric-pole' then
      n.supply=proto.get_supply_area_distance('normal');n.wire=proto.get_max_wire_distance('normal')
    end
    n.electric=proto.electric_energy_source_prototype~=nil
    nodes[#nodes+1]=n
  end
  -- A compact installation is built from a single walkable tile. Keep
  -- clearance for the character and one tile of navigation tolerance.
  local stand=nil
  if a.access then
    for _,node in ipairs(nodes) do if not node.can_place then return {tick=game.tick,nodes=nodes} end end
    local function safe(p)
      for _,node in ipairs(nodes) do
        local b=node.bounds
        if distance(p,node.position)>math.min(c.build_distance,c.reach_distance)-1 then return false end
        if p.x>b[1]-1.35 and p.x<b[3]+1.35 and p.y>b[2]-1.35 and p.y<b[4]+1.35 then return false end
      end
      return charted(p) and (distance(c.position,p)<0.25 or
        c.surface.can_place_entity{name='character',position=p,force=c.force})
    end
    local origin=nodes[1].position
    for dx=-8,8 do
      for dy=-8,8 do
        local p={x=origin.x+dx,y=origin.y+dy}
        if (not stand or distance(p,c.position)<distance(stand,c.position)) and safe(p) then stand=p end
      end
    end
  end
  return {tick=game.tick,nodes=nodes,stand=stand,note='Projected normal-quality cardinal geometry; placement rechecked during execution. Predicted connections require live verification.'}
end
handlers.spatial=function(a)
  assert(type(a.entities)=='table' and #a.entities<=64,'Provide at most 64 entity references')
  local nodes={};local edges={};local warnings={}
  for _,ref in ipairs(a.entities) do
    local e=entity(ref);nodes[#nodes+1]=describe(e)
    local ok,err=pcall(function()
      if script.active_mods.base:match('^2%.1%.') then
        for index,neighbours in pairs(e.fluidbox_neighbours) do
          for _,n in pairs(neighbours) do edges[#edges+1]={kind='fluid',source=e.unit_number,target=n.unit_number,fluidbox=index} end
        end
      end
      if e.type=='transport-belt' or e.type=='underground-belt' or e.type=='splitter' then
        for _,n in pairs(e.belt_neighbours.outputs or {}) do edges[#edges+1]={kind='belt',source=e.unit_number,target=n.unit_number} end
      end
    end)
    if not ok then warnings[#warnings+1]={entity=e.unit_number,error=tostring(err)} end
  end
  return {tick=game.tick,nodes=nodes,edges=edges,warnings=warnings,
    note='Observed fluid/belt edges and per-node electric_network_id. Equal electric network IDs do not prove adequate generation. No inferred proximity connections.'}
end
handlers.build=function(a)
  busy();local c=actor();local spec=build_spec(a)
  require_before_action(c.surface.can_place_entity(spec),'Placement blocked')
  local stack={name=a.item,count=1,quality='normal'}
  require_before_action(c.get_item_count(stack)>=1,'Required item missing from character inventory')
  assert(c.remove_item(stack)==1,'Could not consume build item')
  local success,e=pcall(c.surface.create_entity,spec)
  if not success or not e then c.insert(stack);error('Placement failed; item refunded') end
  if e.unit_number then state().owned[e.unit_number]=true end
  return committed(e)
end
handlers.transfer=function(a)
  busy();local c=actor();local e=entity(a);reachable(e)
  require_before_action(a.direction=='insert' or a.direction=='extract','Transfer direction must be insert/extract')
  local index=a.inventory
  if type(index)=='string' then
    local found=nil
    for i=1,e.get_max_inventory_index() do if e.get_inventory_name(i)==index then found=i;break end end
    require_before_action(found,'Unknown inventory name; inspect entity first');index=found
  end
  local inv=e.get_inventory(integer(index,1,e.get_max_inventory_index()))
  require_before_action(inv,'Inventory does not exist; inspect entity first')
  local main=c.get_main_inventory();local source,dest=main,inv
  if a.direction=='extract' then source,dest=inv,main end
  local stack={name=a.item,count=integer(a.count,1,10000),quality='normal'}
  local available=source.get_item_count(stack)
  stack.count=math.min(stack.count,available)
  require_before_action(stack.count>0,'Source inventory is empty')
  local taken=source.remove(stack);stack.count=taken
  local inserted=dest.insert(stack)
  if inserted<taken then stack.count=taken-inserted;assert(source.insert(stack)==stack.count,'Refund failed') end
  return {moved=inserted,tick=game.tick}
end
handlers.set_recipe=function(a)
  local c=actor();local e=entity(a);reachable(e);editable(e)
  require_before_action(e.type=='assembling-machine','Only assembling machines accept recipes here')
  local r=c.force.recipes[a.recipe];require_before_action(r and r.enabled,'Recipe not unlocked')
  require_before_action(not e.get_recipe(),'Recipe already set: use a new unregistered machine for changes')
  e.set_recipe(a.recipe)
  local actual=e.get_recipe();assert(actual and actual.name==a.recipe,'Machine rejected recipe')
  return committed(e)
end
handlers.research=function(a)
  local f=actor().force;local t=f.technologies[a.technology]
  require_before_action(t and t.enabled and not t.researched,'Technology unavailable or already researched')
  local trigger=t.prototype.research_trigger
  require_before_action(not trigger,'Trigger technology cannot be queued. Read technology.trigger and perform its required action; do not retry research. Trigger: '..helpers.table_to_json(trigger or {}))
  for _,p in pairs(t.prerequisites) do require_before_action(p.researched,'Prerequisite missing: '..p.name) end
  assert(f.add_research(a.technology),'Research queue rejected technology')
  return {technology=a.technology,tick=game.tick}
end
handlers.rotate=function(a)
  local e=entity(a);reachable(e);editable(e)
  require_before_action(state().owned[e.unit_number],'Only rotate runner-built entities')
  assert(e.rotate{reverse=a.reverse or false},'Entity cannot rotate')
  return committed(e)
end
handlers.launch=function(a)
  local e=entity(a);reachable(e)
  require_before_action(e.type=='rocket-silo' and state().owned[e.unit_number],'Expected runner-built rocket silo')
  assert(e.launch_rocket(),'Silo not ready to launch')
  return {ordered=true,tick=game.tick,note='An order is not completion; inspect evidence for finished launch.'}
end
handlers.modules=function() return state().modules end
handlers.register_module=function(a)
  assert(type(a.id)=='string' and a.id:match('^[%w_-]+$') and #a.id<=80,'Invalid module ID')
  assert(not state().modules[a.id],'Module ID already registered')
  assert(type(a.purpose)=='string' and #a.purpose>0,'Module purpose required')
  assert(type(a.bounds)=='table' and #a.bounds==4,'Bounds must be [x1,y1,x2,y2]')
  for _,n in ipairs(a.bounds) do assert(finite(n),'Invalid bounds') end
  local b=a.bounds;assert(b[1]<b[3] and b[2]<b[4] and b[3]-b[1]<=128 and b[4]-b[2]<=128,'Invalid module extent')
  for _,m in pairs(state().modules) do
    local q=m.bounds
    assert(b[3]<q[1] or b[1]>q[3] or b[4]<q[2] or b[2]>q[4],'Module footprints overlap')
  end
  local members={}
  assert(type(a.entities)=='table' and #a.entities>0 and #a.entities<=500,'Provide 1..500 observed entity references')
  for _,ref in ipairs(a.entities) do
    local e=entity(ref);assert(e.unit_number and state().owned[e.unit_number],'Module members must be runner-built')
    assert(not module_owner(e),'Entity already belongs to a module')
    assert(e.position.x>=b[1] and e.position.x<=b[3] and e.position.y>=b[2] and e.position.y<=b[4],'Entity outside module')
    members[#members+1]=e.unit_number
  end
  for _,id in ipairs(a.depends_on or {}) do assert(state().modules[id],'Unknown upstream module') end
  local m={id=a.id,purpose=a.purpose,bounds=b,entities=members,depends_on=a.depends_on or {},
    ports=a.ports or {},registered_tick=game.tick,note='Declared purpose; verify actual flow independently'}
  state().modules[a.id]=m;return m
end
handlers.evidence=function()
  local s=state()
  return {world_id=s.world_id,tick=game.tick,launches=s.launches,protocol=PROTOCOL,
    game_version=script.active_mods.base,bridge_version=script.active_mods['factorio-runner']}
end
handlers.action_status=function(a)
  return state().receipts[a.id] or {unknown=true,note='Do not assume failure after timeout. Inspect world; replay only original ID and original arguments.'}
end
handlers.checkpoint=function() game.server_save();return {requested=true,tick=game.tick,note='Save request is asynchronous; inspect server log for completion.'} end
local function bootstrap(world)
  if storage.runner then assert(storage.runner.world_id==world,'Wrong world identity');return hello() end
  assert(type(world)=='string' and #world>=16,'World identity required')
  local surface=game.surfaces.nauvis;local force=game.forces.player
  local spawn=force.get_spawn_position(surface)
  surface.request_to_generate_chunks(spawn,2);surface.force_generate_chunk_requests()
  local p=surface.find_non_colliding_position('character',spawn,64,1)
  assert(p,'No safe character spawn')
  local c=surface.create_entity{name='character',position=p,force=force}
  assert(c,'Could not create character')
  storage.runner={world_id=world,character=c,modules={},owned={},receipts={},launches={},initialized=false}
  -- Explicit starter kit, granted exactly once. No later item creation API.
  c.insert{name='iron-plate',count=8};c.insert{name='burner-mining-drill',count=1}
  c.insert{name='stone-furnace',count=1};c.insert{name='pistol',count=1};c.insert{name='firearm-magazine',count=10}
  storage.runner.initialized=true
  survey(c)
  return hello()
end
local argument_names={
 hello='',observe='',scan='center radius offset limit name type tiles',inspect='name position unit_number',
 entity='name position unit_number',resources='center radius name',recipes='name query product enabled_only',
 technology='name',job='',modules='',evidence='',viewers='',action_status='id',
 walk='position max_ticks',approach='name position unit_number attempt max_ticks',mine='name position unit_number ticks item count',
 craft='recipe count trigger_technology player_craft locked_player',placement='item position direction belt_to_ground_type',build='item position direction belt_to_ground_type',
 build_sites='item center radius direction survey expanded',spatial='entities',layout='entities access candidates',
 transfer='name position unit_number inventory direction item count',set_recipe='name position unit_number recipe',
 research='technology',rotate='name position unit_number reverse',launch='name position unit_number',cancel='',
 register_module='id purpose bounds entities depends_on ports',checkpoint='',follow='player zoom',unfollow='player',
 pickup='name position unit_number',announce='objective action blocker outcome chat'}
local function validate_arguments(op,args)
  assert(type(args)=='table','Arguments must be an object')
  local allowed={};for key in (argument_names[op] or ''):gmatch('%S+') do allowed[key]=true end
  for key,_ in pairs(args) do assert(allowed[key], 'Unknown '..op..' argument: '..tostring(key)..'. Allowed: '..(argument_names[op] or '')) end
end
remote.add_interface('factorio_runner',{request=function(raw)
  local ok,result=pcall(function()
    assert(type(raw)=='string' and #raw<=65536,'Request exceeds 64 KB')
    local q=helpers.json_to_table(raw);assert(type(q)=='table','Invalid request')
    if q.op=='bootstrap' then return bootstrap(q.world_id) end
    local s=state();assert(q.world_id==s.world_id,'Wrong world identity')
    local fn=handlers[q.op];assert(fn,'Unsupported operation')
    validate_arguments(q.op,q.args or {})
    if reads[q.op] then return fn(q.args or {}) end
    assert(type(q.id)=='string' and #q.id>0 and #q.id<=128,'Stable action ID required')
    local fingerprint=helpers.table_to_json({op=q.op,args=q.args or {}})
    local receipt=s.receipts[q.id]
    if receipt then
      assert(receipt.fingerprint==fingerprint,'Action ID reused with different arguments')
      assert(receipt.status=='done','Previous action failed or outcome uncertain; inspect before replanning')
      return receipt.result
    end
    -- Keep all receipt IDs for the life of the save: never expire and replay old actions.
    s.receipts[q.id]={fingerprint=fingerprint,status='started',tick=game.tick}
    local success,value=pcall(fn,q.args or {})
    if success and (q.op=='walk' or q.op=='mine' or (q.op=='approach' and not value.already_in_reach)) then s.job.action_id=q.id end
    s.receipts[q.id].status=success and 'done' or 'failed'
    if not success then
      local rejected=type(value)=='table' and value.runner_rejection
      s.receipts[q.id].error=rejected and value.message or tostring(value)
      if rejected then s.receipts[q.id].error_code=value.code;s.receipts[q.id].outcome=value.outcome end
      error(value)
    end
    -- Snapshot result so asynchronous jobs cannot mutate historical receipts.
    value=helpers.json_to_table(helpers.table_to_json(value))
    s.receipts[q.id].result=value
    return value
  end)
  if not ok and type(result)=='table' and result.runner_rejection then
    return helpers.table_to_json{ok=false,error=result.message,error_code=result.code,outcome=result.outcome}
  end
  return helpers.table_to_json(ok and {ok=true,result=result} or {ok=false,error=tostring(result)})
end})
script.on_event(defines.events.on_script_path_request_finished,function(event)
  if not storage.runner then return end
  local j=state().job
  if not j or j.status~='running' or j.path_id~=event.id then return end
  if not event.path then finish('blocked',event.try_again_later and 'pathfinder_busy' or 'no_path');return end
  j.path=event.path;j.waypoint=1
end)
-- A disconnected player's associated characters would otherwise log off.
script.on_event(defines.events.on_pre_player_left_game,function(event)
  local s=storage.runner
  if s and s.craft_viewer==event.player_index then release_craft_viewer(s,true) end
end)
local function cutscene_ended(event)
  local s=storage.runner
  if s and s.player_craft and s.craft_viewer==event.player_index then
    release_craft_viewer(s,true)
  end
end
script.on_event(defines.events.on_cutscene_cancelled,cutscene_ended)
script.on_event(defines.events.on_cutscene_finished,cutscene_ended)
script.on_event(defines.events.on_tick,function()
  if not storage.runner then return end
  local s=state();local c=s.character
  if s.craft_lock then
    local p=game.get_player(s.craft_viewer)
    if game.tick>=s.craft_lock.deadline or not p or not p.connected or p.admin
       or p.permission_group~=s.craft_lock.group or p.character~=c or #game.connected_players~=1 then
      release_craft_viewer(s)
    end
  end
  if s.craft_viewer and (not c or not c.valid or c.health<=0 or not c.crafting_queue or #c.crafting_queue==0) then
    release_craft_viewer(s)
  end
  if not c or not c.valid or c.health<=0 then
    if s.job and s.job.status=='running' then finish('failed','character_dead') end
    return
  end
  if game.tick%60==0 then
    for _,p in pairs(game.connected_players) do
      local ok,err=pcall(follow_player,p,false)
      if not ok then s.viewer_error=tostring(err) end
      local hud_ok,hud_err=pcall(update_hud,p);if not hud_ok then s.hud_error=tostring(hud_err) end
    end
  end
  if game.tick%120==0 then survey(c) end
  local j=s.job;if not j or j.status~='running' then return end
  if j.approach_entity then
    if not j.approach_entity.valid then finish('blocked','approach_target_unavailable');return end
    if c.can_reach_entity(j.approach_entity) then finish('done','interaction_reach_verified');return end
  end
  if game.tick>=j.deadline then finish(j.kind=='mine' and 'done' or 'blocked','time_budget');return end
  if j.kind=='mine' then
    if j.target_item and c.get_item_count{name=j.target_item,quality='normal'}>=j.target_count then finish('done','inventory_target');return end
    if not j.entity.valid then finish('done','target_depleted');return end
    if not c.can_reach_entity(j.entity) then finish('blocked','out_of_reach');return end
    if c.selected~=j.entity then finish('blocked','mining_selection_mismatch');return end
    if module_owner(j.entity) then finish('blocked','protected_entity');return end
    c.mining_state={mining=true,position=j.target}
  elseif j.kind=='walk' and j.path then
    local waypoint=j.path[j.waypoint]
    while waypoint and distance(c.position,waypoint.position)<0.3 do
      j.waypoint=j.waypoint+1;waypoint=j.path[j.waypoint]
    end
    if not waypoint then
      if j.approach_entity then finish('blocked','approach_out_of_reach')
      else finish(distance(c.position,j.target)<1 and 'done' or 'blocked','path_end') end
      return
    end
    if distance(c.position,j.last_position)>0.25 then j.last_position=c.position;j.last_progress=game.tick end
    if game.tick-j.last_progress>180 then finish('blocked','no_progress');return end
    local dx=waypoint.position.x-c.position.x;local dy=waypoint.position.y-c.position.y
    local angle=(math.atan2 or math.atan)(dx,-dy)
    local direction=(math.floor(angle/(math.pi/4)+0.5)%8)*2
    c.walking_state={walking=true,direction=direction}
  end
end)
script.on_event(defines.events.on_rocket_launched,function(event)
  if not storage.runner then return end
  local s=state();local silo=event.rocket_silo
  if silo and silo.valid and s.owned[silo.unit_number] then
    s.launches[#s.launches+1]={tick=event.tick,silo=silo.unit_number,
      force=silo.force.name,surface=silo.surface.name,world_id=s.world_id}
  end
end)

script.on_event(defines.events.on_player_joined_game,function(event)
  if not storage.runner then return end
  local p=game.get_player(event.player_index)
  local ok,err=pcall(follow_player,p,true)
  if not ok then state().viewer_error=tostring(err) end
end)

"""Pick one bounded, executable prerequisite from a live rocket research graph."""
import math
import hashlib
import json

from ..factory_plan import inventory_counts, material_plan
from ..rcon import BridgeRejected
from .factory import ASSEMBLER, DRILL, AUTOMATED, Factory
from .knowledge import technology_frontier
from .preflight import craft_options
from .steam import find_installation, science_handoff, service_power


def candidate(name, **args):
    return {'name': name, 'arguments': args}


def failed(c, step):
    signature = hashlib.sha256(json.dumps([step['name'], step['arguments']], sort_keys=True).encode()).hexdigest()
    return c.state.get('failures', {}).get(signature, 0) >= 2


def distance(origin, ref):
    p = ref['position']
    return math.hypot(p['x'] - origin['x'], p['y'] - origin['y'])


def gather(c, item, count):
    if item not in ('iron-ore', 'copper-ore', 'coal', 'stone'):
        return None
    groups = c.client.request('resources', {'name': item, 'radius': 512})['resources'] or {}
    tiles = groups.get(item, {}).get('nearest', [])
    for tile in sorted(tiles, key=lambda t: t.get('amount',0) < min(count,12)):
        if tile.get('name') == item and tile.get('amount', 0) > 0:
            step = candidate('gather', resource=item, position=tile['position'],
                             count=min(count, tile['amount'], 12))
            if not failed(c, step):
                return step
    return None


def furnace_step(c, stock, ore, plate, count):
    # Only runner-owned machines from current diagnostics. Never choose by stale ID.
    refs = c.observation.get('diagnostics', {}).get('blockers', [])
    here = c.observation['character']['position']
    furnaces = [e for e in refs if e.get('name') in ('stone-furnace', 'steel-furnace')]
    modules = c.observation.get('modules') or {}
    protected = {unit for module in modules.values() for unit in module.get('entities', [])}
    for ref in sorted(furnaces, key=lambda e: distance(here, e))[:8]:
        unit = ref['unit_number']
        if unit in protected or any(unit in ids for ids in c.state.get('factory_cells',{}).values()):
            continue
        try:
            e = c.client.request('entity', {'unit_number': unit})
        except BridgeRejected:
            continue
        if e.get('unit_number') != unit or e.get('name') != ref['name'] or e.get('force') != 'player':
            continue
        inv = {i['name']: inventory_counts(i['items']) for i in e['inventories']}
        source = inv.get('crafter_input', inv.get('furnace_source'))
        output = inv.get('crafter_output', inv.get('furnace_result'))
        fuel = inv.get('fuel')
        if source is None or output is None or fuel is None:
            continue
        if e.get('status_name') not in ('no_fuel', 'no_ingredients', 'full_output'):
            continue
        if output[plate]:
            name = 'crafter_output' if 'crafter_output' in inv else 'furnace_result'
            return candidate('collect', unit_number=unit, inventory=name, item=plate,
                             count=min(count, output[plate]))
        if e['status_name'] == 'full_output' or any(output.values()) or any(n for k, n in source.items() if k != ore):
            continue
        if e.get('crafting_progress', 0) or (fuel and not fuel['coal']):
            continue
        # Short batches limit travel and allow the controller to verify output often.
        batch = min(count, 10)
        missing = batch - source[ore] - stock[ore]
        if missing > 0:
            return gather(c, ore, missing)
        if not fuel['coal'] and not stock['coal']:
            return gather(c, 'coal', 2)
        step = candidate('smelt', unit_number=unit, ore=ore, product=plate,
                         count=batch, fuel='coal', fuel_count=1)
        if not failed(c, step):
            return step
    return None


def material_step(c, recipes, stock, item, target):
    plan = material_plan(item, target, recipes, stock)
    if plan['blocked'] or any(k.startswith('fluid:') for k in plan['shortages']):
        return None
    if not plan['steps']:
        return gather(c, item, plan['shortages'].get(item, 0)) if plan['shortages'] else None
    first = plan['steps'][0]
    recipe = next(r for r in recipes if r['name'] == first['recipe'])
    if not recipe['enabled'] or len(recipe['products']) != 1:
        return None
    product = recipe['products'][0]
    if product.get('independent_probability', 1) != 1 or product.get('probability', 1) != 1:
        return None
    if 'smelting' in first['categories']:
        inputs = recipe['ingredients']
        if len(inputs) != 1 or inputs[0]['amount'] != 1 or product.get('amount') != 1:
            return None
        if inputs[0]['name'] not in ('iron-ore', 'copper-ore'):
            return None
        return furnace_step(c, stock, inputs[0]['name'], product['name'], first['crafts'])
    if 'crafting' not in first['categories']:
        return None
    count = min(first['crafts'], 20)
    for ingredient in recipe['ingredients']:
        name = ingredient['name']
        needed = ingredient['amount'] * count - stock[name]
        if needed > 0:
            return gather(c, name, needed)
    return candidate('craft', recipe=recipe['name'], count=count)


def next_step(c):
    """Recompute after every skill. Only the controller can submit a mutation."""
    c.craft_options={}
    c.assembly_ready=False
    char = c.observation['character']
    if char.get('crafting_queue') or (c.observation.get('job') or {}).get('status') == 'running':
        return {'reason': 'Character is busy'}
    stock = inventory_counts(char['inventory'])
    service = service_power(c, stock, failed, gather)
    if service:
        # Prefer already-mined fuel over another trip to hand-mine coal.
        ids=c.state.get('factory_cells',{}).get('fuel')
        if ids and not stock['coal']:
            chest=c.client.request('entity',{'unit_number':ids[0]})
            if chest.get('unit_number')==ids[0] and chest.get('force')=='player' and chest.get('name')=='iron-chest':
                for inv in chest.get('inventories',[]):
                    count=inventory_counts(inv['items'])['coal']
                    if count:
                        take=candidate('collect',unit_number=ids[0],inventory=inv['name'],item='coal',count=min(count,40))
                        if not failed(c,take):
                            return dict(mode='factory',target='boiler fuel',step=take,automatic=True)
        return service
    blocker = c.state.get('blocker') or {}
    if blocker.get('ready_to_collect') and blocker['skill']=='smelt':
        args = blocker['arguments']
        e = c.client.request('entity', {'unit_number': args['unit_number']})
        for inv in e.get('inventories', []):
            if inv['name'] in ('crafter_output', 'furnace_result') and inventory_counts(inv['items'])[args['product']] >= args['count']:
                return {'target': args['product'], 'mode': 'collect', 'step': candidate('smelt', **args)}
    technologies = c.client.request('technology')
    for key, record in c.state.get('trigger_attempts', {}).items():
        tech = next((t for t in technologies if t['name'] == key), None)
        if tech and record['credited'] != tech['researched']:
            record['credited'] = tech['researched']
            c.event('trigger_verified' if record['credited'] else 'trigger_uncredited',
                    technology=key, **record)
            c.save()
            if not record['credited']:
                c.public('Checking research credit', blocker='Craft completed but '+key+' is still locked')
    frontier = technology_frontier(technologies)
    ready = frontier['ready']
    current = c.observation.get('research')
    if current:
        active = next((t for t in technologies if t['name']==current and not t.get('researched')),None)
        if active and active.get('ingredients') and active.get('research_mode')=='science':
            ready = [active]
    if not ready and not frontier['target_researched']:
        return {'reason': 'No ready rocket prerequisite', 'remaining': frontier['remaining_count']}
    recipes = c.client.request('recipes')
    c.craft_options=craft_options(recipes,stock,c.state.get('trigger_attempts',{}),c.observation['tick'])
    disabled={r['name'] for r in recipes if not r.get('enabled')}
    c.craft_options['locked_by_trigger']={effect['recipe']:t['name'] for t in technologies
        if not t.get('researched') and t.get('trigger') and t['name'] in c.state.get('trigger_attempts',{})
        for effect in t.get('effects',[]) if effect.get('type')=='unlock-recipe' and effect.get('recipe') in disabled}
    refs = c.observation.get('diagnostics', {}).get('blockers', [])
    powerless = any(e.get('type') == 'lab' and e.get('status') in
                    ('no_power', 'not_connected_to_electric_network') for e in refs)
    # Use the ready kit before returning to distant mines. Never start a
    # duplicate station after a partial build or because an old lab is idle.
    if (powerless and c.observation.get('steam_layout') and not c.state.get('steam_plant')
            and all(stock[k] for k in ('offshore-pump','boiler','steam-engine','small-electric-pole','lab'))):
        if not stock['coal']:
            fuel = gather(c,'coal',5)
            if fuel:
                return {'mode':'power preparation','target':'boiler fuel','step':fuel}
        else:
            try:
                installation = find_installation(c,stock,failed)
                if installation:
                    return installation
            except BridgeRejected as exc:
                # A rejected read-only projection should not starve an
                # independent craft trigger. Transport failures still propagate.
                c.event('steam_search_blocked',reason=str(exc)[:240])
    factory = None
    if c.observation.get('steam_layout') and any(r['name']==DRILL and r.get('enabled') for r in recipes):
        factory=Factory(c,recipes,stock,failed,gather,material_step)
        diagnosis=factory.read()
        c.assembly_ready=bool(factory.poles and ASSEMBLER in factory.enabled)
        excluded=set(factory.machines)
        if c.assembly_ready:excluded.update(AUTOMATED)
        for item in excluded:
            c.craft_options['direct_crafts'].pop(item,None)
        c.craft_options['machine_products']=sorted(excluded)
        if diagnosis:
            return diagnosis
        action=factory.service()
        if not action and frontier['target_researched']:
            from .campaign import endgame
            return endgame(factory)
        if not action:action=factory.expand()
        if action:
            return action
    if factory and not current:
        for tech in ready:
            trigger=tech.get('trigger') or {}
            if trigger.get('type')!='mine-entity' or 'crude-oil' not in trigger.get('entities',[]):continue
            groups=c.client.request('resources',{'name':'crude-oil','radius':512})['resources'] or {}
            wells=groups.get('crude-oil',{}).get('nearest',[])
            unit=c.state.get('production_units',{}).get('crude-oil')
            if not wells and not unit:
                return factory.survey('crude-oil')
            if not unit and not stock['pumpjack'] and 'pumpjack' in factory.enabled:
                action=factory.make('pumpjack',1)
                if action:return action
            return dict(mode='oil extraction',target=tech['name'],wells=wells,pumpjack=unit,
                        reason='Power the recorded pumpjack and check its outlet' if unit else
                               'Project a pumpjack on a charted well with a connected power route. Verify extraction before refining.')
    # Stock alone cannot establish that a craft trigger was credited.
    for tech in ready:
        trigger = tech.get('trigger') or {}
        if trigger.get('type') != 'craft-item':
            continue
        item = trigger['item']
        if isinstance(item, dict):
            item = item['name']
        quantity = trigger.get('count', 1)
        if quantity != 1:
            # The starter plates and collected goods do not prove production.
            # Ask for only the unproduced balance, in small furnace batches.
            if item in ('iron-plate','copper-plate') and isinstance(c.observation.get('production'),dict):
                remaining = quantity - c.observation['production'].get(item,0)
                if remaining > 0:
                    if factory and factory.lines:
                        action=factory.make(item,stock[item]+min(10,remaining))
                        if action:return action
                    step = material_step(c, recipes, stock, item, stock[item] + min(10,remaining))
                    if step and not failed(c, step):
                        return {'technology':tech['name'], 'target':item, 'mode':'smelting trigger',
                                'remaining':remaining, 'step':step}
            continue
        previous = c.state.get('trigger_attempts', {}).get(tech['name'])
        method = 'character'
        if c.observation.get('trigger_craft_available') is True:
            method = 'player' if c.observation.get('player_trigger') else 'associated'
            if tech['name']=='automation-science-pack' and item=='lab' and c.observation.get('locked_player_trigger'):
                method='locked_player'
        # Only advance to a distinct real crafting method, never downgrade.
        methods = ['character', 'associated', 'player', 'locked_player']
        if previous and methods.index(method) <= methods.index(previous.get('method','character')):
            continue
        if factory and factory.lines:
            action=factory.make(item,stock[item]+1)
            if action and (action.get('step',{}).get('name')!='craft' or
                           action['step']['arguments']['recipe']!=item):
                return action
        step = material_step(c, recipes, stock, item, stock[item] + 1)
        if step and not failed(c, step):
            return {'technology': tech['name'], 'target': item, 'mode': 'craft-item',
                    'method': method, 'step': step, 'reserve_inputs':method=='locked_player'}

    # Supply a bounded first batch for a real science dependency, never queue a trigger.
    science = [r for r in ready if r.get('research_mode') == 'science' and r.get('ingredients')]
    handoff = science_handoff(c,science,stock,failed,material_step,recipes,factory)
    if handoff:
        return handoff
    for tech in sorted(science, key=lambda r: r.get('count') or 0):
        for pack in tech['ingredients']:
            item = pack['name']
            target = min(10, tech['count'] * pack['amount'])
            if stock[item] >= target:
                continue
            if factory and (factory.lines or factory.poles):
                action=factory.make(item,target)
                if action:return action
            step = material_step(c, recipes, stock, item, target)
            if step:
                return {'technology': tech['name'], 'target': item, 'mode': 'science', 'step': step}

    # An uncredited trigger must not produce an endless stream of labs. Prepare
    # missing steam components for the observed powerless lab while Qwen plans.
    if powerless and not c.state.get('steam_plant'):
        kit = {'offshore-pump': 1, 'boiler': 1, 'steam-engine': 1, 'small-electric-pole': 4, 'pipe': 6}
        for item, target in kit.items():
            if stock[item] >= target:
                continue
            if factory and factory.lines:
                action=factory.make(item,target)
                if action:return action
            step = material_step(c, recipes, stock, item, target)
            if step:
                return {'target': item, 'mode': 'power preparation', 'step': step}
        if c.observation.get('shore_survey') and all(stock[k] >= n for k, n in kit.items()):
            site = c.state.get('shore_survey')
            if not site:
                sites = c.client.request('build_sites', {'item':'offshore-pump', 'survey':True})['sites']
                for found in sorted(sites, key=lambda s: distance(char['position'], s)):
                    step = candidate('navigate', position=found['stand'])
                    if not failed(c, step):
                        return {'target':'offshore-pump', 'mode':'shore survey', 'site':found, 'step':step}
    attempts = c.state.get('trigger_attempts', {})
    missing_credit = [t['name'] for t in ready if attempts.get(t['name'], {}).get('credited') is False]
    # Prepare only the inputs for a small first batch while a verified
    # production trigger is still locked. Never queue its disabled recipe.
    awaiting = (c.state.get('steam_plant') or {}).get('status')=='awaiting_load'
    if missing_credit and awaiting:
        locked=c.craft_options['locked_by_trigger']
        for r in recipes:
            if r['name'] not in locked or locked[r['name']] not in missing_credit or not r['name'].endswith('-science-pack'):
                continue
            for ing in r.get('ingredients',[]):
                if ing.get('type','item')!='item':continue
                target=ing['amount']*10
                if stock[ing['name']]>=target:continue
                step=material_step(c,recipes,stock,ing['name'],target)
                if step and not failed(c,step):
                    return {'mode':'science preparation','target':ing['name'],'step':step,
                            'waiting_for':locked[r['name']], 'reserve_inputs':True}
    reasons = []
    if missing_credit:
        reasons.append('No live research credit for ' + ', '.join(missing_credit))
        if not c.observation.get('trigger_craft_available') and any(attempts[k].get('method') not in ('associated','player','locked_player') for k in missing_credit):
            reasons.append('One connected Steam follower is needed for an associated craft')
    if c.state.get('steam_plant'):
        plant=c.state['steam_plant']
        if plant['status']=='awaiting_load':
            reasons.append('Steam installation awaits science in lab '+str(plant.get('lab')))
        elif plant['status'] not in ('verified','completed'):
            reasons.append('Inspect the partial steam installation before expanding')
    elif powerless:
        if c.state.get('shore_survey'):
            reasons.append('Shore surveyed. Recheck pump placement, validate steam ports and route poles to a load before building')
        else:
            reasons.append('Unpowered lab. Survey charted water, validate steam ports and route poles to a load before building')
    # Preserve the prepared kit. Recheck the live frontier and viewer instead
    # of spending it on unrelated crafts while this is the only remaining gate.
    held = bool(missing_credit and awaiting and len(missing_credit)==len(ready))
    return {'waiting_for_credit':held,'reason': '. '.join(reasons) or 'No supported material step. Choose a verified layout or another prerequisite.',
            'ready': [t['name'] for t in ready], 'trigger_attempts': attempts,
            'surveyed_pump_site': c.state.get('shore_survey') if powerless else None}

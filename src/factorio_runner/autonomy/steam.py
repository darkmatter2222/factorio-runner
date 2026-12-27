"""Bounded starter steam search. The bridge decides placement and access."""
import math
from ..factory_plan import inventory_counts
from ..rcon import BridgeRejected
from .layout import validate_layout


def template(site, side, pipes):
    """Rotate a mirrored 3x2 boiler and 3x5 engine around the water intake.

    Local positive y points away from the water. The boiler's side inlet
    faces the pump, its central steam output faces the generator.
    """
    direction = site['direction']
    x, y = (site['position'][k] for k in ('x', 'y'))

    def part(item, dx, dy, rotation=0):
        for _ in range(direction // 4):
            dx, dy = -dy, dx
        return {'item':item, 'position':{'x':x+dx, 'y':y+dy},
                'direction':(direction+rotation) % 16}

    row = pipes + 2
    return [part('offshore-pump', 0, 0),
            *(part('pipe', 0, n+1) for n in range(pipes)),
            part('boiler', side * .5, row, side * 4),
            part('steam-engine', side * 4, row, 4),
            part('small-electric-pole', side * 4, row + 2),
            part('lab', side * 4, row + 4)]


def find_installation(c, stock, failed):
    """Search distinct shores in batches. Never issue a construction command."""
    sites = c.client.request('build_sites', {'item':'offshore-pump', 'survey':True, 'expanded':True})['sites']
    if not sites:
        return None
    here = c.observation['character']['position']
    sites = sorted(sites, key=lambda s: math.hypot(*(s['position'][k]-here[k] for k in ('x','y'))))
    # Sample the whole shoreline before trying small variations nearby.
    sites = [s for i in range(4) for s in sites[i::4]]
    checked = 0
    reason = 'No charted layout has both placement and a clear build position'
    for pipes in (0, 2, 4):
        if stock['pipe'] < pipes:
            continue
        options = [template(site, side, pipes) for site in sites[:48] for side in (-1,1)]
        # Leave room for JSON quoting, the RCON wrapper and world identity.
        batch_size = {0:5, 2:4, 4:3}[pipes]
        for start in range(0, len(options), batch_size):
            batch = options[start:start+batch_size]
            reply = c.client.request('layout', {'candidates':batch})
            checked += len(batch)
            reason = reply.get('last_error') or reason
            for match in reply['matches']:
                try:
                    validate_layout(match['nodes'], power=True)
                except ValueError as exc:
                    reason = str(exc)
                    continue
                entities = batch[match['index']-1]
                boiler = next(e for e in entities if e['item']=='boiler')
                boiler['inputs'] = [{'inventory':'fuel','item':'coal','count':min(5,stock['coal'])}]
                step = {'name':'power_cell','arguments':{'entities':entities,'checks':[]}}
                if not failed(c, step):
                    return {'target':'steam power','mode':'steam installation','step':step,
                            'stand':match['stand'],'candidates_submitted':checked}
    c.event('steam_search_blocked', candidates_submitted=checked, reason=reason[:240])
    return None


def live_part(c, key, name):
    """Resolve a recorded installation member by identity, never by proximity."""
    unit = (c.state.get('steam_plant') or {}).get(key)
    if not unit:
        return None
    try:
        part = c.client.request('entity', {'unit_number':unit})
    except BridgeRejected:
        return None
    if part.get('unit_number') == unit and part.get('name') == name and part.get('force') == 'player':
        return part
    return None


def contents(part, name):
    return next((inventory_counts(v['items']) for v in part.get('inventories', [])
                 if v['name'] == name), None)


def powered(lab):
    return bool(lab and lab.get('electric_network_id') is not None and lab.get('energy', 0) > 0
                and lab.get('status_name') not in ('no_power','not_connected_to_electric_network'))


def service_power(c, stock, failed, gather):
    """A verified plant can run dry. Check fuel even while steam is buffered."""
    plant = c.state.get('steam_plant') or {}
    if not all(plant.get(k) for k in ('lab','boiler','generator')):
        return None
    boiler = live_part(c, 'boiler', 'boiler')
    if not boiler:
        return None
    fuel = contents(boiler, 'fuel')
    if fuel is None or any(fuel.values()):
        return None
    if boiler.get('status_name') != 'no_fuel':
        lab = live_part(c, 'lab', 'lab')
        if not lab or powered(lab) or lab.get('electric_network_id') is None:
            return None
    if stock['coal']:
        step = {'name':'supply','arguments':{'unit_number':plant['boiler'],'inventory':'fuel',
                                             'item':'coal','count':min(12,stock['coal'])}}
    else:
        step = gather(c, 'coal', 12)
    if not step or failed(c, step):
        return {'target':'boiler fuel', 'mode':'power diagnosis',
                'reason':'No usable coal route for the recorded boiler. Inspect coal and access.'}
    return {'target':'boiler fuel','mode':'power recovery','automatic':True,
            'boiler':plant['boiler'],'lab':plant['lab'],'step':step}


def research_ready(c, tech):
    """Require a real powered lab with each required input before queuing."""
    if not (c.state.get('steam_plant') or {}).get('lab') or not tech.get('ingredients'):
        return
    lab = live_part(c, 'lab', 'lab')
    if not powered(lab):
        raise ValueError('Lab is unpowered or unavailable. Check the recorded boiler and network first.')
    boiler = live_part(c, 'boiler', 'boiler')
    if boiler and boiler.get('status_name')=='no_fuel' and not contents(boiler, 'fuel'):
        raise ValueError('Refuel the recorded boiler before starting research.')
    buffer = contents(lab, 'lab_input')
    if buffer is None or any(buffer[p['name']] < p['amount'] for p in tech['ingredients']):
        raise ValueError('Supply the required science packs to the powered lab first.')


def science_handoff(c, science, stock, failed, material_step, recipes, factory=None):
    """Service the active research first. Bound each delivery to one small batch."""
    if not science or not (c.state.get('steam_plant') or {}).get('lab'):
        return None
    lab = live_part(c, 'lab', 'lab')
    if not powered(lab):
        return {'mode':'power diagnosis','reason':'Check lab power, boiler water, steam, fuel and the pole connection before research.'}
    buffer = contents(lab, 'lab_input')
    if buffer is None:
        return {'mode':'lab diagnosis','reason':'Recorded lab has no readable science input.'}
    current = c.observation.get('research')
    for tech in sorted(science,key=lambda t:t.get('count') or 0):
        if current and current!=tech['name']:
            continue
        progress = c.observation.get('research_progress',0) if current else 0
        remaining = max(1, math.ceil(tech['count']*(1-progress)-1e-8))
        packs = tech['ingredients']
        needed = {p['name']:min(20,remaining*p['amount'])-buffer[p['name']] for p in packs}
        for name, deficit in needed.items():
            if deficit > 0 and stock[name]:
                step={'name':'supply','arguments':{'unit_number':lab['unit_number'],'inventory':'lab_input',
                                                   'item':name,'count':min(stock[name],deficit,10)}}
                if not failed(c,step):
                    return {'mode':'lab science','target':tech['name'],'step':step,'reserve_inputs':True}
        if current and factory and factory.machines and all(n<=0 for n in needed.values()):
            for p in packs:
                name=p['name']
                target=min(10,remaining*p['amount']-buffer[name])
                if target>stock[name] and name in factory.machines:
                    extra=factory.make(name,target)
                    if extra and extra.get('step'):return extra
        if all(n<=0 for n in needed.values()) or (factory and not current and
                all(buffer[p['name']]>=p['amount'] for p in packs)):
            step={'name':'research','arguments':{'technology':tech['name']}}
            if current or not failed(c,step):
                return {'mode':'lab science','target':tech['name'],'step':step,
                        'automatic':bool(current),'reserve_inputs':True}
        waiting=None
        for name, deficit in needed.items():
            if deficit <= 0:
                continue
            if factory and (factory.lines or factory.poles):
                proposal=factory.make(name,min(10,deficit))
                if proposal and proposal.get('machine_wait'):
                    waiting=proposal
                    continue
                if proposal:
                    return dict(proposal,technology=tech['name'])
            step = material_step(c, recipes, stock, name, min(10, deficit))
            if step and not failed(c,step):
                return {'mode':'science','target':name,'technology':tech['name'],'step':step}
        if waiting:
            return waiting
        if current:
            return {'mode':'lab diagnosis','reason':'Inspect missing inputs for active research '+current}
    return None

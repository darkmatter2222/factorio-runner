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


def science_handoff(c, science, stock, failed):
    """Use the live inventory of the newly installed lab for the first science."""
    plant = c.state.get('steam_plant')
    if not plant or not plant.get('lab') or not plant.get('generator') or not science:
        return None
    unit = plant['lab']
    try:
        lab = c.client.request('entity', {'unit_number':unit})
    except BridgeRejected:
        return None
    if (lab.get('unit_number') != unit or lab.get('name') != 'lab' or lab.get('force') != 'player'
            or lab.get('energy',0)<=0 or lab.get('electric_network_id') is None):
        return None
    buffer = next((inventory_counts(v['items']) for v in lab.get('inventories',[]) if v['name']=='lab_input'), None)
    if buffer is None:
        return None
    current = c.observation.get('research')
    for tech in sorted(science,key=lambda t:t.get('count') or 0):
        if current and current!=tech['name']:
            continue
        packs = tech['ingredients']
        if len(packs)!=1 or packs[0]['name']!='automation-science-pack':
            continue
        pack = packs[0]['name']
        required = tech['count'] * packs[0]['amount']
        if required > 100:
            continue
        needed = required-buffer[pack]
        if needed>0 and stock[pack]:
            step={'name':'supply','arguments':{'unit_number':unit,'inventory':'lab_input','item':pack,
                                               'count':min(stock[pack],needed,10)}}
        elif not current and needed<=0:
            step={'name':'research','arguments':{'technology':tech['name']}}
        else:
            continue
        if not failed(c,step):
            return {'mode':'lab science','target':tech['name'],'step':step}
    return None

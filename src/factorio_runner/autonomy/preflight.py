"""Read-only planner hints and target checks. No action receipts are issued here."""
from collections import Counter
import math

from ..factory_plan import inventory_counts
from ..rcon import BridgeRejected

ORES = {'iron-ore', 'copper-ore', 'coal', 'stone'}


def inspection_args(name, args):
    if name != 'resources':
        return args
    args = dict(args)
    if 'resource' in args:
        value = args.pop('resource')
        if 'name' in args and args['name'] != value:
            raise ValueError('Conflicting resource names')
        args['name'] = value
    if set(args) - {'name', 'center', 'radius'}:
        raise ValueError('resources accepts only name, center and radius')
    return args


def craft_cost(recipe):
    cost = Counter()
    for ing in recipe.get('ingredients', []):
        cost[ing['name']] += ing['amount']
    return cost


def craft_options(recipes, stock, attempts, tick):
    """Direct-input limits are a snapshot, never authorization to mutate."""
    reserved = {record['recipe'] for record in attempts.values()
                if record.get('recipe') and record.get('credited') is not True}
    ready, short = {}, {}
    for r in recipes:
        name = r['name']
        if (not r.get('enabled') or name in reserved or 'crafting' not in r.get('categories', [])
                or any(i.get('type','item') != 'item' for i in r.get('ingredients', []))):
            continue
        cost = craft_cost(r)
        if not cost or any(n <= 0 for n in cost.values()):
            continue
        count = min(int(stock[item] // n) for item,n in cost.items())
        if count:
            ready[name] = min(count, 1000)
        else:
            short[name] = {k:n-stock[k] for k,n in cost.items() if n>stock[k]}
    return {'tick':tick, 'direct_crafts':dict(list(ready.items())[:40]),
            'missing_for_one':dict(list(short.items())[:20]), 'trigger_only':sorted(reserved),
            'partial':len(ready)>40 or len(short)>20}


def check_transfer(controller, name, args):
    unit, item, count = args['unit_number'], args['item'], args['count']
    if name == 'supply':
        stock = inventory_counts(controller.observation['character']['inventory'])
        if stock[item] < count:
            raise ValueError(f"Need {count} {item} to supply unit {unit}, carrying {stock[item]}")
    target = controller.client.request('entity', {'unit_number':unit})
    if target.get('unit_number') != unit:
        raise ValueError('Transfer target changed. Inspect the live machine.')
    inv = next((i for i in target.get('inventories',[]) if i['name']==args['inventory']), None)
    if inv is None:
        raise ValueError(f"Unit {unit} has no {args['inventory']} inventory")
    if name == 'collect':
        available = inventory_counts(inv['items'])[item]
        if available < count:
            raise ValueError(f"Unit {unit} has {available} {item}, requested {count}")
    controller.record_entities(target)


def ore_target(client, resource, origin, count):
    """Stay on the requested patch. Prefer one tile with enough yield for this batch."""
    try:
        tile = client.request('entity', {'name':resource,'position':origin})
    except BridgeRejected as exc:
        if exc.code != 'precondition' or 'Entity missing or changed' not in str(exc):
            raise
        tile = None
    if tile and tile.get('name') != resource:
        raise ValueError('Resource identity changed')
    if tile and tile.get('amount',count) >= count:
        return origin
    groups = client.request('resources', {'name':resource, 'center':origin, 'radius':12})['resources']
    nearby = (groups or {}).get(resource,{}).get('nearest',[])
    valid = []
    for ref in nearby:
        if ref.get('name') != resource or ref.get('amount',0) <= 0:
            continue
        p = ref['position']
        distance = math.hypot(p['x']-origin['x'], p['y']-origin['y'])
        if distance <= 12:
            valid.append((min(ref['amount'],count), -distance, p))
    if valid:
        return max(valid, key=lambda entry:entry[:2])[2]
    if tile and tile.get('amount',0)>0:
        return origin
    raise ValueError(f'No live {resource} nearby. Inspect resources by name for a fresh patch.')

"""Deterministic material accounting. No assumed unlocks or invented recipes."""
import math
from collections import Counter, defaultdict


def inventory_counts(items):
    if isinstance(items,dict):return Counter(items)
    counts=Counter()
    for i in items:
        if i.get('quality','normal')=='normal':counts[i['name']]+=i['count']
    return counts


def material_plan(item, count, recipes, inventory, technologies=(), reservations=None):
    if isinstance(count,bool) or not isinstance(count,int) or not 1<=count<=10000:
        raise ValueError('count must be 1..10000')
    stock=inventory_counts(inventory)
    for name,n in (reservations or {}).items():
        if isinstance(n,bool) or not isinstance(n,int) or n<0:raise ValueError('Invalid reservation')
        stock[name]=max(0,stock[name]-n)
    by_product=defaultdict(list)
    for recipe in recipes:
        # 2.1 exposes reverse recycling recipes even with space-age disabled.
        # They are not forward supply routes. Counting them makes mineable ore
        # look tech-locked and can recurse from an item back to itself.
        if 'recycling' in recipe.get('categories',[]):continue
        for product in recipe['products']:
            if product.get('type','item')=='item':by_product[product['name']].append((recipe,product))
    steps=[];shortages=Counter();blocked=[]
    def require(name,n,trail):
        used=min(stock[name],n);stock[name]-=used;n-=used
        if n<=0:return
        if name in trail:raise ValueError('Cyclic recipe dependency: '+' -> '.join((*trail,name)))
        options=by_product[name]
        enabled=[pair for pair in options if pair[0]['enabled']]
        if not enabled:
            shortages[name]+=n
            if options:
                recipe_names={r['name'] for r,_ in options}
                unlocks=[t['name'] for t in technologies if any(e.get('type')=='unlock-recipe' and e.get('recipe') in recipe_names for e in t.get('effects',[]))]
                blocked.append({'item':name,'reason':'recipe_locked','unlock_technologies':unlocks})
            return
        if len(enabled)!=1:
            shortages[name]+=n;blocked.append({'item':name,'reason':'ambiguous_recipe','recipes':[r['name'] for r,_ in enabled]});return
        recipe,product=enabled[0]
        if product.get('probability',1)!=1 or 'amount' not in product or product['amount']<=0:
            shortages[name]+=n;blocked.append({'item':name,'reason':'non_deterministic_yield'});return
        crafts=math.ceil(n/product['amount'])
        for ingredient in recipe['ingredients']:
            required=ingredient['amount']*crafts
            if ingredient.get('type','item')=='fluid':
                shortages['fluid:'+ingredient['name']]+=required
            else:require(ingredient['name'],required,(*trail,name))
        for output in recipe['products']:
            if output.get('type','item')=='item' and output.get('probability',1)==1 and 'amount' in output:
                stock[output['name']]+=output['amount']*crafts
        stock[name]-=n
        steps.append({'recipe':recipe['name'],'crafts':crafts,'categories':recipe.get('categories',[]),
                      'requires_machine': 'crafting' not in recipe.get('categories',[])})
    require(item,count,())
    return {'target':{'item':item,'inventory_count':count},'steps':steps,'shortages':dict(shortages),
            'blocked':blocked,'remaining_stock':dict(stock),
            'note':'A dependency proposal, not execution authorization. Machine/fluid steps require production cells; live reach, power and output must be verified.'}

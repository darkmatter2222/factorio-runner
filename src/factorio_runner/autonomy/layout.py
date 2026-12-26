"""Conservative geometry preflight: no proximity-based guesses of fluid connections."""
import math

VECTORS={0:(0,-1),4:(1,0),8:(0,1),12:(-1,0)}


def _overlap(a,b):
    return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]


def validate_layout(nodes, power=False):
    errors=[]
    if not nodes:raise ValueError('Empty layout projection')
    for i,n in enumerate(nodes):
        if not n['can_place']:errors.append(n['ref']+': placement blocked')
        for other in nodes[:i]:
            if _overlap(n['bounds'],other['bounds']):errors.append(n['ref']+': collision with '+other['ref'])
    if power:
        pumps=[n for n in nodes if n['type']=='offshore-pump']
        boilers=[n for n in nodes if n['type']=='boiler']
        engines=[n for n in nodes if n['name']=='steam-engine']
        poles=[n for n in nodes if n['type']=='electric-pole']
        loads=[n for n in nodes if n.get('electric') and n['type'] in ('lab','assembling-machine','mining-drill')]
        if not all((pumps,boilers,engines,poles,loads)):
            errors.append('Steam cell needs an offshore pump, boiler, steam engine, poles and a real electrical load in the submitted layout')
        for engine in engines:
            fed=[b for b in boilers if fluid_route(nodes,b,engine,'steam')]
            if not fed:errors.append(engine['ref']+': no compatible boiler steam path')
            elif not any(fluid_route(nodes,p,b,'water') for p in pumps for b in fed):
                errors.append(engine['ref']+': boiler lacks a compatible water path')
            if not any(electric_route(poles,engine,load) for load in loads):
                errors.append(engine['ref']+': no predicted power pole network to an electrical load')
    if errors:raise ValueError('Layout rejected before construction: '+'; '.join(errors))
    return {'checked_entities':len(nodes),'predicted_only':True}


def fluid_route(nodes,source,target,fluid):
    ports=[];edges={}
    for n in nodes:
        for p in n.get('ports',[]):
            if p.get('filter') not in (None,fluid):continue
            # Unsupported underground/linked geometry is never treated as connected.
            if p.get('connection_type')!='normal':continue
            key=(n['ref'],p['box']);edges.setdefault(key,set());ports.append((key,p))
    for a,pa in ports:
        for b,pb in ports:
            if a==b or a[0]==b[0]:continue
            if pa['flow']=='input' or pb['flow']=='output':continue
            if pa['direction'] not in VECTORS or (pa['direction']+8)%16!=pb['direction']:continue
            dx,dy=VECTORS[pa['direction']]
            if not math.isclose(pa['position']['x']+dx,pb['position']['x'],abs_tol=1e-6):continue
            if not math.isclose(pa['position']['y']+dy,pb['position']['y'],abs_tol=1e-6):continue
            if not set(pa.get('categories',[])) & set(pb.get('categories',[])):continue
            edges[a].add(b)
    todo=[k for k in edges if k[0]==source['ref']];seen=set(todo)
    while todo:
        key=todo.pop()
        if key[0]==target['ref']:return True
        for other in edges[key]-seen:seen.add(other);todo.append(other)
    return False


def electric_route(poles,source,target):
    def covered(p,n):
        # Conservative: require the entity center inside supply, even though the
        # engine can cover parts of a larger entity. Never claim a false positive.
        return max(abs(p['position'][k]-n['position'][k]) for k in ('x','y'))<=p['supply']
    todo=[p for p in poles if covered(p,source)];seen={p['ref'] for p in todo}
    while todo:
        p=todo.pop()
        if covered(p,target):return True
        for q in poles:
            if q['ref'] not in seen and math.dist(tuple(p['position'][k] for k in ('x','y')),tuple(q['position'][k] for k in ('x','y')))<=min(p['wire'],q['wire']):
                seen.add(q['ref']);todo.append(q)
    return False

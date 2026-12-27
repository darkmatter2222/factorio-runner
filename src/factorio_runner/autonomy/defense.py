"""Short, independently journaled safety walks. Never ask the planner to flee."""
import math
import uuid

from ..rcon import BridgeRejected
from ..factory_plan import inventory_counts

AXES = ('x', 'y')
MOVING = ('walk', 'approach', 'mine')


def distance(a, b):
    return math.hypot(a['x'] - b['x'], a['y'] - b['y'])


def clearance(a, b, p):
    """Distance from a hazard to the finite segment, including its ends."""
    t = sum((p[k]-a[k])*(b[k]-a[k]) for k in AXES) / max(.001, distance(a,b)**2)
    return distance(p, {k:a[k]+max(0,min(1,t))*(b[k]-a[k]) for k in AXES})


def hazards(c, force=False):
    tick = c.observation['tick']
    here = c.observation['character']['position']
    if c.fire_scan and (force and tick != getattr(c,'last_scan',None) or tick >= getattr(c,'next_scan',0)):
        result = c.client.request('scan', {'type':'fire','radius':64,'limit':500})
        c.fires = [e['position'] for e in result.get('entities',[])]
        c.last_scan = tick
        c.next_scan = tick + 30
    scars = c.state.get('damage_sites',[])
    if scars:
        c.state['damage_sites'] = scars = [s for s in scars if s['until'] > tick]
    return sorted(getattr(c,'fires',[]) + [s['position'] for s in scars],
                  key=lambda p:distance(here,p))


def cancel(c, record, job):
    """Caller has matched the live ID to a journaled job."""
    if job.get('status') == 'running':
        identity = record.setdefault('cancel_id','cancel-'+uuid.uuid4().hex)
        c.save()
        c.client.request('cancel',{},identity)


def begin(c, point, reason, heading):
    c.state['defense'] = dict(point=point, reason=reason, heading=heading, attempt=0)
    c.event('danger',reason=reason,position=point,health=c.observation['character']['health'])
    c.save()


def divert(c, target):
    """Check both walk waypoints and final approaches, including unit references."""
    here = c.observation['character']['position']
    for point in hazards(c,True):
        if clearance(here,target,point) >= 4:
            continue
        if distance(target,point) < 4:
            # Temporarily inaccessible. Keep the original target and reassess.
            if not c.state.get('hot_target'):
                c.event('danger',reason='Waiting for fire at destination to clear',position=point,
                        health=c.observation['character']['health'])
            c.state['hot_target'] = True
            return True
        if distance(here,point) < 4 and distance(target,point) > distance(here,target):
            continue
        begin(c,point,'Detouring around fire',math.atan2(target['y']-here['y'],target['x']-here['x']))
        protect(c,c.observation)
        return True
    c.state.pop('hot_target',None)
    return False


def resume_mining(c, active, points):
    """A retreat changes reach. Prefer another verified tile on this patch."""
    node = active['nodes'][1]
    ns = active['node_state']
    held = inventory_counts(c.observation['character']['inventory'])[node['item']]
    remaining = ns.get('target_count',held+node['count'])-held
    if remaining<=0:return
    pos = node['position']
    here = c.observation['character']['position']
    if any(distance(pos,p)<5 for p in points):
        tiles = c.client.request('scan',dict(name=node['resource'],center=pos,radius=12,limit=500))
        choices = [e['position'] for e in tiles.get('entities',[])
                   if e.get('amount',0)>=remaining and distance(e['position'],pos)<=12
                   and all(distance(e['position'],p)>=7 and clearance(here,e['position'],p)>=4
                           for p in points)]
        if choices:
            pos = min(choices,key=lambda p:distance(here,p))
            c.event('resource_retargeted',resource=node['resource'],previous=node['position'],position=pos,remaining=remaining)
            node['position']=pos
            active['nodes'][0]['entity']['position']=pos
    ns.pop('batch_count',None)
    ns['reach_recovery']=dict(entity=dict(name=node['resource'],position=pos),state={})


def protect(c, old):
    state, obs = c.state, c.observation
    here, tick = obs['character']['position'], obs['tick']
    active = state.get('active') or {}
    pending = active.get('pending',{})
    d = state.get('defense')
    hit = obs['character'].get('health',250) < old['character'].get('health',250)
    if hit:
        sites = state.setdefault('damage_sites',[])
        if not sites or distance(here,sites[-1]['position']) > 3:
            sites.append(dict(position=here,until=tick+1800))
            del sites[:-12]
    points = hazards(c) if d or hit or pending or tick >= getattr(c,'idle_scan',0) else []
    if not pending and not d and tick >= getattr(c,'idle_scan',0):
        c.idle_scan = tick + 60
    if not d and (hit or points and distance(here,points[0]) < 3.5):
        prev = old['character']['position']
        source = min(getattr(c,'fires',[]),key=lambda p:distance(p,here),default=here)
        if distance(source,here) > 5 or distance(source,here) < .1:
            source = pending.get('arguments',{}).get('position') or {k:2*here[k]-prev[k] for k in AXES}
        begin(c,here,'Escaping damage' if hit else 'Fire nearby',
              math.atan2(here['y']-source['y'],here['x']-source['x']))
        d = state['defense']
    if not d:
        return False
    job = c.client.request('job')
    if hit:
        d['last_hit'] = tick
    if job.get('status') == 'running':
        if d.get('id') and job.get('action_id') == d['id']:
            # Do not cancel on every damage tick. Reroute if pinned or newly hurt on a detour.
            if distance(here,d.get('last_position',here)) >= 1:
                d.update(last_position=here,last_progress=tick)
            if tick-d['last_progress'] < 60 and not (hit and d.get('detouring')):
                return True
            cancel(c,d,job)
        elif pending and job.get('action_id') == pending['id']:
            cancel(c,pending,job)
        else:
            return True  # Never cancel an unrelated job.
    if pending.get('operation') in MOVING and job.get('action_id') == pending['id']:
        active.pop('pending')
        active['node_state'].pop('batch_count',None)
    if d.get('id'):
        if job.get('action_id') == d['id'] and job.get('status') == 'done' and distance(here,d['target']) <= 1.5:
            if not points or distance(here,points[0]) >= 4:
                if tick-d.get('last_hit',-100) < 30:
                    return True
                if active.get('name')=='gather' and active['index']==1 and not active.get('pending'):
                    resume_mining(c,active,points)
                state.pop('defense')
                if active:active['progress_tick']=tick
                c.event('safe_again',position=here,health=obs['character']['health'])
                c.public('Clear of danger',blocker='')
                return True
        elif job.get('action_id') != d['id']:
            # A disconnected request may still have committed. Reuse its exact ID.
            status = c.client.request('action_status',{'id':d['id']})
            if status.get('unknown'):
                c.client.request('walk',d['args'],d['id'])
                return True
        d['attempt'] += 1
        for key in ('id','cancel_id'):
            d.pop(key,None)
    detour = d['reason']=='Detouring around fire' and 'last_hit' not in d and d['attempt']<2
    origin = d['point'] if detour else here
    angles = (90,-90) if detour else (0,45,-45,90,-90,135,-135,180)
    candidates = []
    for offset in angles:
        angle = d['heading'] + math.radians(offset)
        target = {'x':origin['x']+10*math.cos(angle),'y':origin['y']+10*math.sin(angle)}
        score = min((min(6,clearance(here,target,p)) + min(8,distance(target,p)) for p in points),default=14)
        candidates.append((score,target))
    candidates.sort(key=lambda pair:-pair[0])
    target = candidates[d['attempt'] % len(candidates)][1]
    d.update(id='evade-'+uuid.uuid4().hex,detouring=detour,last_position=here,last_progress=tick,target=target,args={'position':target,'max_ticks':600})
    c.save()
    try:
        c.client.request('walk',d['args'],d['id'])
    except BridgeRejected:
        # Check the journal on the next cycle before choosing an alternate.
        return True
    c.event('evading',position=target,attempt=d['attempt']+1)
    c.public(d['reason'],blocker='')
    return True

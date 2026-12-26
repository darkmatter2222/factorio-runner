"""Bounded state-change waits: no autonomous mutation or second goal loop."""
import time
from .factory_plan import inventory_counts


def changes(before,after):
    a=before.get('character',{});b=after.get('character',{})
    old=inventory_counts(a.get('inventory',{}));new=inventory_counts(b.get('inventory',{}))
    delta={key:new[key]-old[key] for key in old.keys()|new.keys() if old[key]!=new[key]}
    result={}
    if delta:result['inventory_delta']=delta
    production={k:v-before.get('production',{}).get(k,0) for k,v in after.get('production',{}).items() if v!=before.get('production',{}).get(k,0)}
    if production:result['production_delta']=production
    for key in ('health','position'):
        if a.get(key)!=b.get(key):result[key]=b.get(key)
    for key in ('job','research','launch_count'):
        if before.get(key)!=after.get(key):result[key]=after.get(key)
    return result


def wait_for_change(client,max_seconds=10):
    if not 0<=max_seconds<=10:raise ValueError('max_seconds must be 0..10')
    before=client.request('observe');deadline=time.monotonic()+max_seconds;after=before;delta={}
    while time.monotonic()<deadline:
        time.sleep(min(.5,max(0,deadline-time.monotonic())))
        after=client.request('observe');delta=changes(before,after)
        if delta:break
    return {'changed':bool(delta),'from_tick':before['tick'],'tick':after['tick'],
            'changes':delta,'job':after.get('job'),
            'note':'Measured state changes, not proof that a milestone completed. No game mutation.'}

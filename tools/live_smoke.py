"""Explicit live canary. No mocks, no spawning, no research unlocks."""
import argparse
import json
from pathlib import Path
import sys
import time
import uuid
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from factorio_runner.client import Client


def main():
    p=argparse.ArgumentParser();p.add_argument('--exercise',action='store_true');p.add_argument('--require-viewer',action='store_true');args=p.parse_args()
    c=Client();checks={}
    checks['hello']=c.request('hello')
    start=c.request('observe');time.sleep(1);end=c.request('observe')
    assert end['tick']>start['tick'],'Simulation is paused or not advancing'
    checks['advancing_ticks']=[start['tick'],end['tick']]
    for op in ['scan','recipes','technology','modules','evidence','job','resources','viewers']:
        value=c.request(op);checks[op]={'returned':True,'size':len(value)}
    nearby=c.request('scan',{'radius':16,'limit':50})
    inspected=[]
    for entity in nearby.get('entities',[]):
        if entity['type'] in ('furnace','mining-drill','container','assembling-machine'):
            detail=c.request('inspect',{'name':entity['name'],'position':entity['position']})
            assert not detail.get('inspection_warnings'), detail
            inspected.append(entity['name'])
    checks['nearby_machine_inspection']=inspected
    if args.require_viewer:
        viewers=c.request('viewers')['viewers']
        assert viewers and all(v['following'] for v in viewers), 'No confirmed follower'
        checks['spectator_follow']=viewers
    if args.exercise:
        assert c.request('job')['status']!='running', 'Do not interrupt an active gameplay job'
        position=end['character']['position']
        uid='smoke-'+uuid.uuid4().hex
        result=c.request('walk',{'position':position,'max_ticks':120},uid)
        assert c.request('walk',{'position':position,'max_ticks':120},uid)==result,'Receipt replay differs'
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            job=c.request('job')
            if job['status']!='running':break
            time.sleep(.2)
        assert job['status']=='done',job
        checks['walk_receipt_and_job']=job
        # Further crafting/mining is deliberately not automated here: no assumptions about
        # current inventory, selected recipe, resources, or a running factory.
    checks['scope']='Live bridge/readiness and optional no-displacement walking; not a rocket run or full production test'
    (ROOT/'runtime/live-smoke.json').write_text(json.dumps(checks,indent=2))
    print(json.dumps(checks,indent=2))

if __name__=='__main__':main()

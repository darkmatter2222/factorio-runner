"""Explicit live controller checks; never reset saves or grant resources."""
import argparse
import json
from pathlib import Path
import sys
import time
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from factorio_runner.config import ROOT,write_json
from factorio_runner.client import Client
from factorio_runner.locking import file_lock
from factorio_runner.autonomy.controller import Controller


def main():
    p=argparse.ArgumentParser()
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--exercise',action='store_true',help='Run a no-displacement navigation skill')
    mode.add_argument('--gather',metavar='RESOURCE',help='Approach and actually mine a charted resource, e.g. iron-ore')
    p.add_argument('--count',type=int,default=2,help='Inventory increase for --gather (1..20)')
    args=p.parse_args()
    if not 1<=args.count<=20:p.error('count must be 1..20')
    with file_lock(ROOT/'runtime/controller.guard'):
        client=Client(controller=True);hello=client.request('hello');obs=client.request('observe')
        out={'world_id':hello['world_id'],'tick':obs['tick'],'bridge_revision':hello['bridge_revision'],'live_read':True}
        if args.exercise or args.gather:
            controller=Controller(client,ROOT,run_id='canary-'+uuid.uuid4().hex)
            if controller.state['active'] or client.request('job').get('status')=='running':raise RuntimeError('Active work exists; stop the player cleanly before testing')
            was_paused=controller.state['paused'];controller.resume()
            try:
                if args.gather:
                    groups=client.request('resources',{'name':args.gather,'radius':256})['resources']
                    candidates=groups.get(args.gather,{}).get('nearest',[])
                    if not candidates:raise RuntimeError('No charted resource in range; no target invented')
                    controller.submit('gather',{'resource':args.gather,'position':candidates[0]['position'],'count':args.count},'Live approach and mining canary')
                else:controller.submit('navigate',{'position':obs['character']['position']},'Live no-displacement canary')
                deadline=time.monotonic()+120
                while controller.state['active'] and time.monotonic()<deadline:
                    controller.tick();time.sleep(.2)
                if controller.state['active']:
                    controller.pause('Live canary deadline');raise RuntimeError('Canary timed out; preserved active intent for diagnosis')
                row=controller.state['history'][-1];out['exercise']=row
                if row['status']!='completed':raise RuntimeError('Live canary blocked: '+str(row.get('reason')))
            finally:
                if was_paused or controller.state['active']:controller.pause('Canary finished')
                out['checkpoint']=controller.checkpoint()
                write_json(ROOT/'runtime/live-controller-smoke.json',out)
        print(json.dumps(out,indent=2))


if __name__=='__main__':main()

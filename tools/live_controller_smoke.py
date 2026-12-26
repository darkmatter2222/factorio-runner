"""Explicit live controller canary. Never resets saves or grants resources."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from factorio_runner.config import ROOT
from factorio_runner.client import Client
from factorio_runner.locking import file_lock
from factorio_runner.autonomy.controller import Controller

p=argparse.ArgumentParser();p.add_argument('--exercise',action='store_true',help='Run a no-displacement navigation skill; requires idle standalone controller')
args=p.parse_args()
with file_lock(ROOT/'runtime/controller.guard'):
    client=Client(controller=True);hello=client.request('hello');obs=client.request('observe')
    out={'world_id':hello['world_id'],'tick':obs['tick'],'bridge_revision':hello['bridge_revision'],'live_read':True}
    if args.exercise:
        controller=Controller(client,ROOT)
        if controller.state['active'] or client.request('job').get('status')=='running':raise RuntimeError('Active work exists; do not replace it for a canary')
        was_paused=controller.state['paused'];controller.resume()
        try:
            controller.submit('navigate',{'position':obs['character']['position']},'Live no-displacement canary')
            for _ in range(3):
                controller.tick()
                if not controller.state['active']:break
            row=controller.state['history'][-1]
            if row['status']!='completed':raise RuntimeError('Live canary did not complete')
            out['exercise']=row;out['checkpoint']=controller.checkpoint()
        finally:
            if was_paused:controller.pause('Canary finished')
    print(json.dumps(out,indent=2))

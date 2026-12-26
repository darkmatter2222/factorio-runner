"""MasterGoal acceptance: query live game; never trust local completion claims."""
from pathlib import Path
import json
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from factorio_runner.rcon import Rcon


def verify(binding, evidence):
    for key in ('world_id','game_version','bridge_version','protocol'):
        if evidence.get(key)!=binding[key]:
            raise ValueError('Live binding mismatch: '+key)
    if evidence.get('tick',-1)<binding['baseline_tick']:
        raise ValueError('World was rolled back before the acceptance baseline')
    launches=evidence.get('launches',[])
    if len(launches)<=binding['baseline_launches']:
        raise ValueError('No new rocket launch observed')
    valid=[x for x in launches[binding['baseline_launches']:] if
           x.get('world_id')==binding['world_id'] and x.get('tick',-1)>binding['baseline_tick']
           and x.get('force')==binding['force'] and x.get('surface')==binding['surface']
           and isinstance(x.get('silo'),int) and x['silo']>0]
    if not valid:
        raise ValueError('No matching post-baseline runner-built silo launch')
    return valid[-1]


def main():
    cfg=json.loads((ROOT/'runner.local.json').read_text())
    binding=json.loads((ROOT/'goals/binding.json').read_text())
    password=(ROOT/'runtime/rcon-password.txt').read_text().strip()
    rcon=Rcon(cfg['host'],cfg['rcon_port'],password,timeout=5)
    evidence=rcon.call({'op':'evidence','world_id':binding['world_id'],'args':{}})
    print(json.dumps({'verified_launch':verify(binding,evidence)}))

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('NOT VERIFIED: '+str(exc),file=sys.stderr)
        sys.exit(1)

import json
import sys
from .config import ROOT, write_json
from .client import Client


def prepare_verified(root=ROOT):
    # Explicit one-shot goal preparation only. Forever mode does not invoke this.
    target=root/'goals/active.md'
    if target.exists() or (root/'goals/binding.json').exists():
        raise RuntimeError('A finite binding already exists. Stop its MasterGoal run and archive active.md/binding.json before preparing a new one.')
    c=Client(root);h=c.request('hello');e=c.request('evidence')
    binding={k:h[k] for k in ('world_id','game_version','bridge_version','protocol','force','surface')}
    binding.update(baseline_tick=e['tick'],baseline_launches=len(e['launches']))
    write_json(root/'goals/binding.json',binding)
    contract={'version':1,'title':'Launch a new rocket in the bound world','mode':'verified',
      'checks':[{'id':'live-rocket-launch','type':'script','runtime':sys.executable,
      'path':'tools/verify_rocket.py','timeoutMs':15000,
      'pin':['src/factorio_runner/rcon.py','src/factorio_runner/__init__.py','goals/binding.json',
             'runner.local.json','bridge/factorio-runner/control.lua','bridge/factorio-runner/data.lua','bridge/factorio-runner/info.json',
             'runtime/mods/factorio-runner_0.1.0/data.lua',
             'runtime/mods/factorio-runner_0.1.0/control.lua','runtime/mods/factorio-runner_0.1.0/info.json']}]}
    target.write_text('# Launch a rocket\n\nRead AGENTS.md and .opencode/skills/factorio/SKILL.md.\n'
        'Attach to the already running bound world; use ordinary resources and research.\n'
        'Complete only when the live verifier proves a new launch. Do not modify the verifier, binding, bridge or rules.\n\n'
        '```mastergoal\n'+json.dumps(contract,indent=2)+'\n```\n')
    return {'goal':'goals/active.md','command':'/goal start goals/active.md'}

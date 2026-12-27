import json
from pathlib import Path
import uuid
from .config import ROOT, load
from .rcon import Rcon, BridgeRejected
from .locking import file_lock

READS = {'hello', 'observe', 'scan', 'inspect', 'recipes', 'technology', 'job', 'modules', 'evidence', 'action_status', 'placement','resources','viewers','entity','build_sites','spatial','layout'}
ACTIONS = {'walk', 'mine', 'craft', 'build', 'transfer', 'set_recipe', 'research', 'rotate', 'launch', 'cancel', 'register_module', 'checkpoint','pickup','follow','unfollow','approach','announce'}

class Client:
    def __init__(self, root=ROOT, controller=False):
        self.controller = controller
        self.root = Path(root)
        self.cfg = load(self.root)
        password = (self.root / 'runtime/rcon-password.txt').read_text().strip()
        self.rcon = Rcon(self.cfg['host'], self.cfg['rcon_port'], password)

    def request(self, operation, args=None, action_id=None):
        if operation in ACTIONS-{'follow','unfollow','announce'} and not self.controller:
            with file_lock(self.root/'runtime/controller.guard'):
                return self._request(operation,args,action_id)
        return self._request(operation,args,action_id)

    def _request(self, operation, args=None, action_id=None):
        if operation not in READS | ACTIONS:
            raise ValueError('Unsupported operation')
        request = dict(op=operation, args=args or {}, world_id=self.cfg['world_id'])
        if operation in ACTIONS:
            if not action_id:
                raise ValueError('Mutations require a stable action_id; reuse it after a timeout')
            request['id'] = action_id
        try:
            result = self.rcon.call(request)
        except BridgeRejected as exc:
            if operation == 'observe' and str(exc).strip() == 'Not a player.':
                raise BridgeRejected('Follower observation failed (Not a player.). Close the Factorio viewer, run python runner.py restart to load bridge 16, then play.cmd. Keep the existing save.') from exc
            raise
        if operation == 'hello':
            if result['protocol'] != 1 or result['world_id'] != self.cfg['world_id']:
                raise RuntimeError('Wrong world or bridge protocol')
            if result.get('bridge_revision') not in (8, 9, 10, 11, 12, 13, 14, 15, 16):
                raise RuntimeError('Running bridge is outdated. Close the old Factorio viewer, run python runner.py restart, then play.cmd to load revision 16. Restart verifies ownership and checkpoints first; do not reset the world.')
            if result['game_version'] != self.cfg['game_version']:
                raise RuntimeError('Game version differs from pinned configuration')
        if operation == 'observe' and not self.controller:
            from .progress import track_progress
            # Advisory persistence must never turn a successful read into a failure.
            try:result['harness']=track_progress(self.root,result)
            except (OSError, ValueError, RuntimeError) as exc:
                result['harness']={'warning':'Progress monitor unavailable: '+str(exc)}
        if operation=='observe' and self.controller:return result
        # Safety polling runs even while idle. Log changes to nearby fire only.
        if self.controller and operation=='scan' and (args or {}).get('type')=='fire':
            if self.__dict__.get('_fire_entities')==result.get('entities'):return result
            self._fire_entities=result.get('entities')
        # Keep the first full catalog and changes. Every request still reaches
        # Factorio. Never deduplicate a mutation, receipt or targeted lookup.
        if self.controller and operation in ('technology','recipes') and not args:
            catalogs=self.__dict__.setdefault('_logged_catalogs',{})
            if catalogs.get(operation)==result:
                return result
            catalogs[operation]=result
        log = self.root / 'runtime/events.jsonl'
        log.parent.mkdir(parents=True, exist_ok=True)
        with file_lock(self.root/'runtime/events.guard',timeout=10):
            with log.open('a', encoding='utf-8') as f:
                f.write(json.dumps(dict(operation=operation, action_id=action_id, result=result)) + '\n')
        return result

    def bootstrap(self):
        return self.rcon.call(dict(op='bootstrap', args={}, world_id=self.cfg['world_id'], id='bootstrap'))

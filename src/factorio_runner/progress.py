"""Advisory stall detection from observations, never a second scheduler."""
import json
import time
from pathlib import Path
from .config import write_json
from .locking import file_lock


def track_progress(root, observation, now=None):
    now=time.time() if now is None else now
    character=observation.get('character',{})
    # Ticks and background factory production do not demonstrate agent progress.
    signature=json.dumps({k:observation.get(k) for k in (
        'world_id','character','research','research_progress','launch_count','modules','diagnostics')},sort_keys=True)
    path=Path(root)/'runtime/progress.json'
    with file_lock(path.with_suffix('.guard'),timeout=10):
        try:previous=json.loads(path.read_text())
        except (FileNotFoundError, ValueError):previous={}
        if not isinstance(previous,dict):previous={}
        same=previous.get('signature')==signature
        count=previous.get('unchanged_observations',0)+1 if same else 0
        since=previous.get('since',now) if same else now
        if since>now:since=now
        elapsed=max(0,now-since)
        active=(observation.get('job') or {}).get('status')=='running' or bool(character.get('crafting_queue'))
        stalled=bool(same and (count>=3 or elapsed>=120) and not active)
        write_json(path,{'signature':signature,'since':since,'unchanged_observations':count})
    return {'stalled':stalled,'unchanged_observations':count,'unchanged_seconds':round(elapsed,1),
        'active_job_or_craft':active,
        'next_step':('Stop repeating the investigation. Choose an actionable prerequisite from diagnostics for the current milestone; if none is known, record one hypothesis and run one discriminating check, or report blocked.'
                     if stalled else 'Use live blockers and the current milestone to choose the next bounded action.'),
        'scope':'Advisory observation check; cannot count OpenCode source/web reads or interrupt model reasoning. Changes indicate activity, not milestone completion.'}

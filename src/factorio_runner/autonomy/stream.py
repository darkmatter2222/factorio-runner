"""A narrow, spectator-facing view of the player event stream."""
import os
import re
import shutil
import sys
import unicodedata

GOOD, BUSY, BAD = 'green', 'amber', 'red'
PALETTE = {GOOD: '96;232;153', BUSY: '255;190;81', BAD: '255;105;105'}
PROBLEMS = {'failed', 'blocked', 'invalid', 'error', 'rejected', 'warning', 'unavailable',
            'timeout', 'uncredited', 'fatal', 'cancelled', 'aborted', 'discarded'}
VERBS = {'walk': 'Walking', 'approach': 'Approaching', 'mine': 'Mining', 'build': 'Placing',
         'craft': 'Crafting', 'research': 'Researching', 'set_recipe': 'Setting recipe',
         'launch': 'Launching rocket', 'pickup': 'Picking up', 'rotate': 'Rotating'}


def terminal_color(stream, disabled):
    """Return color support and an optional Windows console mode restore callback."""
    if disabled or 'NO_COLOR' in os.environ or os.getenv('TERM') == 'dumb' or not stream.isatty():
        return False, None
    if os.name != 'nt':
        return True, None
    try:
        import ctypes
        from ctypes import wintypes
        import msvcrt
        kernel = ctypes.WinDLL('kernel32')
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(stream.fileno()))
        mode = wintypes.DWORD()
        if kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            if mode.value & 4:
                return True, None
            if kernel.SetConsoleMode(handle, mode.value | 4):
                return True, lambda: kernel.SetConsoleMode(handle, mode.value)
    except (AttributeError, OSError, ValueError, ImportError):
        pass
    return False, None


def words(value):
    return str(value or '').replace('_', ' ').replace('-', ' ')


def problem(e):
    reason = e.get('error') or e.get('reason') or e.get('pause_reason') or e
    if isinstance(reason, dict):
        errors = reason.get('validation_errors') or []
        reason = reason.get('message') or (errors[0] if errors else '') or e.get('technology')
    text = str(reason or 'See runtime/player.log')
    if 'inspect action ' in text and 'before resuming' in text:
        return 'Action unconfirmed. Check the receipt in runtime/player.log'
    text = re.sub(r'(?:__factorio-runner__/control\.lua:\d+: )+', '', text)
    text = re.sub(r'https?://\S+|[A-Za-z]:\\[^\r\n]+|\b[\da-fA-F-]{32,}\b', '[details in log]', text)
    if e.get('retry_seconds'):
        text = f"Retry in {e['retry_seconds']}s  /  {text}"
    return text


def result(e):
    gains = [f'+{count} {words(item)}' for item, count in (e.get('inventory_delta') or {}).items() if count > 0]
    return ', '.join(gains) or words(e.get('name')).capitalize() + ' complete'


def describe(e):
    """Return tone, badge and public copy. Routine receipts stay in the files."""
    kind = e['event']
    if kind == 'startup':
        return BUSY, 'FACTORIO AI', f"{e['model']}  /  Connecting to planner"
    if kind == 'model_connected':
        return GOOD, 'ONLINE', 'Planner connected'
    if kind in ('game_starting', 'game_attaching'):
        return BUSY, 'CONNECTING', 'Opening the follower view' if e.get('watch') else 'Connecting to Factorio'
    if kind=='factory_rates':
        rates=e['per_minute']
        summary=' / '.join(f"{n:g} {words(k)}" for k,n in sorted(rates.items()))
        if summary:return GOOD,'PER MINUTE',summary
        return (BAD if e['quiet_seconds']>=180 else BUSY),'OUTPUT',f"No tracked production for {e['quiet_seconds']} game seconds"
    if kind == 'world_archived':
        return GOOD, 'ARCHIVED', 'Previous world saved in '+e['path']
    if kind == 'game_ready':
        rev = e.get('bridge_revision')
        return GOOD, 'GAME READY', 'Connected to Factorio' + (f'  /  Bridge {rev}' if rev else '')
    if kind == 'resumed':
        return GOOD, 'LIVE', 'Controller resumed'
    if kind == 'model_request':
        return BUSY, 'THINKING', 'Planning the next move'
    if kind == 'inspection_completed':
        return GOOD, 'CHECKED', words(e['name']).capitalize()
    if kind == 'trigger_probe_recovered':
        return GOOD, 'RECOVERED', 'Follower check working again'
    if kind == 'factory_installation' and e['status']=='completed':
        return GOOD, 'BUILT', words(e['product']).capitalize()+' production cell connected'
    if kind == 'factory_output':
        return GOOD, 'PRODUCED', f"{e['count']} x {words(e['item'])} collected from machine {e['unit']}"
    if kind == 'skill_started':
        return BUSY, words(e['name']).upper(), e.get('objective') or 'Starting work'
    if kind == 'model_error' and e.get('retry_seconds')==0:
        return BUSY, 'REPLANNING', 'Rechecking the live prerequisite'
    if kind == 'model_error' and isinstance(e.get('error'),dict) and e['error'].get('validation_errors') and e.get('retry_seconds'):
        return BUSY, 'REPLANNING', f"Retrying model in {e['retry_seconds']}s"
    if kind == 'resource_retargeted':
        return BUSY, 'RETARGET', f"Moving to fresh {words(e['resource'])} / {e['remaining']} needed"
    if kind == 'action_started':
        op = e['operation']
        verb = VERBS.get(op, words(op).capitalize())
        if op == 'transfer':
            verb = {'extract':'Collecting', 'insert':'Loading'}.get(e.get('direction'), 'Moving items')
        target = words(e.get('target'))
        if e.get('count') and target:
            target = f"{e['count']} x {target}"
        return BUSY, f"STEP {e['node']}", f'{verb} {target}'.strip()
    if kind == 'skill_completed':
        return GOOD, 'DONE', result(e)
    if kind == 'output_ready':
        return GOOD, 'READY', f"{e['count']} x {words(e['item'])} ready to collect"
    if kind == 'trigger_verified':
        return GOOD, 'UNLOCKED', words(e['technology'])
    if kind == 'skill_deferred':
        return BUSY, 'RECOVERY', problem(e)
    if kind == 'research_attached':
        return BUSY, 'MONITORING', words(e['technology'])
    if kind == 'research_held':
        return BAD, 'SCIENCE HELD', e['reason']+' / Rechecking every 15s'
    if kind == 'trigger_uncredited':
        return BAD, 'LOCKED', f"Craft finished but {words(e['technology'])} is still locked"
    if kind == 'steam_load_verified':
        return GOOD, 'POWER', 'Lab running on steam power'
    if kind == 'steam_preflight_passed':
        return GOOD, 'LAYOUT', 'Steam plant placement checks passed'
    if kind == 'danger':
        return BAD, 'DANGER', f"{e['reason']}  /  HP {e['health']:.1f}"
    if kind == 'evading':
        return BUSY, 'EVADING', f"Heading to X {e['position']['x']:.1f}  Y {e['position']['y']:.1f}"
    if kind == 'safe_again':
        return GOOD, 'CLEAR', f"Resuming work  /  HP {e['health']:.1f}"
    if kind == 'reconciling':
        return BUSY, 'RECONCILING', e['reason']
    if kind == 'receipt_recovered':
        return GOOD, 'VERIFIED', 'Recovered action receipt'
    if kind == 'paused' and e.get('reason') == 'Controller exiting':
        return BUSY, 'STOPPING', 'Controller exiting'
    if kind == 'paused' or kind == 'status' and e.get('mode') == 'paused':
        return BAD, 'PAUSED', problem(e)
    if kind == 'status':
        pos = e.get('position') or {}
        where = f"  /  X {pos['x']:.1f}  Y {pos['y']:.1f}" if 'x' in pos and 'y' in pos else ''
        if e.get('skill')=='research' and e.get('research') and e.get('research_progress') is not None:
            return BUSY, 'RESEARCH', f"{words(e['research']).capitalize()}  /  {e['research_progress']:.1%}{where}"
        if e.get('skill'):
            return BUSY, 'WORKING', f"{words(e['skill']).capitalize()}  /  {e['node']} of {e['total_nodes']} steps done{where}"
        wait = e.get('model_wait_seconds')
        if wait is not None:
            return (BUSY, 'THINKING', f'Planning for {wait:g}s{where}') if wait >= 1 else None
        return BUSY, 'STANDBY', ('Waiting to retry' if e['mode']=='retry_wait' else words(e['mode']).capitalize()) + where
    if kind == 'checkpoint_requested':
        return BUSY, 'SAVING', 'Checkpoint requested'
    if kind == 'planning_retry':
        return BUSY, 'REPLANNING', problem(e)
    if kind.endswith('_recovery'):
        return BUSY, 'RECOVERY', f"Retrying {words(kind[:-9])}  /  Attempt {e.get('attempt', 1)}"
    if kind == 'skill_awaiting_load':
        return BUSY, 'POWER', 'Waiting for a working electrical load'
    if PROBLEMS.intersection(kind.split('_')):
        labels = {'decision_rejected':'REJECTED', 'action_rejected_without_effect':'REJECTED',
                  'steam_search_blocked':'SITE BLOCKED', 'prerequisite_unavailable':'UNAVAILABLE',
                  'prerequisite_rejected':'REJECTED', 'skill_blocked':'BLOCKED',
                  'checkpoint_failed':'SAVE FAILED', 'trigger_craft_warning':'CRAFT WARNING'}
        return BAD, labels.get(kind, words(kind).upper()), problem(e)
    return None


def clip(text, limit):
    """Bound terminal cells, including double-width characters."""
    used = cutoff = 0
    for i, ch in enumerate(text):
        used += 0 if unicodedata.combining(ch) else 2 if unicodedata.east_asian_width(ch) in 'WF' else 1
        if used <= limit - 3:
            cutoff = i + 1
        if used > limit:
            return text[:cutoff].rstrip() + '...' if limit > 3 else text[:i]
    return text


def clean(value):
    return ' '.join(re.sub(r'[\x00-\x1f\x7f-\x9f]', ' ', str(value)).split())


class Console:
    def __init__(self, verbose=False, no_color=False):
        self.verbose = verbose
        self.color, self.restore = terminal_color(sys.stdout, no_color)
        self.active = False
        self.goal = ''
        self.last_entry = None
        self.last_time = 0

    def render(self, event, line):
        kind = event['event']
        if kind == 'skill_started' or kind == 'world_bound' and event.get('recovered_skill'):
            self.active = True
        elif kind.startswith('skill_') or kind == 'paused':
            self.active = False
        if kind == 'prerequisite_plan':
            self.goal = words(event.get('target'))
            if self.goal and event.get('technology'):
                self.goal += ' for ' + words(event['technology'])
        if self.active and kind == 'model_request' and not self.verbose:
            return None
        entry = describe(event)
        if kind == 'model_request' and self.goal:
            entry = BUSY, 'THINKING', 'Planning ' + self.goal
        if not entry and not self.verbose:
            return None
        if self.verbose:
            tone = entry[0] if entry else GOOD if kind.endswith(('_completed','_saved','_ready','_connected','_passed')) else BUSY
            text = line
        else:
            # Keep idle heartbeats legible without filling the view with copies.
            now = event.get('time', 0)
            if kind == 'status' and entry == self.last_entry and 0 <= now-self.last_time < 30:
                return None
            self.last_entry, self.last_time = entry, now
            tone, label, body = entry
            columns = max(1, shutil.get_terminal_size((100, 24)).columns - 1)
            badge = clip(clean(label), 13)
            prefix = f'{line[1:9]}  {badge:<13} | ' if columns >= 60 else f'{badge} | '
            text = prefix + clean(body)
            if len(text) > 500:
                text = clip(text, columns)
            if self.color and text.startswith(prefix):
                # Reverse video highlights the badge, keeping the message in its full tone.
                text = text.replace(badge, f'\033[7m{badge}\033[27m', 1)
        if self.color:
            return f'\033[1;38;2;{PALETTE[tone]}m{text}\033[0m'
        return text

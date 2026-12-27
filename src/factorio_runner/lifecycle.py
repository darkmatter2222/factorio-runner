"""Isolated server and Steam spectator lifecycle. Never edits personal saves."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
from .client import Client
from .locking import file_lock, process_exists
from .rcon import RconError
from .config import ROOT, load, initialize, binary_version, write_json

@contextmanager
def start_lock(root):
    runtime=Path(root)/'runtime'
    # Migration guard for the old PID-file lock: never take over an active legacy start.
    with file_lock(runtime/'startup.guard'):
        legacy=runtime/'start.lock'
        if legacy.exists():
            owner=legacy.read_text().strip()
            if not owner.isdecimal() or process_exists(int(owner)):
                raise RuntimeError('Legacy startup lock has a live or unknown owner; stop the old startup before retrying')
            legacy.unlink()
        yield

def reachable(cfg):
    try:
        with socket.create_connection((cfg['host'], cfg['rcon_port']), timeout=1):
            return True
    except OSError:
        return False

def prepare(root, cfg):
    root = Path(root)
    runtime = root / 'runtime'
    mods = runtime / 'mods'
    target = mods / 'factorio-runner_0.1.0'
    target.mkdir(parents=True, exist_ok=True)
    for p in (root / 'bridge/factorio-runner').iterdir():
        if p.is_file():
            shutil.copy2(p, target / p.name)
    info = json.loads((target / 'info.json').read_text())
    info['factorio_version'] = '.'.join(cfg['game_version'].split('.')[:2])
    write_json(target / 'info.json', info)
    write_json(mods / 'mod-list.json', {'mods': [
        {'name': 'base', 'enabled': True}, {'name': 'factorio-runner', 'enabled': True},
        {'name': 'space-age', 'enabled': False}, {'name': 'quality', 'enabled': False},
        {'name': 'elevated-rails', 'enabled': False}]})
    data = Path(cfg['binary']).parents[2] / 'data'
    if not (data / 'base').is_dir():
        raise RuntimeError('Factorio data directory missing beside bin/x64')
    for role in ['server', 'viewer']:
        write = runtime / role
        (write / 'saves').mkdir(parents=True, exist_ok=True)
        (runtime / f'{role}.ini').write_text(
            '[path]\nread-data=' + data.as_posix() + '\nwrite-data=' + write.as_posix() + '\n', encoding='utf-8')
    write_json(runtime / 'server-settings.json', {
        'name': 'Factorio Runner', 'description': 'Private local agent world',
        'visibility': {'public': False, 'lan': False}, 'require_user_verification': False,
        'max_players': 4, 'auto_pause': False, 'autosave_interval': 2,
        'autosave_slots': 5, 'allow_commands': 'admins-only'})
    write_json(runtime / 'map-gen.json', {'seed': cfg['seed'], 'peaceful_mode': True,
        'starting_area': 2, 'autoplace_controls': {'enemy-base': {'size': 0}}})

def base_command(root, cfg):
    r = Path(root) / 'runtime'
    return [cfg['binary'], '--config', str(r / 'server.ini'), '--mod-directory', str(r / 'mods')]

def readiness(client):
    hello = client.request('hello')
    # Exercise observation serializers before declaring the bridge ready for play.
    for operation, arguments in [('observe', {}), ('scan', {'radius': 2}),
                                 ('recipes', {'name': 'iron-gear-wheel'}),
                                 ('technology', {'name': 'automation'}), ('evidence', {})]:
        try:
            client.request(operation, arguments)
        except RconError as exc:
            raise RuntimeError(f'Bridge readiness failed at {operation}: {exc}. Server was left running; fix/reload the bridge, do not reset the world.') from exc
    return hello


def start(root=ROOT, watch=False, controller=False, save_path=None, new_world=False):
    root = Path(root).resolve()
    if new_world and not controller:
        with file_lock(root/'runtime/controller.guard'):
            return start(root,watch=watch,controller=True,save_path=save_path,new_world=True)
    with start_lock(root):
        if (root/'runtime/world-switch.json').exists():
            raise RuntimeError('Interrupted world switch. Inspect runtime/world-switch.json and the preserved archive before starting.')
        cfg = load(root) if (root / 'runner.local.json').exists() else initialize(root)
        archive=None
        if new_world:
            if save_path is not None:raise ValueError('Cannot combine a new world with an explicit save')
            from .sessions import switch_world
            cfg,archive=switch_world(root,cfg)
        client = Client(root, controller=True) if controller else Client(root)
        if reachable(cfg):
            # Occupied by wrong world/auth failure: fail; never replace or reset it.
            client.bootstrap()
            hello = readiness(client)
            if watch:
                watch_world(root, cfg)
            return dict(state='attached', hello=hello)
        if binary_version(cfg['binary']) != cfg['game_version']:
            raise RuntimeError('Steam updated Factorio. Select the pinned version in Steam Betas or deliberately migrate after backing up runtime. Refusing automatic migration.')
        prepare(root, cfg)
        saves = root / 'runtime/server/saves'
        existing = list(saves.glob('*.zip'))
        if not existing:
            with (root / 'runtime/create.log').open('w') as log:
                subprocess.run(base_command(root, cfg) + ['--create', str(saves / 'initial.zip'),
                    '--map-gen-settings', str(root / 'runtime/map-gen.json')], stdout=log,
                    stderr=subprocess.STDOUT, timeout=120, check=True)
        # Latest autosave resumes progress. Never silently falls back if latest is corrupt.
        if save_path is not None:
            selected=Path(save_path).resolve()
            if selected.parent!=saves.resolve() or selected.suffix!='.zip' or not selected.is_file():
                raise RuntimeError('Explicit restart save must exist in this repo server saves directory')
        else:selected = max(saves.glob('*.zip'), key=lambda p: p.stat().st_mtime_ns)
        password = (root / 'runtime/rcon-password.txt').read_text().strip()
        cmd = base_command(root, cfg) + ['--start-server', str(selected),
            '--bind', f"{cfg['host']}:{cfg['game_port']}", '--rcon-bind', f"{cfg['host']}:{cfg['rcon_port']}",
            '--rcon-password', password, '--server-settings', str(root / 'runtime/server-settings.json')]
        kwargs = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
        previous=root/'runtime/server.log'
        if previous.is_file():
            from .sessions import stamp
            archive_log=root/'runtime/runs'/stamp()
            archive_log.mkdir(parents=True)
            previous.rename(archive_log/'server.log')
        with previous.open('w') as log:
            process = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **kwargs)
        write_json(root / 'runtime/server-process.json', {'pid': process.pid, 'save': str(selected)})
        deadline = time.monotonic() + cfg['startup_timeout']
        last_error = ''
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError('Factorio exited during startup; read runtime/server.log')
            try:
                client.bootstrap()
                hello = readiness(client)
                # Save world identity immediately, before the agent starts.
                client.request('checkpoint', action_id='startup-' + str(time.time_ns()))
                if watch:
                    watch_world(root, cfg)
                return dict(state='started', hello=hello, **({'archive':str(archive)} if archive else {}))
            except OSError as exc:
                last_error = str(exc)
                time.sleep(0.5)
        raise RuntimeError('Startup timed out; server may still be loading. Inspect runtime/server.log before retrying. ' + last_error)

def viewer_arguments(root, cfg):
    r = Path(root) / 'runtime'
    return ['--config', str(r / 'viewer.ini'), '--mod-directory', str(r / 'mods'),
            '--disable-audio', '--fullscreen=false', '--mp-connect', f"{cfg['host']}:{cfg['game_port']}"]

def launch_viewer(root, cfg):
    # Steam receives argument vector, not a shell string. User must close an already-open
    # ordinary client once: Steam cannot inject new startup args into a running process.
    steam = shutil.which('steam')
    if os.name == 'nt':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
                steam = winreg.QueryValueEx(key, 'SteamExe')[0]
        except OSError:
            pass
    if not steam:
        raise RuntimeError('World is ready but Steam executable was not found. Start the Steam-installed Factorio binary with arguments from python runner.py viewer-command.')
    subprocess.Popen([steam, '-applaunch', '427520', *viewer_arguments(root, cfg)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def watch_world(root=ROOT, cfg=None, timeout=60):
    cfg=cfg or load(root);client=Client(root)
    client.request('hello')
    status=client.request('viewers')
    if not status['viewers']:
        launch_viewer(root,cfg)
    deadline=time.monotonic()+timeout
    while True:
        status=client.request('viewers')
        viewers=status['viewers']
        if viewers and all(v['following'] for v in viewers):
            # Initial readiness may have run with no viewer. Joining changes
            # which Lua properties the observation serializer can access.
            try:
                client.request('observe')
            except RconError as exc:
                raise RuntimeError(f'Bridge observation failed after spectator join. {exc}') from exc
            return {'viewer_connected':True,'mode':'spectator-follow','viewers':viewers}
        if viewers:
            for v in viewers:
                if not v['following']:
                    client.request('follow',{'player':v['name']},'viewer-follow-'+str(time.time_ns()))
        if time.monotonic()>=deadline:
            raise RuntimeError('Steam launch requested but follower join was not confirmed. World remains running. Check the viewer connection, then run python runner.py watch again.')
        time.sleep(.5)

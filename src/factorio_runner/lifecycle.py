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
from .config import ROOT, load, initialize, binary_version, write_json

@contextmanager
def start_lock(root):
    lock = Path(root) / 'runtime/start.lock'
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise RuntimeError('Another startup owns runtime/start.lock. If startup crashed, confirm it stopped before removing the lock.')
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)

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
        client.request(operation, arguments)
    return hello


def start(root=ROOT, watch=False):
    root = Path(root).resolve()
    cfg = load(root) if (root / 'runner.local.json').exists() else initialize(root)
    with start_lock(root):
        client = Client(root)
        if reachable(cfg):
            # Occupied by wrong world/auth failure: fail; never replace or reset it.
            client.bootstrap()
            hello = readiness(client)
            if watch:
                launch_viewer(root, cfg)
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
        selected = max(saves.glob('*.zip'), key=lambda p: p.stat().st_mtime_ns)
        password = (root / 'runtime/rcon-password.txt').read_text().strip()
        cmd = base_command(root, cfg) + ['--start-server', str(selected),
            '--bind', f"{cfg['host']}:{cfg['game_port']}", '--rcon-bind', f"{cfg['host']}:{cfg['rcon_port']}",
            '--rcon-password', password, '--server-settings', str(root / 'runtime/server-settings.json')]
        kwargs = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
        with (root / 'runtime/server.log').open('a') as log:
            process = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, **kwargs)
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
                    launch_viewer(root, cfg)
                return dict(state='started', hello=hello)
            except (OSError, RuntimeError) as exc:
                last_error = str(exc)
                time.sleep(0.5)
        raise RuntimeError('Startup timed out; server may still be loading. Inspect runtime/server.log before retrying. ' + last_error)

def viewer_arguments(root, cfg):
    r = Path(root) / 'runtime'
    return ['--config', str(r / 'viewer.ini'), '--mod-directory', str(r / 'mods'),
            '--mp-connect', f"{cfg['host']}:{cfg['game_port']}"]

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

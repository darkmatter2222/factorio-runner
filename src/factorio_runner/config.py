import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[2]

def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    os.replace(temp, path)

def load(root=ROOT):
    path = Path(root) / 'runner.local.json'
    if not path.exists():
        raise RuntimeError('Run python runner.py init [--binary PATH] first')
    return json.loads(path.read_text(encoding='utf-8'))

def find_binary():
    if os.environ.get('FACTORIO_BINARY'):
        return Path(os.environ['FACTORIO_BINARY']).expanduser().resolve()
    bases = [Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)')) / 'Steam',
             Path.home() / '.steam/steam', Path.home() / '.local/share/Steam']
    if os.name == 'nt':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
                bases.insert(0, Path(winreg.QueryValueEx(key, 'SteamPath')[0]))
        except OSError:
            pass
    for base in list(bases):
        vdf = base / 'steamapps/libraryfolders.vdf'
        if vdf.exists():
            bases.extend(Path(p.replace('\\\\', '\\')) for p in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text()))
    for base in bases:
        for name in ['factorio.exe', 'factorio']:
            p = base / 'steamapps/common/Factorio/bin/x64' / name
            if p.is_file():
                return p.resolve()
    found = shutil.which('factorio')
    if found:
        return Path(found).resolve()
    raise RuntimeError('Factorio not found. In Steam: Manage > Browse local files; pass --binary path/to/bin/x64/factorio.exe')

def binary_version(binary):
    result = subprocess.run([str(binary), '--version'], capture_output=True, text=True, timeout=30, check=True)
    m = re.search(r'Version:\s*(\d+\.\d+\.\d+)', result.stdout)
    if not m:
        raise RuntimeError('Could not identify Factorio version')
    if not m[1].startswith(('2.0.', '2.1.')):
        raise RuntimeError('This bridge targets Factorio 2.0/2.1 base game only')
    return m[1]

def initialize(root=ROOT, binary=None):
    root = Path(root)
    if (root / 'runner.local.json').exists():
        return load(root)
    binary = Path(binary).expanduser().resolve() if binary else find_binary()
    version = binary_version(binary)
    runtime = root / 'runtime'
    runtime.mkdir(parents=True, exist_ok=True)
    secret = runtime / 'rcon-password.txt'
    secret.write_text(uuid.uuid4().hex + uuid.uuid4().hex, encoding='utf-8')
    secret.chmod(0o600)
    cfg = dict(binary=str(binary), game_version=version, host='127.0.0.1',
               game_port=34197, rcon_port=27015, seed=222222,
               world_id=str(uuid.uuid4()), startup_timeout=120)
    write_json(root / 'runner.local.json', cfg)
    return cfg

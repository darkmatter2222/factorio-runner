import argparse
import json
import subprocess
import sys
from pathlib import Path
from .config import ROOT, initialize, load, write_json
from .client import Client
from .lifecycle import start, watch_world, viewer_arguments


def setup():
    config=ROOT/'opencode.json'
    if (ROOT/'opencode.jsonc').exists():
        raise RuntimeError('Existing opencode.jsonc: merge the mcp entry from opencode.example.json manually to preserve comments/settings.')
    data=json.loads(config.read_text()) if config.exists() else {}
    data.setdefault('mcp',{})['factorio']={'type':'local','command':[sys.executable,str(ROOT/'runner.py'),'mcp'],
                                          'enabled':True,'timeout':180000}
    write_json(config,data)
    return {'configured':str(config),'next':'If MasterGoal is already global, open OpenCode here and run /goal forever goal.md. Otherwise install MasterGoal once (README).'}


def main():
    p=argparse.ArgumentParser(description='Factorio Runner for Steam and MasterGoal')
    sub=p.add_subparsers(dest='command',required=True)
    init=sub.add_parser('init');init.add_argument('--binary')
    sub.add_parser('setup')
    s=sub.add_parser('start');s.add_argument('--watch',action='store_true')
    for name in ['attach','observe','watch','viewer-command','mcp','prepare-goal','doctor','brief']:
        sub.add_parser(name)
    for name in ['follow','unfollow']:
        camera=sub.add_parser(name);camera.add_argument('--player')
        if name=='follow':camera.add_argument('--zoom',type=float,help='Camera zoom 0.25..4; higher is closer; omitted preserves saved zoom')
    sub.add_parser('recall')
    m=sub.add_parser('remember');m.add_argument('key')
    values=m.add_mutually_exclusive_group(required=True);values.add_argument('--value');values.add_argument('--value-file')
    for command in ['call','step']:
        c=sub.add_parser(command);c.add_argument('operation');c.add_argument('--args',default='{}');c.add_argument('--args-file');c.add_argument('--id')
    args=p.parse_args()
    try:
        if args.command=='mcp':
            from .server import serve
            serve();return
        if args.command=='init':out=initialize(binary=args.binary)
        elif args.command=='setup':out=setup()
        elif args.command=='start':out=start(watch=args.watch)
        elif args.command=='watch':out=watch_world()
        elif args.command=='viewer-command':
            cfg=load();out={'binary':cfg['binary'],'arguments':viewer_arguments(ROOT,cfg)}
        elif args.command in ('follow','unfollow'):
            from .viewer import set_follow
            out=set_follow(player=args.player,follow=args.command=='follow',zoom=getattr(args,'zoom',None))
        elif args.command=='attach':out=Client().request('hello')
        elif args.command=='observe':out=Client().request('observe')
        elif args.command=='brief':
            from .briefing import briefing
            out=briefing()
        elif args.command in ('recall','remember'):
            from .memory import Memory
            h=Client().request('hello');memory=Memory(ROOT)
            out=memory.get(h['world_id']) if args.command=='recall' else memory.put(h['world_id'],args.key,json.loads(Path(args.value_file).read_text(encoding='utf-8') if args.value_file else args.value))
        elif args.command in ('call','step'):
            values=json.loads(Path(args.args_file).read_text(encoding='utf-8') if args.args_file else args.args)
            if args.command=='step':
                from .steps import step
                out=step(args.operation,values,args.id)
            else:out=Client().request(args.operation,values,args.id)
        elif args.command=='prepare-goal':
            from .goals import prepare_verified
            out=prepare_verified()
        elif args.command=='doctor':
            from .config import find_binary,binary_version
            binary=find_binary();out={'binary':str(binary),'version':binary_version(binary),
                'python':sys.version,'next':'start --watch performs live bridge readiness checks'}
        print(json.dumps(out,indent=2))
    except Exception as exc:
        print(json.dumps({'ok':False,'error':str(exc)}),file=sys.stderr)
        sys.exit(1)

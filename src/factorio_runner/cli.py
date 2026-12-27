import argparse
import json
import subprocess
import sys
from pathlib import Path
from .config import ROOT, initialize, load, write_json
from .client import Client
from .lifecycle import start, watch_world, viewer_arguments


def setup():
    from .opencode_setup import setup as configure_player
    return configure_player(ROOT)


def main():
    p=argparse.ArgumentParser(description='Factorio Runner for Steam and MasterGoal')
    sub=p.add_subparsers(dest='command',required=True)
    init=sub.add_parser('init');init.add_argument('--binary')
    sub.add_parser('setup')
    play=sub.add_parser('play',help='Standalone Qwen player; no OpenCode required')
    play.add_argument('--new-world',action='store_true',help='Archive the current runner world and start a new seed')
    play.add_argument('--goal',default='goal.md');play.add_argument('--base-url');play.add_argument('--model')
    play.add_argument('--no-watch',action='store_true');play.add_argument('--attach',action='store_true')
    play.add_argument('--no-color',action='store_true',help='Use plain console text')
    output=play.add_mutually_exclusive_group()
    output.add_argument('--verbose',action='store_true',help='Show every diagnostic event in the console')
    output.add_argument('--json-logs',action='store_true',help='Emit JSON console events instead of readable logs')
    play.add_argument('--check',action='store_true',help='Probe model and structured decisions without starting Factorio')
    control=sub.add_parser('control');control.add_argument('action',choices=['status','pause','resume','stop','cancel'])
    sub.add_parser('restart',help='Checkpoint and restart only this repo owned headless server')
    s=sub.add_parser('start');s.add_argument('--new-world',action='store_true');s.add_argument('--watch',action='store_true')
    for name in ['audit','attach','observe','watch','viewer-command','mcp','prepare-goal','doctor','brief']:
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
        if args.command=='play':
            from .autonomy.runtime import run
            out=run(args,exit_on_error=not (args.json_logs or args.verbose or args.check))
            if args.json_logs:
                print(json.dumps(out))
                return
            if not args.check and not args.verbose:return
        elif args.command=='control':
            from .autonomy.runtime import send_control
            out=send_control(args.action)
        elif args.command=='init':out=initialize(binary=args.binary)
        elif args.command=='setup':out=setup()
        elif args.command=='restart':
            from .restart import restart
            from .autonomy.diagnostics import RunLog
            log=RunLog(ROOT,verbose=True)
            try:out=restart(emit=log.emit)
            finally:log.close()
        elif args.command=='start':
            from .sessions import fresh_logs
            from .locking import file_lock
            with file_lock(ROOT/'runtime/controller.guard'):
                fresh_logs(ROOT)
                out=start(watch=args.watch,controller=True,new_world=args.new_world)
        elif args.command=='watch':out=watch_world()
        elif args.command=='viewer-command':
            cfg=load();out={'binary':cfg['binary'],'arguments':viewer_arguments(ROOT,cfg)}
        elif args.command in ('follow','unfollow'):
            from .viewer import set_follow
            out=set_follow(player=args.player,follow=args.command=='follow',zoom=getattr(args,'zoom',None))
        elif args.command=='attach':out=Client().request('hello')
        elif args.command=='audit':
            from .autonomy.campaign import audit
            client=Client()
            out=audit(client.request('technology'),client.request('recipes'),client.request('observe'))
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

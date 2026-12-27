"""Checkpoint and restart only the verified server owned by this repository."""
import ctypes
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time
import uuid
import zipfile
from .client import Client
from .config import ROOT,load
from .lifecycle import start,start_lock,reachable
from .locking import file_lock,process_exists


def verify_identity(info,pid,binary,config_path):
    """Never print command lines: Factorio's RCON password is an argument."""
    def normalized(value):return str(value).replace('/','\\').casefold()
    if int(info.get('pid',0))!=pid or normalized(info.get('executable',''))!=normalized(binary):
        raise RuntimeError('Recorded PID does not match the configured Factorio executable; server left untouched')
    args=info.get('arguments')
    if args is not None:
        good='--start-server' in args and '--config' in args and args.index('--config')+1<len(args)
        good=good and normalized(args[args.index('--config')+1])==normalized(config_path)
    else:
        command=normalized(info.get('command_line',''))
        good=bool(re.search(r'(?:^|\s)--start-server(?:\s|$)',command) and
                  re.search(r'(?:^|\s)--config\s+"?'+re.escape(normalized(config_path))+r'"?(?:\s|$)',command))
    if not good or not info.get('started'):
        raise RuntimeError('Recorded PID is not this repo headless server; server left untouched')
    return {'pid':pid,'started':str(info['started'])}


def owned_process(root,cfg,pid):
    if not isinstance(pid,int) or isinstance(pid,bool) or pid<=0:raise RuntimeError('Invalid recorded server PID')
    if os.name=='nt':
        # Only an integer PID is interpolated; output is captured and never logged.
        script=f'Get-CimInstance Win32_Process -Filter "ProcessId = {pid}" | Select-Object ProcessId,ExecutablePath,CommandLine,CreationDate | ConvertTo-Json -Compress'
        result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],capture_output=True,text=True,timeout=15)
        if result.returncode:raise RuntimeError('Cannot inspect recorded server process; nothing stopped')
        try:
            raw=json.loads(result.stdout)
            info={'pid':raw['ProcessId'],'executable':raw['ExecutablePath'],'command_line':raw['CommandLine'],'started':raw['CreationDate']}
        except (ValueError,TypeError,KeyError):raise RuntimeError('Cannot identify recorded server process; nothing stopped') from None
    else:
        base=Path('/proc')/str(pid)
        try:
            info={'pid':pid,'executable':str((base/'exe').resolve(strict=True)),
                  'arguments':(base/'cmdline').read_bytes().decode().split('\0'),
                  'started':(base/'stat').read_text().rsplit(') ',1)[1].split()[19]}
        except (OSError,ValueError,IndexError):raise RuntimeError('Cannot identify recorded server process; nothing stopped') from None
    return verify_identity(info,pid,cfg['binary'],Path(root)/'runtime/server.ini')


def terminate_owned(root,cfg,identity):
    pid=identity['pid']
    if os.name=='nt':
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.TerminateProcess.argtypes=[wintypes.HANDLE,wintypes.UINT];kernel.TerminateProcess.restype=wintypes.BOOL
        kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];kernel.WaitForSingleObject.restype=wintypes.DWORD
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=kernel.OpenProcess(0x100000|0x1000|0x0001,False,pid)
        if not handle:raise RuntimeError('Cannot open verified server process for shutdown; checkpoint preserved')
        try:
            # Recheck while holding the process handle, before touching the process.
            if owned_process(root,cfg,pid)!=identity:raise RuntimeError('Server process identity changed; nothing stopped')
            if not kernel.TerminateProcess(handle,0):raise RuntimeError('Server shutdown failed; checkpoint preserved')
            if kernel.WaitForSingleObject(handle,15000)!=0:raise RuntimeError('Server exit not confirmed; no replacement launched')
        finally:kernel.CloseHandle(handle)
    else:
        if owned_process(root,cfg,pid)!=identity:raise RuntimeError('Server process identity changed; nothing stopped')
        os.kill(pid,signal.SIGTERM)
        deadline=time.monotonic()+15
        while process_exists(pid) and time.monotonic()<deadline:time.sleep(.2)
        if process_exists(pid):raise RuntimeError('Server exit not confirmed; no replacement launched')


def checkpoint(client,root,timeout=45):
    root=Path(root);name='runner-upgrade-'+uuid.uuid4().hex
    log=root/'runtime/server.log';offset=log.stat().st_size
    target=root/'runtime/server/saves'/(name+'.zip')
    # A fixed, generated filename makes save completion attributable to this request.
    # World identity was verified by the caller before this trusted maintenance command.
    reply=client.rcon.command('/silent-command game.server_save("'+name+'"); rcon.print("checkpoint-requested")')
    if reply.strip()!='checkpoint-requested':raise RuntimeError('Checkpoint request failed; server left running')
    deadline=time.monotonic()+timeout;saw_name=False;finished=False;buffer=b''
    while time.monotonic()<deadline:
        with log.open('rb') as stream:
            stream.seek(offset);chunk=stream.read();offset=stream.tell()
        buffer+=chunk
        complete=buffer.split(b'\n');buffer=complete.pop()
        for raw_line in complete:
            line=raw_line.decode(errors='replace')
            if name in line and 'Saving game as' in line:saw_name=True
            if saw_name and 'Saving finished' in line:finished=True
        if finished and target.exists() and zipfile.is_zipfile(target):return target
        time.sleep(.2)
    raise RuntimeError('Named checkpoint completion was not confirmed; server left running, nothing deleted')


def stop_for_checkpoint(root,cfg,emit):
    """Caller holds the controller and startup locks."""
    saved=None
    if reachable(cfg):
        metadata=root/'runtime/server-process.json'
        if not metadata.exists():raise RuntimeError('No recorded server PID; refusing to stop an unowned process')
        pid=json.loads(metadata.read_text())['pid'];identity=owned_process(root,cfg,pid)
        client=Client(root,controller=True)
        # Bypass only the new-code revision gate, not world or version identity.
        hello=client.rcon.call({'op':'hello','args':{},'world_id':cfg['world_id']})
        if hello.get('world_id')!=cfg['world_id'] or hello.get('protocol')!=1 or hello.get('game_version')!=cfg['game_version']:
            raise RuntimeError('Live server identity/version mismatch; nothing stopped')
        emit({'event':'restart_checkpoint','pid':pid,'old_bridge_revision':hello.get('bridge_revision')})
        saved=checkpoint(client,root)
        emit({'event':'restart_checkpoint_saved','save':str(saved)})
        terminate_owned(root,cfg,identity)
        if reachable(cfg):raise RuntimeError('Server endpoint remains occupied; refusing replacement')
        emit({'event':'restart_server_stopped','pid':pid})
    return saved


def restart(root=ROOT,emit=None):
    root=Path(root).resolve();emit=emit or (lambda event:None);cfg=load(root)
    with file_lock(root/'runtime/controller.guard'):
        saved=None
        with start_lock(root):
            saved=stop_for_checkpoint(root,cfg,emit)
        result=start(root,watch=False,controller=True,save_path=saved)
        emit({'event':'restart_ready','state':result['state'],'bridge_revision':result['hello']['bridge_revision']})
        return {**result,'checkpoint':str(saved) if saved else None,'next':'Close the old Factorio viewer, then run play.cmd to reopen it and resume'}

"""OS-owned file locks: automatically released on crash; never unlink live locks."""
from contextlib import contextmanager
import os
from pathlib import Path
import time

@contextmanager
def file_lock(path, timeout=0):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    f=path.open('a+b')
    try:
        if f.seek(0,2)==0:
            f.write(b'\0');f.flush()
        deadline=time.monotonic()+timeout
        while True:
            f.seek(0)
            try:
                if os.name=='nt':
                    import msvcrt
                    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic()>=deadline:
                    raise RuntimeError(f'Another process currently owns {path.name}; wait for it to finish')
                time.sleep(.05)
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_UN)
    finally:f.close()


def process_exists(pid):
    if pid<=0:return False
    if os.name=='nt':
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
        kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
        handle=kernel.OpenProcess(0x1000,False,pid)
        if not handle:return ctypes.get_last_error()!=87
        try:
            code=wintypes.DWORD()
            return not kernel.GetExitCodeProcess(handle,ctypes.byref(code)) or code.value==259
        finally:kernel.CloseHandle(handle)
    # A terminated Linux child awaiting reaping still answers kill(pid, 0).
    # It has released its ports and cannot process any more requests.
    try:
        stat=(Path('/proc')/str(pid)/'stat').read_bytes()
        if stat.rsplit(b') ',1)[-1].startswith(b'Z '):return False
    except OSError:
        pass
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False
    except PermissionError:return True

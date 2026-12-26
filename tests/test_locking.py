import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from factorio_runner.locking import file_lock
from factorio_runner.lifecycle import start_lock
from unittest.mock import patch

class LockTests(unittest.TestCase):
    def test_process_exit_releases_lock_without_file_deletion(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'guard'
            code="from factorio_runner.locking import file_lock;import sys,os;\nwith file_lock(sys.argv[1]): os._exit(0)"
            env={**os.environ,'PYTHONPATH':str(Path(__file__).resolve().parents[1]/'src')}
            subprocess.run([sys.executable,'-c',code,str(path)],env=env,check=True,timeout=10)
            self.assertTrue(path.exists())
            with file_lock(path):
                with self.assertRaises(RuntimeError):
                    with file_lock(path):pass

    def test_stale_legacy_pid_migration_but_not_live_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'runtime').mkdir();p=root/'runtime/start.lock';p.write_text('123')
            with patch('factorio_runner.lifecycle.process_exists',return_value=True):
                with self.assertRaises(RuntimeError):
                    with start_lock(root):pass
            with patch('factorio_runner.lifecycle.process_exists',return_value=False):
                with start_lock(root):pass
            self.assertFalse(p.exists())

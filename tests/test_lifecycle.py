import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from factorio_runner import lifecycle as life
from factorio_runner.config import write_json

class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.cfg={'binary':str(self.root/'steam/bin/x64/factorio'),'game_version':'2.0.72',
          'host':'127.0.0.1','game_port':34197,'rcon_port':27015,'world_id':'test-world',
          'seed':22,'startup_timeout':1}
        write_json(self.root/'runner.local.json',self.cfg)
        (self.root/'runtime').mkdir();(self.root/'runtime/rcon-password.txt').write_text('private')
        self.client=Mock();self.client.request.return_value={'world_id':'test-world'}

    def test_attach_never_starts_or_recreates_world(self):
        with patch.object(life,'Client',return_value=self.client),patch.object(life,'reachable',return_value=True),patch.object(life,'prepare') as prep,patch.object(life.subprocess,'Popen') as spawn:
            result=life.start(self.root)
            self.assertEqual(result['state'],'attached');prep.assert_not_called();spawn.assert_not_called()
            self.client.request.assert_any_call('observe',{})

    def test_standalone_start_uses_its_existing_controller_lease(self):
        with patch.object(life,'Client',return_value=self.client) as constructor,patch.object(life,'reachable',return_value=True):
            life.start(self.root,controller=True)
            constructor.assert_called_once_with(self.root.resolve(),controller=True)

    def test_wrong_world_is_not_reset(self):
        self.client.bootstrap.side_effect=RuntimeError('Wrong world')
        with patch.object(life,'Client',return_value=self.client),patch.object(life,'reachable',return_value=True),patch.object(life,'prepare') as prep:
            with self.assertRaisesRegex(RuntimeError,'Wrong world'):life.start(self.root)
            prep.assert_not_called()

    def test_version_mismatch_does_not_launch(self):
        with patch.object(life,'Client',return_value=self.client),patch.object(life,'reachable',return_value=False),patch.object(life,'binary_version',return_value='2.0.99'),patch.object(life.subprocess,'Popen') as spawn:
            with self.assertRaisesRegex(RuntimeError,'Steam updated'):life.start(self.root)
            spawn.assert_not_called()

    def test_restart_selects_latest_save_and_does_not_create(self):
        saves=self.root/'runtime/server/saves';saves.mkdir(parents=True)
        a=saves/'initial.zip';a.write_text('older')
        b=saves/'_autosave1.zip';b.write_text('newer')
        import os
        os.utime(a,(1,1));os.utime(b,(2,2))
        proc=Mock();proc.poll.return_value=None;proc.pid=123
        with patch.object(life,'Client',return_value=self.client),patch.object(life,'reachable',return_value=False),patch.object(life,'binary_version',return_value='2.0.72'),patch.object(life,'prepare'),patch.object(life.subprocess,'Popen',return_value=proc) as spawn,patch.object(life.subprocess,'run') as create:
            result=life.start(self.root)
            self.assertEqual(result['state'],'started');create.assert_not_called()
            args=spawn.call_args.args[0]
            self.assertIn(str(b),args);self.assertIn('127.0.0.1:27015',args)

    def test_failed_server_does_not_fallback_to_old_save(self):
        saves=self.root/'runtime/server/saves';saves.mkdir(parents=True)
        (saves/'only.zip').write_text('broken')
        proc=Mock();proc.poll.return_value=1;proc.pid=123
        with patch.object(life,'Client',return_value=self.client),patch.object(life,'reachable',return_value=False),patch.object(life,'binary_version',return_value='2.0.72'),patch.object(life,'prepare'),patch.object(life.subprocess,'Popen',return_value=proc) as spawn:
            with self.assertRaisesRegex(RuntimeError,'exited'):life.start(self.root)
            self.assertEqual(spawn.call_count,1)

    def test_prepare_uses_isolated_directories(self):
        source=self.root/'bridge/factorio-runner';source.mkdir(parents=True)
        (source/'info.json').write_text('{"factorio_version":"2.0"}')
        (source/'control.lua').write_text('-- test')
        (self.root/'steam/data/base').mkdir(parents=True)
        life.prepare(self.root,self.cfg)
        content=(self.root/'runtime/server.ini').read_text()
        self.assertIn((self.root/'runtime/server').as_posix(),content)
        self.assertTrue((self.root/'runtime/mods/factorio-runner_0.1.0/control.lua').exists())
        mods=json.loads((self.root/'runtime/mods/mod-list.json').read_text())['mods']
        self.assertFalse(next(m['enabled'] for m in mods if m['name']=='space-age'))

    def test_readiness_names_the_failed_serializer(self):
        from factorio_runner.rcon import RconError
        def request(op,args=None):
            if op=='technology':raise RconError('bad property')
            return {}
        self.client.request.side_effect=request
        with self.assertRaisesRegex(RuntimeError,'readiness failed at technology'):
            life.readiness(self.client)

    def test_watch_reuses_connected_follower_without_launch(self):
        self.client.request.side_effect=[{}, {'viewers':[{'following':True}]}, {'viewers':[{'following':True}]}, {'tick':100}]
        with patch.object(life,'Client',return_value=self.client),patch.object(life,'launch_viewer') as launch:
            self.assertTrue(life.watch_world(self.root,timeout=0)['viewer_connected'])
            launch.assert_not_called()

            self.client.request.assert_called_with('observe')

    def test_failed_post_join_read_is_not_ready(self):
        from factorio_runner.rcon import BridgeRejected
        self.client.request.side_effect=[{}, {'viewers':[]}, {'viewers':[{'following':True}]}, BridgeRejected('Not a player.')]
        with patch.object(life,'Client',return_value=self.client),patch.object(life,'launch_viewer') as launch:
            with self.assertRaisesRegex(RuntimeError,'observation failed after spectator join'):
                life.watch_world(self.root,timeout=0)
            launch.assert_called_once()

    def test_running_old_bridge_gives_restart_guidance_only_for_observe(self):
        from factorio_runner.rcon import BridgeRejected
        client=life.Client(self.root,controller=True)
        with patch.object(client.rcon,'call',side_effect=BridgeRejected('Not a player.')):
            with self.assertRaisesRegex(BridgeRejected,'python runner.py restart'):
                client.request('observe')
            with self.assertRaisesRegex(BridgeRejected,'^Not a player[.]$'):
                client.request('craft',{'recipe':'lab'},'craft-id')

    def test_watch_requires_join_confirmation(self):
        self.client.request.side_effect=[{}, {'viewers':[]}, {'viewers':[]}]
        with patch.object(life,'Client',return_value=self.client),patch.object(life,'launch_viewer') as launch:
            with self.assertRaisesRegex(RuntimeError,'join was not confirmed'):
                life.watch_world(self.root,timeout=0)
            launch.assert_called_once()

if __name__=='__main__':unittest.main()

import importlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch
import zipfile
from factorio_runner.config import write_json
from factorio_runner.locking import file_lock
restart=importlib.import_module('factorio_runner.restart')


class RestartTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.cfg={'binary':str(self.root/'factorio.exe'),'world_id':'owned-world','game_version':'2.1.28'}
        write_json(self.root/'runner.local.json',self.cfg);write_json(self.root/'runtime/server-process.json',{'pid':123})
        self.identity={'pid':123,'started':'unique-start'}
    def test_reject_viewer_and_wrong_executable_without_exposing_commandline(self):
        info={'pid':123,'executable':self.cfg['binary'],'started':'token','command_line':f'factorio.exe --config "{self.root}/runtime/viewer.ini" --mp-connect localhost --rcon-password secret'}
        for reason in ('viewer','executable'):
            if reason=='executable':info['executable']='another.exe'
            with self.assertRaises(RuntimeError) as caught:restart.verify_identity(info,123,self.cfg['binary'],self.root/'runtime/server.ini')
            self.assertNotIn('secret',str(caught.exception))
    def test_exact_config_token_required_not_similar_path(self):
        info={'pid':123,'executable':self.cfg['binary'],'started':'token','command_line':f'factorio.exe --config "{self.root}/runtime/server.ini.other" --start-server save.zip'}
        with self.assertRaises(RuntimeError):restart.verify_identity(info,123,self.cfg['binary'],self.root/'runtime/server.ini')
        info['command_line']=info['command_line'].replace('server.ini.other','server.ini')
        self.assertEqual(restart.verify_identity(info,123,self.cfg['binary'],self.root/'runtime/server.ini'),{'pid':123,'started':'token'})
    def test_active_controller_blocks_restart(self):
        with file_lock(self.root/'runtime/controller.guard'),patch.object(restart,'terminate_owned') as kill:
            with self.assertRaises(RuntimeError):restart.restart(self.root)
        kill.assert_not_called()
    def test_wrong_world_never_saves_or_stops_process(self):
        client=Mock();client.rcon.call.return_value={'world_id':'wrong','protocol':1,'game_version':'2.1.28'}
        with patch.object(restart,'reachable',return_value=True),patch.object(restart,'owned_process',return_value=self.identity),patch.object(restart,'Client',return_value=client),patch.object(restart,'checkpoint') as save,patch.object(restart,'terminate_owned') as kill:
            with self.assertRaisesRegex(RuntimeError,'identity'):restart.restart(self.root)
        save.assert_not_called();kill.assert_not_called()
    def test_failed_checkpoint_never_stops_server(self):
        client=Mock();client.rcon.call.return_value={'world_id':'owned-world','protocol':1,'game_version':'2.1.28','bridge_revision':7}
        with patch.object(restart,'reachable',return_value=True),patch.object(restart,'owned_process',return_value=self.identity),patch.object(restart,'Client',return_value=client),patch.object(restart,'checkpoint',side_effect=RuntimeError('Save incomplete')),patch.object(restart,'terminate_owned') as kill:
            with self.assertRaisesRegex(RuntimeError,'Save incomplete'):restart.restart(self.root)
        kill.assert_not_called()
    def test_revision_gate_bypassed_only_for_verified_checkpoint_and_exact_save_restart(self):
        client=Mock();client.rcon.call.return_value={'world_id':'owned-world','protocol':1,'game_version':'2.1.28','bridge_revision':7}
        target=self.root/'runtime/server/saves/verified.zip';calls=[]
        with patch.object(restart,'reachable',side_effect=[True,False]),patch.object(restart,'owned_process',return_value=self.identity),patch.object(restart,'Client',return_value=client),patch.object(restart,'checkpoint',side_effect=lambda *a:(calls.append('saved') or target)),patch.object(restart,'terminate_owned',side_effect=lambda *a:calls.append('stopped')),patch.object(restart,'start',return_value={'state':'started','hello':{'bridge_revision':8}}) as start:
            result=restart.restart(self.root)
        self.assertEqual(calls,['saved','stopped'])
        start.assert_called_once_with(self.root.resolve(),watch=False,controller=True,save_path=target)
        self.assertEqual(result['hello']['bridge_revision'],8)
        client.request.assert_not_called()
    def test_checkpoint_waits_for_named_save_and_complete_archive(self):
        log=self.root/'runtime/server.log';log.write_text('Old Saving finished\n');client=Mock()
        def request(command):
            name=command.split('game.server_save("')[1].split('"')[0]
            target=self.root/'runtime/server/saves'/(name+'.zip');target.parent.mkdir(parents=True)
            with zipfile.ZipFile(target,'w') as z:z.writestr('world','fixture')
            with log.open('a') as stream:stream.write('Saving game as '+str(target)+'\nSaving finished\n')
            return 'checkpoint-requested'
        client.rcon.command.side_effect=request
        target=restart.checkpoint(client,self.root)
        self.assertTrue(target.is_file());self.assertTrue(zipfile.is_zipfile(target))
    def test_old_save_completion_is_not_checkpoint_evidence(self):
        (self.root/'runtime/server.log').write_text('Saving finished\n');client=Mock();client.rcon.command.return_value='checkpoint-requested'
        with self.assertRaisesRegex(RuntimeError,'not confirmed'):restart.checkpoint(client,self.root,timeout=0)

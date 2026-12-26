from pathlib import Path
import sys
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from factorio_runner.viewer import camera_command
try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime=None

@unittest.skipUnless(LuaRuntime,'Install .[test]')
class CameraTests(unittest.TestCase):
    def setUp(self):
        self.lua=LuaRuntime()
        self.lua.execute('''
        surface={};target={valid=true,type='character',surface=surface}
        p={connected=true,name='watcher',surface=surface,controller_type=1,
          set_controller=function(spec) camera=spec end,exit_cutscene=function() exited=true end}
        game={connected_players={p},get_player=function(name) requested_name=name;return p end,
          get_entity_by_unit_number=function(id) requested_entity=id;return target end}
        defines={controllers={cutscene=5}};helpers={table_to_json=function() return 'ok' end}
        rcon={print=function() end}
        ''')
    def run_command(self,**kwargs):
        self.lua.execute(camera_command(42,**kwargs).removeprefix('/silent-command '))
    def test_follows_entity_without_taking_control(self):
        self.run_command()
        self.assertEqual(self.lua.globals().camera.type,5)
        self.assertTrue(self.lua.eval('camera.waypoints[1].target==target'))
        self.assertEqual(self.lua.globals().camera.waypoints[1].time_to_wait,86400*60)
    def test_name_cannot_inject_lua(self):
        name='a"; error("bad") --'
        self.run_command(player=name)
        self.assertEqual(self.lua.globals().requested_name,name)
    def test_ambiguous_viewer_rejected(self):
        self.lua.execute('game.connected_players={p,p}')
        with self.assertRaises(Exception):self.run_command()
    def test_unfollow_exits_cutscene(self):
        self.lua.execute('p.controller_type=5')
        self.run_command(follow=False)
        self.assertTrue(self.lua.globals().exited)
    def test_existing_cutscene_preserved(self):
        self.lua.execute('p.controller_type=5')
        with self.assertRaises(Exception):self.run_command()
        self.assertIsNone(self.lua.globals().camera)

if __name__=='__main__':unittest.main()

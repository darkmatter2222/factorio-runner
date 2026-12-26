import importlib.util
import json
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from factorio_runner.rcon import Rcon,RconError
from factorio_runner.config import initialize,load
from factorio_runner.client import Client
from factorio_runner.lifecycle import start_lock,viewer_arguments,prepare
from factorio_runner.planning import production,layout,map_svg
from factorio_runner.memory import Memory
spec=importlib.util.spec_from_file_location('verify',ROOT/'tools/verify_rocket.py')
verify=importlib.util.module_from_spec(spec);spec.loader.exec_module(verify)

class RconTests(unittest.TestCase):
    def fake_server(self,callback):
        listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(1)
        errors=[]
        def work():
            try:
                conn,_=listener.accept()
                with conn:callback(conn)
            except Exception as e:errors.append(e)
            finally:listener.close()
        thread=threading.Thread(target=work,daemon=True);thread.start()
        return Rcon('127.0.0.1',listener.getsockname()[1],'secret',2),thread,errors

    def test_fragmented_multipart_utf8(self):
        def server(s):
            self.assertEqual(Rcon._read(s),(1,3,b'secret'))
            Rcon._send(s,1,0,'');Rcon._send(s,1,2,'')
            ident,_,command=Rcon._read(s)
            self.assertEqual(ident,2)
            import re
            marker=re.search(rb'__factorio_runner_end_[a-f0-9]+__',command).group()
            # No second request is required to complete this reply.
            s.settimeout(.05)
            with self.assertRaises(socket.timeout):s.recv(1)
            s.settimeout(2)
            payload='hello π'.encode()
            for body in [payload[:-1],payload[-1:]]:
                data=struct.pack('<ii',2,0)+body+b'\0\0'
                frame=struct.pack('<i',len(data))+data
                for b in frame:s.sendall(bytes([b]))
            Rcon._send(s,2,0,marker[:12].decode())
            Rcon._send(s,2,0,marker[12:].decode())
        c,t,errors=self.fake_server(server)
        self.assertEqual(c.command('/silent-command rcon.print(1)'),'hello π');t.join();self.assertFalse(errors)

    def test_auth_rejected(self):
        def server(s):Rcon._read(s);Rcon._send(s,-1,2,'')
        c,t,e=self.fake_server(server)
        with self.assertRaisesRegex(RconError,'authentication'):c.command('/silent-command rcon.print(1)')
        t.join();self.assertFalse(e)

    def test_truncated_packet(self):
        a,b=socket.socketpair()
        with a,b:
            a.sendall(struct.pack('<i',20)+b'abc');a.shutdown(socket.SHUT_WR)
            with self.assertRaisesRegex(RconError,'complete response'):Rcon._read(b)

    def test_oversize_packet(self):
        a,b=socket.socketpair()
        with a,b:
            a.sendall(struct.pack('<i',10000000))
            with self.assertRaisesRegex(RconError,'frame size'):Rcon._read(b)

    def test_json_bridge_failure(self):
        c=Rcon('unused',1,'unused')
        with patch.object(c,'command',return_value='not json'):
            with self.assertRaises(RconError):c.call({'op':'hello'})
        with patch.object(c,'command',return_value='{"ok":false,"error":"Wrong world"}'):
            with self.assertRaisesRegex(RconError,'Wrong world'):c.call({'op':'hello'})

    @unittest.skipUnless(importlib.util.find_spec("lupa"), "Install .[test]")
    def test_payload_is_lua_string_not_code(self):
        from lupa import LuaRuntime
        l=LuaRuntime();received=[]
        l.globals().capture=lambda value:received.append(value)
        l.execute('rcon={print=function(x) end};remote={call=function(a,b,c) capture(c);return "ok" end}')
        q={'op':'inspect','args':{'name':'x"); error("injected") --\\\n☃'}}
        c=Rcon('unused',1,'unused')
        with patch.object(c,'command',return_value='{"ok":true,"result":42}') as command:
            self.assertEqual(c.call(q),42)
            l.execute(command.call_args.args[0].removeprefix('/silent-command '))
        self.assertEqual(json.loads(received[0]),q)

    @unittest.skipUnless(importlib.util.find_spec("lupa"), "Install .[test]")
    def test_outer_lua_error_is_reported_before_terminator(self):
        from lupa import LuaRuntime
        l=LuaRuntime();output=[]
        l.globals().capture=output.append
        l.globals().encode=lambda v:json.dumps(dict(v.items()))
        l.execute('rcon={print=capture};helpers={table_to_json=encode}')
        command=Rcon._framed_command('/silent-command error("recipe compatibility failure")','MARKER')
        l.execute(command.removeprefix('/silent-command '))
        self.assertEqual(output[-1],'MARKER')
        self.assertFalse(json.loads(output[0])['ok'])
        self.assertIn('recipe compatibility failure',json.loads(output[0])['error'])

class PersistenceTests(unittest.TestCase):
    def test_initialization_is_idempotent_and_secret_not_in_config(self):
        with tempfile.TemporaryDirectory() as d,patch('factorio_runner.config.binary_version',return_value='2.0.72'):
            p=Path(d);a=initialize(p,binary=p/'factorio.exe')
            secret=(p/'runtime/rcon-password.txt').read_text()
            b=initialize(p,binary='other.exe')
            self.assertEqual(a,b);self.assertNotIn(secret,(p/'runner.local.json').read_text())
            self.assertEqual(secret,(p/'runtime/rcon-password.txt').read_text())

    def test_start_lock_rejects_concurrent_owner_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as d:
            with start_lock(d):
                with self.assertRaises(RuntimeError):
                    with start_lock(d):pass
            with start_lock(d):pass

    def test_memory_is_world_scoped(self):
        with tempfile.TemporaryDirectory() as d:
            m=Memory(d);m.put('a','task',{'step':1});m.put('b','task',{'step':2})
            self.assertEqual(m.get('a'),{'task':{'step':1}})
            m.put('a','task',{'step':3});self.assertEqual(m.get('a')['task']['step'],3)
            m.db.close()

    def test_client_requires_action_id_and_rejects_wrong_world(self):
        with tempfile.TemporaryDirectory() as d,patch('factorio_runner.config.binary_version',return_value='2.0.72'):
            initialize(Path(d),binary='factorio');c=Client(d)
            with self.assertRaises(ValueError):c.request('build')
            with patch.object(c.rcon,'call',return_value={'world_id':'wrong','protocol':1}):
                with self.assertRaisesRegex(RuntimeError,'Wrong world'):c.request('hello')

    def test_viewer_arguments_keep_paths_as_single_arguments(self):
        args=viewer_arguments(Path('folder with spaces'),{'host':'127.0.0.1','game_port':34197})
        self.assertIn('--disable-audio',args)
        self.assertIn('--fullscreen=false',args)
        self.assertIn('folder with spaces',args[1]);self.assertEqual(args[-1],'127.0.0.1:34197')

class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.binding={'world_id':'world','game_version':'2.0.72','bridge_version':'0.1.0',
            'protocol':1,'baseline_tick':100,'baseline_launches':1,'force':'player','surface':'nauvis'}
        self.launch={'world_id':'world','tick':200,'silo':42,'force':'player','surface':'nauvis'}
        self.evidence={k:self.binding[k] for k in ['world_id','game_version','bridge_version','protocol']}
        self.evidence.update(tick=300,launches=[dict(self.launch,tick=90),self.launch])

    def test_real_new_event_passes(self):self.assertEqual(verify.verify(self.binding,self.evidence),self.launch)
    def test_old_launch_fails(self):
        self.evidence['launches']=self.evidence['launches'][:1]
        with self.assertRaises(ValueError):verify.verify(self.binding,self.evidence)
    def test_wrong_identity_fails(self):
        for key in ['world_id','game_version','bridge_version','protocol']:
            with self.subTest(key=key),self.assertRaises(ValueError):
                verify.verify(self.binding,dict(self.evidence,**{key:'wrong'}))
    def test_launch_order_does_not_pass(self):
        self.evidence['launches']=[{'ordered':True}]*2
        with self.assertRaises(ValueError):verify.verify(self.binding,self.evidence)
    def test_rollback_fails(self):
        with self.assertRaises(ValueError):verify.verify(self.binding,dict(self.evidence,tick=50))
    def test_wrong_force_fails(self):
        self.evidence['launches'][1]=dict(self.launch,force='enemy')
        with self.assertRaises(ValueError):verify.verify(self.binding,self.evidence)

class PlanningTests(unittest.TestCase):
    def test_rate_uses_live_recipe_yield_and_speed(self):
        recipe={'energy':.5,'products':[{'name':'wire','amount':2}], 'ingredients':[{'name':'copper','amount':1}]}
        r=production(recipe,8,'wire',.5)
        self.assertEqual(r['machines'],4);self.assertEqual(r['inputs_per_second'],{'copper':4})
    def test_layout_rotation_and_bill(self):
        r=layout({'entities':[{'item':'belt','x':1,'y':0,'direction':0}]},10,20,90)
        self.assertEqual(r['placements'][0],{'item':'belt','position':{'x':10,'y':21},'direction':4})
        self.assertEqual(r['bill_of_materials'],{'belt':1})
    def test_nonfinite_plans_rejected(self):
        with self.assertRaises(ValueError):layout({'entities':[]},float('nan'),0)
    def test_svg_escapes_labels(self):
        svg=map_svg({'entities':[{'name':'<script>','type':'tree','position':{'x':0,'y':0}}]},
                    {'character':{'position':{'x':0,'y':0}}}, {'x':0,'y':0},16)
        self.assertNotIn('<script>',svg);self.assertIn('&lt;script&gt;',svg)

if __name__=='__main__':unittest.main()

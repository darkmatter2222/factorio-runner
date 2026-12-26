import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from unittest.mock import patch
from factorio_runner.autonomy.model import Model

class ModelTests(unittest.TestCase):
    def setUp(self):
        self.payloads=[];self.mode='valid';owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):self.send({'data':[{'id':'qwen4-35b-a3b'}]})
            def do_POST(self):
                owner.payloads.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                decision={'kind':'note','name':'connection','arguments':{'ok':True},'public_status':'Connected'}
                message={'reasoning_content':'private test sentinel','tool_calls':[{'function':{'name':'decide','arguments':json.dumps(decision)}}]}
                if owner.mode=='missing':message['tool_calls']=[]
                self.send({'choices':[{'message':message,'finish_reason':'length' if owner.mode=='truncated' else 'tool_calls'}],'usage':{'total_tokens':42}})
            def send(self,obj):
                raw=json.dumps(obj).encode();self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        self.model=Model('http://127.0.0.1:'+str(self.server.server_port)+'/v1')
    def test_probe_and_native_tool_round_trip(self):
        self.assertEqual(self.model.probe()['model'],'qwen4-35b-a3b')
        decision,usage=self.model.decide('Launch rocket',{'tick':1})
        self.assertEqual(decision['kind'],'note');self.assertEqual(usage['total_tokens'],42)
        self.assertNotIn('private test sentinel',json.dumps([decision,usage]))
        self.assertEqual(self.payloads[0]['tool_choice']['function']['name'],'decide')
    def test_truncated_and_missing_tool_output_are_not_executed(self):
        for mode in ('truncated','missing'):
            self.mode=mode
            with self.assertRaises(ValueError):self.model.decide('Play',{})
    def test_no_silent_model_substitution(self):
        self.model.model='different'
        with self.assertRaisesRegex(RuntimeError,'not found'):self.model.probe()
    def test_cli_connection_canary_without_game_launch(self):
        import tempfile
        from types import SimpleNamespace
        from factorio_runner.autonomy.runtime import run
        with tempfile.TemporaryDirectory() as root:
            result=run(SimpleNamespace(base_url=self.model.base_url,model=self.model.model,check=True),root)
        self.assertEqual(result['structured_decision'],'passed')

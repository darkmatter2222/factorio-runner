import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from unittest.mock import patch
from factorio_runner.autonomy.model import Model

class ModelTests(unittest.TestCase):
    def setUp(self):
        self.payloads=[];self.mode='valid';self.decisions=[];owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):self.send({'data':[{'id':'qwen4-35b-a3b'}]})
            def do_POST(self):
                owner.payloads.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                decision={'kind':'note','name':'connection','arguments':{'ok':True},'public_status':'Connected'}
                if owner.decisions:decision=owner.decisions.pop(0)
                message={'reasoning_content':'private test sentinel','tool_calls':[{'function':{'name':'decide','arguments':json.dumps(decision)}}]}
                if owner.mode=='missing':message['tool_calls']=[]
                if owner.mode=='bad_shape':
                    message['tool_calls'][0]['function']['arguments']=json.dumps({'name':'observe','arguments':[],'private_unknown_field':'DO_NOT_LOG_VALUE'})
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

    def test_invalid_response_logs_structure_not_transcript(self):
        events=[];self.model.event_sink=events.append;self.mode='bad_shape'
        with self.assertRaisesRegex(ValueError,'Missing required fields: kind'):
            self.model.decide('Play',{})
        invalid=next(e for e in events if e['event']=='model_invalid')
        self.assertIn('request_id',invalid);self.assertIn('elapsed_ms',invalid)
        self.assertEqual(invalid['field_types']['arguments'],'list')
        serialized=json.dumps(events)
        self.assertNotIn('private test sentinel',serialized)
        self.assertNotIn('DO_NOT_LOG_VALUE',serialized)

    def test_valid_http_decisions_reach_controller_and_complete_navigation(self):
        import tempfile
        from factorio_runner.autonomy.controller import Controller
        from factorio_runner.autonomy.runtime import loop,DEFAULTS
        from test_autonomy import Game
        self.decisions=[
            {'kind':'inspect','name':'observe','arguments':{},'public_status':'Checking factory'},
            {'kind':'note','name':'tested_fact','arguments':{'checked':True},'public_status':''},
            {'kind':'skill','name':'navigate','arguments':{'position':{'x':20,'y':0}},'public_status':'Walking to worksite'}]
        events=[];stop=threading.Event()
        def emit(event):
            events.append(event)
            if event['event']=='skill_completed':stop.set()
        with tempfile.TemporaryDirectory() as root:
            game=Game();controller=Controller(game,root,emit)
            loop(controller,self.model,'Play',{**DEFAULTS,'tick_seconds':.01},root,stop_event=stop,max_cycles=200)
            self.assertTrue(stop.is_set(),'Valid model response did not reach skill completion')
            self.assertEqual(game.position,{'x':20,'y':0})
            self.assertEqual(controller.state['notes']['tested_fact'],{'checked':True})
            decisions=[e for e in events if e['event']=='model_decision']
            self.assertEqual([e['kind'] for e in decisions[:3]],['inspect','note','skill'])
            self.assertFalse(any(e['event'] in ('model_error','decision_rejected') for e in events))
    def test_recovery_mode_constrains_kind_without_changing_normal_schema(self):
        option={'name':'gather','arguments':{'resource':'iron-ore','position':{'x':2,'y':0},'count':7},'basis':'charted evidence'}
        self.decisions=[{'kind':'skill','name':option['name'],'arguments':option['arguments'],'public_status':'Gathering missing ore'}]
        self.model.decide('Play',{'planning':{'require_skill':True,'suggested_skills':[option]}})
        self.assertEqual(self.payloads[-1]['tools'][0]['function']['parameters']['properties']['kind']['enum'],['skill'])
        self.model.decide('Play',{})
        self.assertEqual(self.payloads[-1]['tools'][0]['function']['parameters']['properties']['kind']['enum'],['skill','inspect','note'])

    def test_reserved_science_step_limits_skill_schema(self):
        step={'name':'craft','arguments':{'recipe':'iron-gear-wheel','count':10}}
        self.decisions=[dict(step,kind='skill',public_status='Crafting gears')]
        self.model.decide('Play',{'planning':{'require_skill':True,'prerequisite':{'reserve_inputs':True,'step':step}}})
        params=self.payloads[-1]['tools'][0]['function']['parameters']
        self.assertEqual(params['properties']['name']['enum'],['craft'])
        self.assertIn('iron-gear-wheel',self.payloads[-1]['messages'][0]['content'])

    def test_execution_prompt_without_a_candidate_does_not_invent_a_skill(self):
        self.mode='bad_shape'
        from factorio_runner.autonomy.model import DecisionError
        with self.assertRaises(DecisionError) as error:
            self.model.decide('Play',{'planning':{'require_skill':True,'suggested_skills':[]}})
        self.assertNotIn('expected_example',error.exception.diagnostic)
        self.assertNotIn('Required decision example',self.payloads[-1]['messages'][0]['content'])
        self.assertEqual(self.payloads[-1]['tools'][0]['function']['parameters']['properties']['kind']['enum'],['skill'])

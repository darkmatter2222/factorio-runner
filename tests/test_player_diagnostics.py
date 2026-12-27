import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from factorio_runner.autonomy.model import validate_decision,DecisionError
from factorio_runner.autonomy.diagnostics import RunLog,safe_endpoint
from factorio_runner.autonomy.runtime import loop,DEFAULTS
from test_autonomy import Game
from factorio_runner.autonomy.controller import Controller


def response(decision):
    return {'choices':[{'finish_reason':'tool_calls','message':{'reasoning_content':'NEVER_LOG_THIS_REASONING',
        'content':'NEVER_LOG_THIS_CONTENT','tool_calls':[{'function':{'name':'decide','arguments':json.dumps(decision)}}]}}]}


class DecisionDiagnosticsTests(unittest.TestCase):
    def test_reports_exact_missing_fields_and_bad_types(self):
        with self.assertRaises(DecisionError) as caught:
            validate_decision(response({'name':'observe','arguments':[]}))
        detail=caught.exception.diagnostic
        self.assertIn('kind',detail['missing_fields'])
        self.assertEqual(detail['field_types']['arguments'],'list')
        self.assertIn('Missing required fields: kind',str(caught.exception))
        self.assertIn('arguments must be an object',str(caught.exception))
        self.assertNotIn('NEVER_LOG',json.dumps(detail))
    def test_missing_status_and_serialized_object_are_presentation_only(self):
        result,normalizations=validate_decision(response({'kind':'inspect','name':'observe','arguments':'{}'}))
        self.assertEqual(result,{'kind':'inspect','name':'observe','arguments':{},'public_status':''})
        self.assertEqual(len(normalizations),2)
    def test_object_transport_supported_without_changing_action(self):
        decision={'kind':'skill','name':'navigate','arguments':{'position':{'x':3,'y':4}},'public_status':''}
        result=response(decision);result['choices'][0]['message']['tool_calls'][0]['function']['arguments']=decision
        parsed,changes=validate_decision(result)
        self.assertEqual(parsed,decision);self.assertTrue(changes)
    def test_never_infers_kind_or_ignores_unknown_fields(self):
        for decision in ({'name':'navigate','arguments':{}},{'kind':'skill','name':'navigate','arguments':{},'code':'secret private contents'}):
            with self.assertRaises(DecisionError) as caught:validate_decision(response(decision))
            self.assertNotIn('secret private contents',json.dumps(caught.exception.diagnostic))
    def test_malformed_envelopes_are_actionable_not_keyerrors(self):
        for bad in (None,[],{}, {'choices':[None]},response([])):
            with self.assertRaises(DecisionError):validate_decision(bad)
    def test_multicall_response_cannot_hide_extra_action(self):
        r=response({'kind':'inspect','name':'observe','arguments':{}})
        calls=r['choices'][0]['message']['tool_calls'];calls.append(copy.deepcopy(calls[0]))
        with self.assertRaisesRegex(DecisionError,'exactly one'):validate_decision(r)


class LoggingTests(unittest.TestCase):
    def test_event_name_does_not_conflict_with_payload_kind(self):
        with tempfile.TemporaryDirectory() as root:
            events=[];controller=Controller(Game(),root,events.append)
            controller.event('model_decision',kind='inspect',name='observe')
            self.assertEqual(events[-1]['event'],'model_decision')
            self.assertEqual(events[-1]['kind'],'inspect')

    def test_readable_console_json_file_and_latest_validation_diagnostic(self):
        with tempfile.TemporaryDirectory() as root,contextlib.redirect_stdout(io.StringIO()) as out:
            log=RunLog(root)
            try:log.emit({'event':'model_invalid','request_id':'test','validation_errors':['Missing required fields: kind']})
            finally:log.close()
            self.assertIn('MODEL INVALID',out.getvalue())
            row=json.loads((Path(root)/'runtime/player.jsonl').read_text())
            self.assertIn('timestamp',row)
            self.assertEqual(json.loads((Path(root)/'runtime/last-model-error.json').read_text())['request_id'],'test')
    def test_log_rotation_bounds_retained_files(self):
        with tempfile.TemporaryDirectory() as root,contextlib.redirect_stdout(io.StringIO()):
            log=RunLog(root,max_bytes=300,backups=2)
            try:
                for _ in range(15):log.emit({'event':'status','mode':'planning','message':'x'*80})
            finally:log.close()
            self.assertLessEqual(len(list((Path(root)/'runtime').glob('player.log*'))),3)
            self.assertLessEqual(len(list((Path(root)/'runtime').glob('player.jsonl*'))),3)
    def test_endpoint_redaction(self):
        self.assertEqual(safe_endpoint('http://user:password@host:8110/v1?api_key=secret#secret'),'http://host:8110/v1')


class RetryTests(unittest.TestCase):
    def test_specific_feedback_keeps_retrying_after_three_failures(self):
        import factorio_runner.autonomy.runtime as runtime
        now=[100.0];requests=[]
        class InvalidModel:
            def decide(self,goal,context):
                requests.append((now[0],copy.deepcopy(context)))
                raise DecisionError(['Missing required fields: kind'],{'field_types':{'arguments':'dict'}})
        class Worker:
            def __init__(self,model):self.model=model;self.busy=False;self.started=0;self.result=None
            def request(self,goal,context,token):
                self.busy=True;self.started=now[0]
                try:self.model.decide(goal,context)
                except DecisionError as exc:self.result=(token,None,exc.diagnostic)
            def poll(self):
                result=self.result
                if result:self.result=None;self.busy=False
                return result
        events=[]
        with tempfile.TemporaryDirectory() as root:
            c=Controller(Game(),root,events.append)
            with patch.object(runtime,'PlannerWorker',Worker),patch.object(runtime.time,'monotonic',side_effect=lambda:now[0]),patch.object(runtime.time,'sleep',side_effect=lambda delay:now.__setitem__(0,now[0]+delay)):
                loop(c,InvalidModel(),'Play',DEFAULTS,root,max_cycles=35)
            self.assertFalse(c.state['paused'])
            self.assertGreater(len(requests),3)
            self.assertGreaterEqual(requests[1][0]-requests[0][0],2)
            self.assertGreaterEqual(requests[2][0]-requests[1][0],4)
            self.assertIn('validation_errors',requests[1][1]['last_query']['model_error'])
            self.assertEqual([e['attempt'] for e in events if e['event']=='model_error'][:4],[1,2,3,4])
            self.assertGreaterEqual(requests[3][0]-requests[2][0],8)
    def test_resume_resets_failure_budget_even_on_next_iteration(self):
        import factorio_runner.autonomy.runtime as runtime
        now=[100.0];resumed=[False];events=[]
        class Worker:
            def __init__(self,model):self.busy=False;self.started=0;self.result=None
            def request(self,goal,context,token):
                self.busy=True;self.started=now[0];self.result=(token,None,{'message':'format failure'})
            def poll(self):
                result=self.result
                if result:self.result=None;self.busy=False
                return result
        with tempfile.TemporaryDirectory() as root:
            c=Controller(Game(),root,events.append)
            def sleep(delay):
                now[0]+=delay
                if len([e for e in events if e['event']=='model_error'])==3 and not resumed[0] and not c.state['paused']:
                    runtime.send_control('pause',root)
                if c.state['paused'] and not resumed[0]:
                    runtime.send_control('resume',root);resumed[0]=True
            with patch.object(runtime,'PlannerWorker',Worker),patch.object(runtime.time,'monotonic',side_effect=lambda:now[0]),patch.object(runtime.time,'sleep',side_effect=sleep):
                loop(c,None,'Play',DEFAULTS,root,max_cycles=40)
            attempts=[e['attempt'] for e in events if e['event']=='model_error']
            self.assertEqual(attempts[:4],[1,2,3,1])


class DecisionRecoveryTests(unittest.TestCase):
    def test_double_encoded_args_drop_only_scalar_metadata(self):
        args={'position':{'x':1,'y':2}}
        result,changes=validate_decision(response({'kind':'skill','name':'navigate','arguments':json.dumps(json.dumps(args)),
                                                   'reasoning_content':'private','confidence':0.9}))
        self.assertEqual(result,{'kind':'skill','name':'navigate','arguments':args,'public_status':''})
        self.assertNotIn('private',str(changes))
        for extra in ({'basis':{'action':'craft'}},{'second_action':'mine'}):
            with self.assertRaises(DecisionError):
                validate_decision(response({'kind':'skill','name':'navigate','arguments':args,**extra}))

    def test_ambiguous_nested_json_rejected(self):
        for bad in ('{"count":1,"count":20}','[]','null','just text'):
            with self.assertRaises(DecisionError):
                validate_decision(response({'kind':'skill','name':'craft','arguments':bad}))

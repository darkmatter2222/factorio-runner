import tempfile
import unittest
from unittest.mock import Mock,patch
from factorio_runner.orders import run_order,verify

class OrdersTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.client=Mock();self.tick=10
        def request(op,args=None,*rest):
            if op=='hello':return {'world_id':'world','tick':self.tick}
            if op=='job':return {'status':'idle'}
            if op=='observe':return {'tick':self.tick,'character':{'inventory':{'iron':5}}}
            return {}
        self.client.request.side_effect=request
        self.actions=[{'operation':'craft','arguments':{'recipe':'iron','count':5}}]
        self.checks=[{'kind':'inventory','item':'iron','minimum':5}]
    def run_order(self,**kwargs):
        return run_order('one','Make iron',self.actions,self.checks,root=self.tmp.name,client=self.client,**kwargs)
    def result(self,**kw):
        return dict({'receipt':{},'job':None,'craft_pending':False,'observation':{'tick':10}},**kw)
    def test_completed_order_does_not_reexecute(self):
        with patch('factorio_runner.orders.step',return_value=self.result()) as action:
            self.assertEqual(self.run_order()['status'],'completed')
            self.assertEqual(self.run_order()['status'],'completed')
            self.assertEqual(action.call_count,1)
    def test_pending_craft_resumes_same_receipt_id(self):
        with patch('factorio_runner.orders.step',side_effect=[self.result(craft_pending=True),self.result()]) as action:
            self.assertEqual(self.run_order()['status'],'waiting')
            self.assertEqual(self.run_order()['status'],'completed')
            self.assertEqual([c.args[2] for c in action.call_args_list],['one-0','one-0'])
    def test_uncertain_mutation_is_not_retried(self):
        with patch('factorio_runner.orders.step',side_effect=TimeoutError('uncertain')) as action:
            row=self.run_order();self.assertEqual(row['pending_id'],'one-0')
            self.assertEqual(self.run_order()['status'],'blocked');self.assertEqual(action.call_count,1)
    def test_short_craft_blocks(self):
        with patch('factorio_runner.orders.step',return_value=self.result(receipt={'partial':True})):
            self.assertEqual(self.run_order()['reason'],'action_incomplete')
    def test_false_postcondition_blocks(self):
        self.checks[0]['minimum']=6
        with patch('factorio_runner.orders.step',return_value=self.result()):
            self.assertEqual(self.run_order()['status'],'blocked')
    def test_world_rollback_and_changed_intent_rejected(self):
        with patch('factorio_runner.orders.step',return_value=self.result(craft_pending=True)):
            self.run_order()
        self.tick=9
        with self.assertRaisesRegex(RuntimeError,'rolled back'):self.run_order()
        self.tick=10;self.actions[0]['arguments']['count']=6
        with self.assertRaisesRegex(ValueError,'different intent'):self.run_order()
    def test_second_order_blocked(self):
        with patch('factorio_runner.orders.step',return_value=self.result(craft_pending=True)):
            self.run_order()
        other=run_order('two','Make iron',self.actions,self.checks,root=self.tmp.name,client=self.client)
        self.assertEqual(other['reason'],'another_order_active')
    def test_transferred_checks_actual_receipt(self):
        c=Mock();c.request.return_value={'status':'done','result':{'moved':3}}
        self.assertFalse(verify(c,[{'kind':'transferred','action_id':'one-1','minimum':4}],{})[0]['passed'])
        self.assertTrue(verify(c,[{'kind':'transferred','action_id':'one-1','minimum':3}],{})[0]['passed'])

    def test_compact_handoff_keeps_evidence_without_repeating_plan(self):
        from factorio_runner.orders import compact_order
        row={'spec':{'objective':'Make iron','actions':[{'operation':'craft','arguments':{'recipe':'iron'}}]*64},
             'status':'waiting','index':1,'pending_id':'one-1','last_result':self.result(),
             'evidence':[{'check':self.checks[0],'passed':True,'actual':5}]}
        out=compact_order(row)
        self.assertNotIn('spec',out);self.assertEqual(out['pending_id'],'one-1')
        self.assertEqual(out['actions_total'],64);self.assertTrue(out['checks'][0]['passed'])

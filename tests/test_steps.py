import unittest
from unittest.mock import Mock
from factorio_runner.steps import step

class StepTests(unittest.TestCase):
    def test_bounded_wait_does_not_repeat_or_cancel(self):
        client=Mock()
        client.request.side_effect=[{'status':'running'}, {'action_id':'a','status':'running'}, {'tick':2}]
        result=step('walk',{'position':{'x':1,'y':1}},'a',timeout=0,client=client)
        self.assertEqual(result['job']['status'],'running')
        self.assertEqual([c.args[0] for c in client.request.call_args_list],['walk','job','observe'])

    def test_old_receipt_does_not_wait_for_an_unrelated_job(self):
        client=Mock()
        client.request.side_effect=[{}, {'action_id':'new','status':'running'}, {'tick':2}]
        result=step('mine',{},'old',client=client)
        self.assertEqual(result['job']['action_id'],'new')
        self.assertEqual(client.request.call_count,3)

    def test_craft_waits_for_queue_before_returning(self):
        from unittest.mock import patch
        client=Mock()
        client.request.side_effect=[{'queued':1}, {'character':{'crafting_queue':[{'count':1}]}},
                                    {'character':{'crafting_queue':[],'inventory':[{'name':'lab','count':1}]}}]
        with patch('factorio_runner.steps.time.sleep'):
            result=step('craft',{'recipe':'lab'},'lab-1',client=client)
        self.assertFalse(result['craft_pending'])
        self.assertEqual([c.args[0] for c in client.request.call_args_list],['craft','observe','observe'])

    def test_craft_timeout_does_not_repeat_submission(self):
        client=Mock()
        client.request.side_effect=[{'queued':1},{'character':{'crafting_queue':[{'count':1}]}}]
        result=step('craft',{'recipe':'lab'},'lab-1',timeout=0,client=client)
        self.assertTrue(result['craft_pending'])
        self.assertEqual(client.request.call_count,2)

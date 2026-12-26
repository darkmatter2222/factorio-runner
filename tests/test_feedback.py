import unittest
from unittest.mock import Mock,patch
from factorio_runner.feedback import wait_for_change,changes
class FeedbackTests(unittest.TestCase):
    def test_early_return_on_inventory_change(self):
        client=Mock();client.request.side_effect=[{'tick':10,'character':{'inventory':{'iron':2}}},{'tick':40,'character':{'inventory':{'iron':3}}}]
        with patch('factorio_runner.feedback.time.sleep'):
            result=wait_for_change(client)
        self.assertEqual(result['changes']['inventory_delta'],{'iron':1});self.assertEqual(client.request.call_count,2)
    def test_zero_timeout_reads_once(self):
        client=Mock();client.request.return_value={'tick':10}
        self.assertFalse(wait_for_change(client,0)['changed']);self.assertEqual(client.request.call_count,1)
    def test_health_and_job_changes_are_reported(self):
        delta=changes({'character':{'health':250},'job':{'status':'running'}},{'character':{'health':200},'job':{'status':'blocked'}})
        self.assertEqual(delta['health'],200);self.assertEqual(delta['job']['status'],'blocked')

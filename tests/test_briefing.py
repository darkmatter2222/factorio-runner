import tempfile
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import unittest
from unittest.mock import patch
from factorio_runner.memory import Memory
from factorio_runner.briefing import briefing

class BriefingTests(unittest.TestCase):
    def test_compact_intent_excludes_history_and_other_worlds(self):
        with tempfile.TemporaryDirectory() as root:
            memory=Memory(root)
            memory.put('one','work-order',{'objective':'power the lab'})
            memory.put('one','all-history',{'text':'not part of briefing'})
            memory.put('one','deferred-issues',{'text':'x'*4001})
            memory.put('two','current-task',{'objective':'wrong world'})
            memory.db.close()
            with patch('factorio_runner.briefing.Client') as factory:
                factory.return_value.request.side_effect=[{'world_id':'one'},{'tick':123}]
                result=briefing(root)
            notes=result['intent_not_evidence']
            self.assertEqual(notes['work-order']['objective'],'power the lab')
            self.assertNotIn('current-task',notes)
            self.assertNotIn('all-history',notes)
            self.assertIn('omitted',notes['deferred-issues'])

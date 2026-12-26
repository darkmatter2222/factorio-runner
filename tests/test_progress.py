import copy
import tempfile
import unittest
from factorio_runner.progress import track_progress

class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.obs={'world_id':'one','tick':1,'character':{'position':{'x':0,'y':0},'inventory':[],
                  'crafting_queue':[]},'production':{'iron-plate':1},'diagnostics':{'blockers':[]}}

    def test_background_ticks_and_production_do_not_hide_stall(self):
        track_progress(self.tmp.name,self.obs,now=0)
        for i in range(1,4):
            self.obs['tick']+=60;self.obs['production']['iron-plate']+=10
            result=track_progress(self.tmp.name,self.obs,now=i)
        self.assertTrue(result['stalled'])
        self.assertEqual(result['unchanged_observations'],3)

    def test_active_job_and_crafting_suppress_idle_alert(self):
        for key in ['job','craft']:
            with self.subTest(key=key):
                obs=copy.deepcopy(self.obs)
                if key=='job':obs['job']={'status':'running'}
                else:obs['character']['crafting_queue']=[{'count':1}]
                track_progress(self.tmp.name,obs,now=0)
                self.assertFalse(track_progress(self.tmp.name,obs,now=200)['stalled'])

    def test_inventory_change_resets_stall(self):
        track_progress(self.tmp.name,self.obs,now=0)
        self.assertTrue(track_progress(self.tmp.name,self.obs,now=200)['stalled'])
        self.obs['character']['inventory']=[{'name':'lab','count':1}]
        self.assertFalse(track_progress(self.tmp.name,self.obs,now=201)['stalled'])

    def test_other_world_does_not_inherit_budget(self):
        track_progress(self.tmp.name,self.obs,now=0)
        self.obs['world_id']='two'
        self.assertEqual(track_progress(self.tmp.name,self.obs,now=200)['unchanged_seconds'],0)

    def test_corrupt_cache_can_recover(self):
        from pathlib import Path
        path=Path(self.tmp.name)/'runtime/progress.json';path.parent.mkdir()
        for text in ['invalid','[]']:
            path.write_text(text)
            self.assertFalse(track_progress(self.tmp.name,self.obs,now=0)['stalled'])

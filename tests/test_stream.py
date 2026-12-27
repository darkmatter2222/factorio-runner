import contextlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from factorio_runner.autonomy.diagnostics import RunLog
from factorio_runner.autonomy.stream import BAD, BUSY, GOOD, PALETTE, Console, clip, describe, terminal_color


class Terminal(io.StringIO):
    def isatty(self):
        return True


class StreamTests(unittest.TestCase):
    def test_color_badges_track_outcome_and_reset_even_on_errors(self):
        with patch('factorio_runner.autonomy.stream.terminal_color',return_value=(True,None)):
            console=Console()
        for tone,event in [
            (GOOD,{'event':'skill_completed','inventory_delta':{'copper-plate':10,'copper-ore':-10}}),
            (GOOD,{'event':'steam_load_verified'}),
            (BUSY,{'event':'model_request'}),
            (BUSY,{'event':'action_started','operation':'mine','target':'copper-ore','count':5,'node':2}),
            (BUSY,{'event':'checkpoint_requested'}),
            (BAD,{'event':'status','mode':'paused','pause_reason':'No fuel'}),
            (BAD,{'event':'model_invalid','validation_errors':['Missing field']}),
            (BAD,{'event':'skill_blocked','reason':'No manual crafter.'}),
            (BAD,{'event':'fatal','error':'test'})]:
            with self.subTest(event=event),patch.dict(os.environ,COLUMNS='96'):
                text=console.render(event,'[19:42:50]')
                self.assertIn('38;2;'+PALETTE[tone],text)
                self.assertIn('\033[7m',text)
                self.assertTrue(text.endswith('\033[0m'))
                self.assertLess(len(re.sub(r'\033\[[0-9;]+m','',text)),96)

    def test_story_and_files_are_independent(self):
        with tempfile.TemporaryDirectory() as root,contextlib.redirect_stdout(Terminal()) as out, \
                patch('factorio_runner.autonomy.stream.terminal_color',return_value=(True,None)):
            log=RunLog(root)
            events=[
                dict(event='skill_started',name='gather',objective='Gathering copper ore for lab crafting'),
                dict(event='model_request',request_id='private-id',endpoint='http://internal'),
                dict(event='action_started',operation='mine',target='copper-ore',node=2,count=10),
                dict(event='action_acknowledged',result={'status':'running'}),
                dict(event='node_completed',index=2),
                dict(event='skill_completed',name='gather',inventory_delta={'copper-ore':10,'coal':-2})]
            try:
                for e in events:log.emit(dict(e,world_id='hidden-id'))
            finally:log.close()
            stream=out.getvalue()
            self.assertEqual(len(stream.splitlines()),3)
            self.assertIn('Mining 10 x copper ore',stream)
            self.assertIn('+10 copper ore',stream)
            self.assertNotRegex(stream,'coal|private-id|hidden-id|internal|THINKING')
            folder=Path(root)/'runtime'
            for filename in ('player.log','player.jsonl'):
                data=(folder/filename).read_text(encoding='utf-8')
                self.assertEqual(len(data.splitlines()),len(events))
                self.assertIn('private-id',data)
                self.assertNotIn('\033',data)

    def test_redirect_verbose_and_machine_output(self):
        for options in ({},{'verbose':True},{'json_console':True}):
            with self.subTest(options=options),tempfile.TemporaryDirectory() as root,contextlib.redirect_stdout(io.StringIO()) as out:
                log=RunLog(root,**options)
                try:log.emit({'event':'model_response','request_id':'r123'})
                finally:log.close()
                value=out.getvalue()
                self.assertNotIn('\033',value)
                if 'json_console' in options:self.assertEqual(json.loads(value)['request_id'],'r123')
                elif 'verbose' in options:self.assertIn('MODEL RESPONSE | request_id=r123',value)
                else:self.assertEqual(value,'')

    def test_no_color_and_plain_terminals(self):
        self.assertFalse(terminal_color(Terminal(),True)[0])
        for env in ({'NO_COLOR':'1'},{'TERM':'dumb'}):
            with patch.dict(os.environ,env):self.assertFalse(terminal_color(Terminal(),False)[0])

    def test_very_long_text_is_one_line_at_narrow_width(self):
        with patch.dict(os.environ,COLUMNS='52'):
            output=Console(no_color=True).render({'event':'skill_blocked',
                'reason':'__factorio-runner__/control.lua:634: No manual crafter.\r\n\033[0m'+'x'*800},'[22:10:00]')
            self.assertLess(len(output),52)
            self.assertIn('BLOCKED | No manual crafter.',output)
            self.assertNotRegex(output,'[\033\r\n]')
            self.assertTrue(output.endswith('...'))
            self.assertEqual(clip('鉄'*20,9),'鉄鉄鉄...')

    def test_no_false_success_for_in_progress_or_unconfirmed_work(self):
        self.assertIsNone(describe({'event':'action_acknowledged','result':{'status':'running'}}))
        self.assertEqual(describe({'event':'trigger_uncredited','technology':'automation-science-pack'})[0],BAD)
        self.assertEqual(describe({'event':'skill_awaiting_load'})[0],BUSY)
        self.assertEqual(describe({'event':'planning_retry','reason':'Invalid proposal'})[0],BUSY)

    def test_repeat_pause_has_heartbeat_and_no_private_ids(self):
        console=Console(no_color=True)
        e=dict(event='status',mode='paused',pause_reason='Inspect action '+'a'*32+'-1')
        self.assertNotIn('a'*32,console.render(dict(e,time=10),'[11:00:00]'))
        self.assertIsNone(console.render(dict(e,time=20),'[11:00:10]'))
        self.assertIn('PAUSED',console.render(dict(e,time=40),'[11:00:30]'))

    def test_normal_stream_messages_wrap_in_terminal(self):
        objective='Supplying the lab with ten automation science packs to start research'
        with patch.dict(os.environ,COLUMNS='55'):
            output=Console(no_color=True).render(dict(event='skill_started',name='supply',objective=objective),'[12:00:00]')
        self.assertIn(objective, output)

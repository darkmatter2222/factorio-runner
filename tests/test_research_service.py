"""Replay a previously working plant during a live research interruption."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factorio_runner.autonomy.controller import Controller
from factorio_runner.autonomy.prerequisites import next_step
from factorio_runner.autonomy import runtime
from test_autonomy import Game
from test_prerequisites import InspectionLoop, recipe

PACK = 'automation-science-pack'
PLANT = dict(status='verified', lab=42, boiler=39, generator=40, pump=38)


class ResearchGame(Game):
    def __init__(self):
        super().__init__()
        self.inventory = Counter({'coal': 12, PACK: 10})
        self.current = 'logistics'
        self.progress = 0.8
        self.unlocked = set()
        self.fuel = {}
        self.packs = {PACK: 4}
        self.grid = True
        self.calls = []
        self.techs = [
            dict(name='rocket-silo', prerequisites=['logistics','steel-processing']),
            dict(name='steel-processing', count=50),
            dict(name='logistics', count=20),
        ]

    def request(self, op, args=None, identity=None):
        args = args or {}
        if op == 'observe':
            result = super().request(op,args,identity)
            result.update(research=self.current,research_progress=self.progress)
            return result
        if op == 'technology':
            return [dict(t,enabled=True,researched=t['name'] in self.unlocked,
                         research_mode='science',ingredients=[dict(name=PACK,amount=1)])
                    for t in self.techs if t['name']==args.get('name',t['name'])]
        if op == 'recipes':
            return [recipe(PACK,{'iron-gear-wheel':1,'copper-plate':1})]
        if op == 'entity' and args.get('unit_number')==39:
            return dict(name='boiler',position={'x':58,'y':-25.5},force='player',unit_number=39,status_name='working' if self.fuel else 'no_fuel',
                        inventories=[dict(name='fuel',items=deepcopy(self.fuel))])
        if op == 'entity' and args.get('unit_number')==42:
            on = self.grid and bool(self.fuel)
            return dict(name='lab',position={'x':54.5,'y':-21.5},force='player',unit_number=42,electric_network_id=1,
                        energy=1000 if on else 0,status_name='working' if on else 'no_power',
                        inventories=[dict(name='lab_input',items=deepcopy(self.packs))])
        if op == 'resources':
            return {'resources':{'coal':{'nearest':[dict(name='coal',amount=100,position={'x':2,'y':1})]}}}
        if op == 'transfer':
            dest = self.fuel if args['unit_number']==39 else self.packs
            n = args['count']
            assert self.inventory[args['item']]>=n
            self.inventory[args['item']]-=n
            dest[args['item']]=dest.get(args['item'],0)+n
            self.calls.append((op,deepcopy(args),identity))
            return {'moved':n}
        if op == 'research':
            assert self.current is None, 'duplicate engine submission'
            self.current=args['technology']
        return super().request(op,args,identity)


class ResearchService(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.game=ResearchGame()
        self.c=Controller(self.game,self.root)
        self.c.state['steam_plant']=PLANT.copy()
        self.events=[]
        self.c.emit_callback=self.events.append

    def run_cycles(self, cycles):
        with patch.object(runtime,'PlannerWorker',InspectionLoop):
            runtime.loop(self.c,None,'[rocket-prerequisites]',{**runtime.DEFAULTS,'tick_seconds':0},
                         self.root,max_cycles=cycles)

    def mutations(self, op):
        return [args for name,args,_ in self.game.calls if name==op]

    def test_live_log_recovery_to_monitor_and_completion(self):
        self.run_cycles(10)
        self.assertEqual(self.mutations('transfer'),[dict(unit_number=39,inventory='fuel',item='coal',
                                                        count=12,direction='insert')])
        self.assertEqual(self.game.packs,{PACK:4})
        self.assertEqual(self.game.inventory[PACK],10)
        self.assertEqual(self.c.state['active']['name'],'research')
        self.assertEqual(self.c.state['active']['nodes'],[])
        self.assertFalse(self.mutations('research'))
        self.assertFalse(any(e['event']=='model_decision' for e in self.events))
        self.c=Controller(self.game,self.root)
        self.game.unlocked.add('logistics')
        self.game.current='steel-processing'
        self.game.progress=0
        self.c.tick()
        self.assertEqual(self.c.state['history'][-1]['status'],'completed')
        self.assertEqual(next_step(self.c)['step']['arguments']['item'],PACK)
        self.assertFalse(self.c.state['paused'])

    def test_no_coal_and_no_power_never_selects_science(self):
        self.game.inventory['coal']=0
        self.c.tick()
        task=next_step(self.c)
        self.assertEqual(task['step']['name'],'gather')
        self.assertEqual(task['step']['arguments']['resource'],'coal')
        self.assertTrue(task['automatic'])

    def test_fueled_but_disconnected_does_not_keep_feeding_boiler(self):
        self.game.fuel['coal']=3
        self.game.grid=False
        self.game.current=None
        self.c.tick()
        self.assertEqual(next_step(self.c)['mode'],'power diagnosis')
        with self.assertRaisesRegex(ValueError,'unpowered'):
            self.c.submit('research',dict(technology='logistics'),'Start logistics')
        self.assertFalse(self.mutations('research'))

    def test_queue_guard_checks_before_dispatch_and_prevents_bypass(self):
        self.game.fuel['coal']=3
        with self.assertRaisesRegex(ValueError,'Another technology'):
            self.c.submit('research',dict(technology='steel-processing'),'Queue steel')
        with self.assertRaises(ValueError):
            self.c.submit('work_order',dict(actions=[dict(operation='research',arguments={'technology':'logistics'})],
                          checks=[dict(kind='technology',name='logistics')]),'Bypass')
        self.game.current=None
        self.c.tick()
        self.c.submit('research',dict(technology='logistics'),'Start logistics')
        self.game.current='logistics'
        self.c.tick()
        self.assertFalse(self.mutations('research'))
        self.assertFalse(self.c.state['paused'])

    def test_outage_during_research_yields_without_failure_or_requeue(self):
        self.game.fuel['coal']=1
        self.game.current=None
        self.c.tick()
        self.c.submit('research',dict(technology='logistics'),'Start logistics')
        self.c.tick()
        self.game.fuel.clear()
        for _ in range(7):
            self.c.tick()
        self.assertEqual(self.c.state['history'][-1]['status'],'deferred')
        self.assertFalse(self.c.state.get('failures'))
        self.run_cycles(10)
        self.assertEqual(len(self.mutations('research')),1)
        self.assertEqual(len(self.mutations('transfer')),1)
        self.assertFalse(self.c.state['paused'])

    def test_active_display_uses_live_research_progress(self):
        from factorio_runner.autonomy.stream import describe
        self.game.fuel['coal']=3
        self.run_cycles(2)
        event=next(e for e in self.events if e['event']=='status')
        self.assertIn('80.0%',describe(event)[2])
        self.assertIn('Logistics',describe(event)[2])

    def test_legacy_failure_limit_does_not_prevent_watching(self):
        self.game.fuel['coal']=3
        self.c.submit('research',dict(technology='logistics'),'Monitor')
        sig=self.c.state['active']['signature']
        self.c.finish('deferred')
        self.c.state['failures']={sig:2}
        self.run_cycles(4)
        self.assertEqual(self.c.state['active']['nodes'],[])
        self.assertFalse(self.mutations('research'))

    def test_active_science_only_requests_remainder_and_no_empty_lab_start(self):
        self.game.fuel['coal']=2
        self.game.packs[PACK]=1
        self.assertEqual(next_step(self.c)['step']['arguments']['count'],3)
        self.game.packs.clear()
        self.game.current=None
        self.c.tick()
        with self.assertRaisesRegex(ValueError,'Supply'):
            self.c.submit('research',dict(technology='logistics'),'No inputs')
        self.assertFalse(self.mutations('research'))

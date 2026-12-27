"""Exercise the production loop with a planner that does nothing except inspect."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factorio_runner.autonomy import runtime
from factorio_runner.autonomy.controller import Controller
from factorio_runner.autonomy.prerequisites import next_step
from test_autonomy import Game


def recipe(name, inputs, amount=1, category='crafting'):
    return {'name': name, 'enabled': True, 'categories': [category],
            'ingredients': [{'name': k, 'amount': v} for k, v in inputs.items()],
            'products': [{'name': name, 'amount': amount, 'independent_probability': 1}]}


class Factory(Game):
    def __init__(self):
        super().__init__()
        self.inventory = Counter({'iron-plate': 9, 'coal': 9, 'lab': 1, 'copper-ore': 9, 'copper-cable': 14})
        self.entities[21] = {'unit_number': 21, 'name': 'stone-furnace', 'type': 'furnace',
            'status_name': 'no_ingredients', 'position': {'x': -62, 'y': -3}, 'force': 'player',
            'inventories': [{'name': 'fuel', 'items': {'coal': 4}},
                            {'name': 'crafter_input', 'items': {}}, {'name': 'crafter_output', 'items': {}}]}
        self.tech = [{'name': 'rocket-silo', 'enabled': True, 'researched': False,
                      'prerequisites': ['automation-science-pack']},
                     {'name': 'automation-science-pack', 'enabled': True, 'researched': False,
                      'prerequisites': {}, 'research_mode': 'trigger',
                      'trigger': {'type': 'craft-item', 'item': {'name': 'lab'}, 'count': 1}}]
        self.recipes = [recipe('lab', {'iron-gear-wheel': 10, 'electronic-circuit': 10, 'transport-belt': 4}),
                        recipe('electronic-circuit', {'iron-plate': 1, 'copper-cable': 3}),
                        recipe('transport-belt', {'iron-plate': 1, 'iron-gear-wheel': 1}, 2),
                        recipe('iron-gear-wheel', {'iron-plate': 2}), recipe('copper-cable', {'copper-plate': 1}, 2),
                        recipe('iron-plate', {'iron-ore': 1}, 1, 'smelting'),
                        recipe('copper-plate', {'copper-ore': 1}, 1, 'smelting')]
        self.credit = True

    def request(self, op, args=None, identity=None):
        args = args or {}
        if op == 'technology':
            return deepcopy(self.tech)
        if op == 'recipes':
            return [r for r in self.recipes if r['name'] == args.get('name', args.get('product', r['name']))]
        if op == 'resources':
            item = args['name']
            return {'resources': {item: {'nearest': [{'name': item, 'amount': 20, 'position': {'x': -60.5, 'y': -3.5}}]}}}
        if op == 'craft':
            r = self.request('recipes', {'name': args['recipe']})[0]
            for i in r['ingredients']:
                self.inventory[i['name']] -= i['amount'] * args['count']
                assert self.inventory[i['name']] >= 0
            self.inventory[r['name']] += args['count'] * r['products'][0]['amount']
            if r['name'] == 'lab' and self.credit:
                next(t for t in self.tech if t['name'] == 'automation-science-pack')['researched'] = True
            self.calls.append((op, args, identity))
            return {'queued': args['count']}
        if op == 'observe':
            fuel, source, output = [i['items'] for i in self.entities[21]['inventories']]
            if source.get('copper-ore') and fuel.get('coal'):
                source['copper-ore'] -= 1
                output['copper-plate'] = output.get('copper-plate', 0) + 1
            obs = super().request(op, args, identity)
            if not any(source.values()):
                self.entities[21]['status_name'] = 'no_ingredients'
            else:
                self.entities[21]['status_name'] = 'working'
            obs['diagnostics'] = {'blockers': [deepcopy(self.entities[21])]}
            return obs
        return super().request(op, args, identity)


class InspectionLoop:
    def __init__(self, model):
        self.busy = False
        self.result = None

    def request(self, goal, context, token):
        self.started = runtime.time.monotonic()
        self.busy = True
        self.result = (token, ({'kind': 'inspect', 'name': 'recipes',
                               'arguments': {'name': 'science-pack-1'}, 'public_status': ''}, {}), None)

    def poll(self):
        result = self.result
        self.result = None
        self.busy = False
        return result


def run_loop(c, cycles=240, goal='[rocket-prerequisites]'):
    with patch.object(runtime, 'PlannerWorker', InspectionLoop):
        runtime.loop(c, None, goal, {**runtime.DEFAULTS, 'tick_seconds': 0}, c.root, max_cycles=cycles)


class PrerequisiteTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.game = Factory()
        self.events = []
        self.c = Controller(self.game, Path(tmp.name), self.events.append)

    def test_inspect_only_model_still_gathers_smelts_and_crafts_lab(self):
        run_loop(self.c, goal=Path('goal.md').read_text())
        self.assertTrue(self.game.tech[1]['researched'])
        self.assertEqual(self.game.inventory['lab'], 2)
        self.assertTrue(any(e['event'] == 'trigger_verified' for e in self.events))
        self.assertFalse(any(e['event'] == 'skill_blocked' for e in self.events))
        self.assertEqual({r['name'] for r in self.c.state['history']}, {'craft','smelt','gather'})
        first = next(i for i, e in enumerate(self.events) if e['event']=='action_started')
        self.assertEqual(sum(e['event']=='model_decision' for e in self.events[:first]), 2)
        actions = [i for op, _, i in self.game.calls if op in ('mine','craft','transfer','approach')]
        self.assertEqual(len(actions), len(set(actions)))

    def test_failed_credit_does_not_repeat_lab_even_after_restart(self):
        self.game.credit = False
        run_loop(self.c)
        again = Controller(self.game, self.c.root)
        run_loop(again, 12)
        self.assertEqual(self.game.inventory['lab'], 2)
        self.assertFalse(again.state['trigger_attempts']['automation-science-pack']['credited'])
        with self.assertRaisesRegex(ValueError, 'Trigger craft already'):
            again.submit('craft', {'recipe': 'lab', 'count': 1}, 'Duplicate')

    def test_custom_goal_and_pause_do_not_authorize_new_steps(self):
        run_loop(self.c, 6, 'Observe only')
        self.c.pause()
        run_loop(self.c, 8)
        self.assertFalse(self.c.state['history'])
        self.assertFalse(self.c.state['active'])
        self.assertFalse(any(op in ('craft','mine','transfer','approach') for op, _, _ in self.game.calls))

    def test_only_live_compatible_furnaces_are_used(self):
        self.game.entities[21]['inventories'][2]['items'] = {'copper-plate': 4}
        self.assertNotIn('step', next_step(self.c))
        self.game.entities[21]['inventories'][2]['items'] = {'iron-plate': 4}
        self.assertEqual(next_step(self.c)['step']['name'], 'collect')
        self.game.entities[21]['force'] = 'enemy'
        self.assertNotIn('step', next_step(self.c))

    def test_trigger_cannot_be_queued_as_normal_research(self):
        self.game.tech = self.game.tech[1:]
        with self.assertRaisesRegex(ValueError, 'Trigger cannot be queued'):
            self.c.submit('research', {'technology': 'automation-science-pack'}, 'Research red packs')
        self.assertFalse(self.c.state['paused'])
        self.assertFalse(any(op == 'research' for op, _, _ in self.game.calls))

    def test_protected_furnace_never_becomes_a_candidate(self):
        self.c.observation['modules'] = {'line': {'entities': [21]}}
        self.assertNotIn('step', next_step(self.c))

    def test_verified_unlock_moves_to_science_prerequisites(self):
        self.game.tech[1]['researched'] = True
        self.game.tech[0].update(research_mode='science', ingredients=[{'name':'automation-science-pack','amount':1}], count=10)
        self.game.recipes.append(recipe('automation-science-pack', {'iron-gear-wheel': 1, 'copper-plate': 1}))
        step = next_step(self.c)
        self.assertEqual(step['target'], 'automation-science-pack')
        self.assertEqual(step['mode'], 'science')
        self.assertEqual(step['step']['name'], 'gather')

    def test_uncredited_lab_moves_to_power_preparation(self):
        self.c.state['trigger_attempts'] = {'automation-science-pack': {'item':'lab', 'recipe':'lab', 'credited':None}}
        self.c.observation['diagnostics']['blockers'].append({'type':'lab','status':'no_power'})
        self.game.recipes.append(recipe('pipe', {'iron-plate': 1}))
        step = next_step(self.c)
        self.assertEqual(step['target'], 'pipe')
        self.assertEqual(step['step']['arguments'], {'recipe': 'pipe', 'count': 6})
        self.assertTrue(any(e['event']=='trigger_uncredited' for e in self.events))

    def test_qwen_can_choose_a_different_valid_skill(self):
        class Choice(InspectionLoop):
            def request(self, goal, context, token):
                super().request(goal, context, token)
                self.result = (token, ({'kind':'skill', 'name':'navigate',
                    'arguments':{'position':{'x':12,'y':0}}, 'public_status':'Walk to site'}, {}), None)
        with patch.object(runtime, 'PlannerWorker', Choice):
            runtime.loop(self.c, None, '[rocket-prerequisites]', {**runtime.DEFAULTS, 'tick_seconds':0},
                         self.c.root, max_cycles=6)
        self.assertEqual(self.game.position, {'x':12,'y':0})
        self.assertFalse(any(e['event']=='prerequisite_started' for e in self.events))

    def test_legacy_uncredited_trigger_one_associated_attempt_even_after_restart(self):
        self.c.state['trigger_attempts']={'automation-science-pack':{'item':'lab','recipe':'lab','credited':False}}
        self.game.credit=False
        original=self.game.request
        def request(op,args=None,identity=None):
            result=original(op,args,identity)
            if op=='observe':result['trigger_craft_available']=True
            return result
        self.game.request=request
        run_loop(self.c)
        again=Controller(self.game,self.c.root)
        run_loop(again,20)
        crafts=[args for op,args,_ in self.game.calls if op=='craft' and 'trigger_technology' in args]
        self.assertEqual(crafts,[{'recipe':'lab','count':1,'trigger_technology':'automation-science-pack'}])
        record=again.state['trigger_attempts']['automation-science-pack']
        self.assertEqual(record['method'],'associated')
        self.assertFalse(record['credited'])
        self.game.tech[1]['researched']=True
        next_step(again)
        self.assertTrue(record['credited'])

    def test_malformed_replies_cannot_starve_independent_prerequisites(self):
        class Invalid(InspectionLoop):
            def request(self,goal,context,token):
                super().request(goal,context,token)
                self.result=(token,None,{'validation_errors':['bad arguments']})
        with patch.object(runtime,'PlannerWorker',Invalid),patch.object(runtime.time,'monotonic',side_effect=range(0,500000,10)):
            runtime.loop(self.c,None,'[rocket-prerequisites]',{**runtime.DEFAULTS,'tick_seconds':0},self.c.root,max_cycles=260)
        self.assertFalse(self.c.state['paused'])
        self.assertTrue(self.game.tech[1]['researched'])
        self.assertFalse(any(e['event']=='model_decision' for e in self.events))

    def test_duplicate_live_reads_require_execution_even_without_suggestions(self):
        contexts=[]
        class Repeater(InspectionLoop):
            def request(self,goal,context,token):
                super().request(goal,context,token)
                contexts.append(context)
                self.result=(token,({'kind':'inspect','name':'technology','arguments':{},'public_status':''},{}),None)
        self.game.tech[1]['researched']=True
        with patch.object(runtime,'PlannerWorker',Repeater):
            runtime.loop(self.c,None,'[rocket-prerequisites]',{**runtime.DEFAULTS,'tick_seconds':0},self.c.root,max_cycles=8)
        self.assertEqual(sum(e['event']=='inspection_completed' for e in self.events),2)
        self.assertTrue(contexts[-1]['planning']['require_skill'])
        self.assertEqual(contexts[-1]['planning']['suggested_skills'],[])
        self.assertFalse(self.c.state['active'])

    def test_only_corroborated_preconditions_allow_replanning(self):
        from factorio_runner.rcon import BridgeRejected
        for confirmed in (True,False):
            game=Factory()
            original=game.request
            def request(op,args=None,identity=None):
                if op=='craft':
                    if confirmed:game.receipts[identity]={'status':'failed','error_code':'precondition','outcome':'not_started'}
                    raise BridgeRejected('recipe changed','precondition','not_started')
                return original(op,args,identity)
            game.request=request
            with TemporaryDirectory() as root:
                c=Controller(game,Path(root))
                c.submit('craft',{'recipe':'iron-gear-wheel','count':1},'Check')
                c.tick()
                self.assertFalse(c.state['paused'])
                self.assertEqual(c.recovering(),not confirmed)
                for _ in range(4):c.tick()
                self.assertEqual(bool(c.state.get('uncertain')),not confirmed)
                self.assertEqual(c.state['history'][-1]['status'],'blocked')

    def test_finished_steam_kit_surveys_once_across_restart_without_building(self):
        self.c.state['trigger_attempts']={'automation-science-pack':{'item':'lab','recipe':'lab','credited':False,'method':'associated'}}
        self.game.inventory.update({'offshore-pump':1,'boiler':1,'steam-engine':1,'small-electric-pole':4,'pipe':6})
        original=self.game.request
        def request(op,args=None,identity=None):
            if op=='build_sites':
                self.assertTrue(args['survey'])
                return {'sites':[{'stand':{'x':34,'y':3},'position':{'x':34.5,'y':3.5},'direction':4}]}
            result=original(op,args,identity)
            if op=='observe':
                result['shore_survey']=True
                result['diagnostics']['blockers'].append({'type':'lab','status':'no_power'})
            return result
        self.game.request=request
        run_loop(self.c,32)
        again=Controller(self.game,self.c.root)
        plan=next_step(again)
        self.assertNotIn('step',plan)
        self.assertEqual(plan['surveyed_pump_site']['direction'],4)
        self.assertEqual(self.game.position,{'x':34,'y':3})
        self.assertEqual([h['name'] for h in again.state['history']],['navigate'])
        self.assertFalse(any(op=='build' for op,_,_ in self.game.calls))

    def test_work_order_cannot_replay_uncredited_trigger(self):
        self.c.state['trigger_attempts']={'red':{'item':'lab','recipe':'lab','credited':False}}
        with self.assertRaisesRegex(ValueError,'controller-verified'):
            self.c.submit('work_order',{'actions':[{'operation':'craft','arguments':{'recipe':'lab','count':1}}],
                                        'checks':[{'kind':'inventory','item':'lab','minimum':1}]},'Duplicate')

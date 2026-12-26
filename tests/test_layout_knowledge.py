import copy
import json
import unittest
from factorio_runner.autonomy.layout import validate_layout,fluid_route
from factorio_runner.autonomy.knowledge import technology_frontier,read_playbook
from factorio_runner.autonomy.runtime import bounded


def port(x,y,d,fluid=None,flow='input-output',box=1):
    return {'box':box,'position':{'x':x,'y':y},'direction':d,'filter':fluid,'flow':flow,
            'categories':['default'],'connection_type':'normal'}


def node(ref,name,typ,x,y,ports=(),electric=False):
    return {'ref':ref,'name':name,'type':typ,'position':{'x':x,'y':y},'bounds':[x-.4,y-.4,x+.4,y+.4],
            'can_place':True,'ports':list(ports),'electric':electric}


def steam_cell():
    # Port coordinates are fixture input from a hypothetical live projection,
    # not a claim these centers form a vanilla blueprint.
    return [node('pump','offshore-pump','offshore-pump',-2,0,[port(-2,0,4,'water','output')]),
            node('boiler','boiler','boiler',0,0,[port(-1,0,12,'water'),port(0,-1,0,'steam','output',2)]),
            node('engine','steam-engine','generator',0,-4,[port(0,-2,8,'steam')],True),
            {**node('pole','small-electric-pole','electric-pole',2,-3),'supply':3,'wire':7.5},
            node('load','lab','lab',4,-3,[],True)]


class LayoutTests(unittest.TestCase):
    def test_compatible_complete_steam_layout(self):
        self.assertTrue(validate_layout(steam_cell(),power=True)['predicted_only'])
    def test_water_steam_mix_misalignment_and_wrong_direction_rejected(self):
        for mutation in ('filter','position','direction'):
            nodes=steam_cell();p=nodes[2]['ports'][0]
            if mutation=='filter':p['filter']='water'
            elif mutation=='position':p['position']['x']+=1
            else:p['direction']=4
            with self.assertRaisesRegex(ValueError,'steam path'):validate_layout(nodes,power=True)
    def test_unconnected_water_and_power_rejected_before_build(self):
        for which in ('water','power'):
            nodes=steam_cell()
            if which=='water':nodes[0]['ports'][0]['direction']=0
            else:nodes[4]['position']['x']=50
            with self.assertRaisesRegex(ValueError,which):validate_layout(nodes,power=True)
    def test_no_engine_only_success_and_no_overlapping_cells(self):
        with self.assertRaisesRegex(ValueError,'electrical load'):validate_layout(steam_cell()[:3],power=True)
        nodes=steam_cell();nodes[1]['bounds']=nodes[0]['bounds']
        with self.assertRaisesRegex(ValueError,'collision'):validate_layout(nodes)
    def test_fluidboxes_are_not_bridged_inside_boiler(self):
        nodes=steam_cell()
        self.assertFalse(fluid_route(nodes,nodes[0],nodes[2],'water'))
    def test_nonstandard_connection_never_assumed(self):
        nodes=steam_cell();nodes[2]['ports'][0]['connection_type']='underground'
        with self.assertRaisesRegex(ValueError,'steam path'):validate_layout(nodes,power=True)
    def test_world_placement_rejection_propagates(self):
        nodes=steam_cell();nodes[0]['can_place']=False
        with self.assertRaisesRegex(ValueError,'placement blocked'):validate_layout(nodes,power=True)


class KnowledgeTests(unittest.TestCase):
    def test_frontier_tracks_live_triggers_prerequisites_and_disabled_research(self):
        techs=[{'name':'start','enabled':True,'researched':True},
               {'name':'oil','enabled':True,'prerequisites':['start'],'research_mode':'trigger','trigger':{'type':'mine-entity','entity':'crude-oil'}},
               {'name':'rocket-silo','enabled':True,'prerequisites':['oil']},
               {'name':'unrelated','enabled':True}]
        result=technology_frontier(techs)
        self.assertEqual([t['name'] for t in result['ready']],['oil'])
        self.assertEqual(result['ready'][0]['research_mode'],'trigger')
        self.assertFalse(result['target_researched'])
        techs[1]['enabled']=False
        self.assertEqual(technology_frontier(techs)['ready'],[])
    def test_missing_and_cyclic_technology_data_not_guessed(self):
        self.assertEqual(technology_frontier([])['missing_definitions'],['rocket-silo'])
        with self.assertRaisesRegex(ValueError,'Cycle'):
            technology_frontier([{'name':'rocket-silo','prerequisites':['rocket-silo']}])
    def test_playbook_path_is_not_arbitrary_file_read(self):
        with self.assertRaises(ValueError):read_playbook('.', '../../.env')
    def test_serialized_context_has_real_total_bound(self):
        for value in ({str(i):'\\\"\n😀'*1000 for i in range(100)},list(range(10000)),{'giant':{'nested':['x'*10000]}}):
            result=bounded(value,500)
            self.assertLessEqual(len(json.dumps(result)),500)
            self.assertTrue(result.get('_truncated',result.get('truncated')))

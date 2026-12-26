import unittest
from factorio_runner.factory_plan import material_plan,inventory_counts

def recipe(name,inputs,outputs,enabled=True):
    return {'name':name,'enabled':enabled,'categories':['crafting'],'ingredients':[{'name':k,'amount':v} for k,v in inputs.items()], 'products':[{'name':k,'amount':v} for k,v in outputs.items()]}
class PlanTests(unittest.TestCase):
    def test_shared_dependency_and_reservations(self):
        recipes=[recipe('gear',{'iron':2},{'gear':1}),recipe('machine',{'gear':2,'iron':3},{'machine':1})]
        p=material_plan('machine',1,recipes,{'iron':5},reservations={'iron':1})
        self.assertEqual(p['shortages'],{'iron':3})
        self.assertEqual([s['recipe'] for s in p['steps']],['gear','machine'])
    def test_duplicate_inventory_quality(self):
        self.assertEqual(inventory_counts([{'name':'iron','count':2},{'name':'iron','count':3},{'name':'iron','count':8,'quality':'rare'}])['iron'],5)
    def test_locked_recipe_reports_unlock(self):
        p=material_plan('gear',1,[recipe('gear',{'iron':2},{'gear':1},False)],{},[{'name':'tech','effects':[{'type':'unlock-recipe','recipe':'gear'}]}])
        self.assertEqual(p['blocked'][0]['unlock_technologies'],['tech'])
    def test_cycle_rejected(self):
        with self.assertRaisesRegex(ValueError,'Cyclic'):material_plan('a',1,[recipe('a',{'b':1},{'a':1}),recipe('b',{'a':1},{'b':1})],{})
    def test_ambiguous_recipe_is_not_guessed(self):
        p=material_plan('a',1,[recipe('a',{'b':1},{'a':1}),recipe('alt',{'c':1},{'a':1})],{})
        self.assertEqual(p['blocked'][0]['reason'],'ambiguous_recipe')

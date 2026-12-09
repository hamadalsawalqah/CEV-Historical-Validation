import unittest,json,pathlib,hashlib
from Historical_Campaign import plan,environment_recipes,ROOT
class RecipeTests(unittest.TestCase):
    def test_full_denominator(self):
        p=plan();r=environment_recipes(p);self.assertEqual(len(r),25);self.assertEqual(sum(x['prior_case'] is not None for x in r.values()),17);self.assertEqual(2*len(p['profiles'])*p['repetitions']*len(r),600)
    def test_no_previous_case_reused(self):
        p=plan();r=environment_recipes(p);self.assertFalse(set(r)&{x['prior_case'] for x in r.values()})
    def test_recipe_tamper_rejected(self):
        from unittest.mock import patch
        import Historical_Campaign as m
        real=m.digest
        with patch.object(m,'digest',side_effect=lambda x:'0'*64 if pathlib.Path(x).name=='Environment_Recipes.json' else real(x)):
            with self.assertRaises(AssertionError):environment_recipes(plan())
    def test_constraint_excludes_subject(self):
        for x in environment_recipes(plan()).values():
            self.assertTrue(all(s.split('==')[0].lower().replace('_','-') not in {x['project'].lower().replace('_','-'),'pip','setuptools','wheel'} for s in x['constraints']))

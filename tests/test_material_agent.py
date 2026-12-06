"""Claude's material plan (app/material_agent.py): only shelf names, numbers in range, a safe fallback."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app'))
import material_agent as ma  # noqa: E402

SHELF = {'smart_materials': ['Gold Armor', ma.NACI], 'smart_masks': ['Dirt Cavities', 'Edges Strong']}
PARAMS = {'oxide_amount': (0.45, 'x'), 'oxide_color': ([0.2, 0.2, 0.2], 'y')}


class PlanTests(unittest.TestCase):
    def test_smart_only_from_the_shelf(self):
        self.assertEqual(ma.clean({'engine': 'smart', 'smart_material': 'Gold Armor'}, SHELF, PARAMS)['smart_material'], 'Gold Armor')
        p = ma.clean({'engine': 'smart', 'smart_material': 'Unobtainium'}, SHELF, PARAMS)
        self.assertEqual((p['engine'], p['smart_material']), ('smart', ma.NACI))
        self.assertTrue(p['dropped'])

    def test_layers_are_cleaned(self):
        p = ma.clean({'engine': 'layers', 'layers': [
            {'name': 'Gold coat!', 'color': [1.2, 0.8, -1], 'metallic': 1, 'roughness': 0.3, 'opacity': 0.4},
            {'name': 'Detail', 'color': 'basecolor', 'opacity': 0.7},
            {'name': 'Grime', 'color': [0.1, 0.08, 0.05], 'mask': {'smart_mask': 'Dirt Cavities', 'invert': False}},
            {'name': 'Bad', 'color': [0.5, 0.5, 0.5], 'mask': {'smart_mask': 'Nope'}},
            {'name': 'Armor', 'smart_material': 'Gold Armor', 'opacity': 0.5},
            {'name': 'Ghost', 'smart_material': 'Ghost Metal'}] + [{'name': 'x%d' % i} for i in range(10)]}, SHELF, PARAMS)
        L = p['layers']
        self.assertEqual(p['engine'], 'layers')
        self.assertEqual(L[0]['name'], 'Gold_coat_')
        self.assertEqual(L[0]['color'], [1.0, 0.8, 0.0])
        self.assertEqual(L[1]['color'], 'basecolor')
        self.assertEqual(L[2]['mask'], {'smart_mask': 'Dirt Cavities', 'invert': False})
        self.assertIsNone(L[3]['mask'])                                  # unknown mask: the layer stays, the mask goes
        self.assertEqual(L[4]['smart_material'], 'Gold Armor')
        self.assertFalse(any(x.get('smart_material') == 'Ghost Metal' for x in L))
        self.assertLessEqual(len(L), ma.MAX_LAYERS)
        self.assertEqual(len(p['dropped']), 2)

    def test_designer_values_only_known_keys(self):
        p = ma.clean({'engine': 'designer', 'designer_params': {'oxide_amount': 3, 'oxide_color': [0.1, 0.2, 0.3], 'evil': 1}}, SHELF, PARAMS)
        self.assertEqual(p['designer_params'], {'oxide_amount': 1.0, 'oxide_color': [0.1, 0.2, 0.3]})

    def test_garbage_falls_back_to_the_house_look(self):
        for bad in ({}, {'engine': 'layers', 'layers': []}, {'engine': 'paint it'}):
            self.assertEqual(ma.clean(bad, SHELF, PARAMS)['smart_material'], ma.NACI)

    def test_no_picture_means_no_claude_call(self):
        with mock.patch.object(ma, 'find_claude', lambda: 'claude'), mock.patch.object(ma.subprocess, 'Popen') as po:
            p = ma.decide([], '.', 'nowhere', 'nowhere', PARAMS)
        po.assert_not_called()
        self.assertEqual(p['smart_material'], ma.NACI)

    def test_the_prompt_names_the_shelf_and_the_house_look(self):
        t = ma.prompt(['C:/run/input/a.png'], SHELF, PARAMS)
        for s in ('Gold Armor', 'Dirt Cavities', ma.NACI, 'oxide_amount', 'C:/run/input/a.png'):
            self.assertIn(s, t)


if __name__ == '__main__':
    unittest.main()

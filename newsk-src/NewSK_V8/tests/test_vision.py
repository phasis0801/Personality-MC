import unittest
from pathlib import Path
import cv2
import numpy as np
from newsk.vision import Detector, frame_distance
from newsk import vision_core as v
from newsk.planner import Planner
from newsk.types import Action, Wait

FIXTURES = Path(__file__).parent / 'fixtures'
CASES = {
 '20261124-150237': 'sweep_blocked', '20261124-150237-1': 'sweep_confirm',
 '20261124-150240': 'sweep_reward', '20261124-155015': 'shop', '20261124-154834': 'shop',
 '20261124-153538': 'shop', '20261124-153646': 'hero_overflow',
 '20261124-153703': 'summon_result', '20261124-153745': 'hero',
 '20261124-153755': 'multi', '20261124-153815': 'fusion',
 '20261124-153831': 'strength', '20261124-153846': 'strength',
 '20261124-153852': 'strength_confirm', '20261124-153906': 'strength_result',
 '20261124-153942': 'fusion', '20261124-153956': 'fusion_confirm',
 '20261124-154006': 'fusion_open_all', '20261124-154031': 'fusion_result',
 '20261124-154037': 'hero', '20261124-154055': 'home',
 '20261124-154102': 'purchase_first', '20261124-154512': 'equipment_full',
 '20261124-154538': 'equipment', '20261124-154549': 'sale',
 '20261124-154553': 'sale_confirm', '20261124-154603': 'sale_done',
 '20261124-155046': 'sale', '20261124-160823': 'purchase_repeat',
 '20261124-161413': 'strength_shortage', '20261124-161836': 'fusion_no_heroes',
 '20261124-162709': 'summon_skip', '20261125-011239': 'sale',
 '20261125-011700': 'shop', 'registration_candidates': 'registration_candidates',
 'empty_slots': 'account', 'confirmation': 'registration_confirm',
 'filled_no_badge': 'account', 'filled_with_badge': 'account',
}

def read(name):
    return cv2.imdecode(np.fromfile(FIXTURES / (name + '.png'), np.uint8), 1)

class RealScreensTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.observations = {name: Detector().observe(read(name)) for name in CASES}

    def test_registration_persistent_badge_is_filled_not_empty(self):
        o = self.observations['filled_with_badge']
        self.assertEqual((o.facts['row'], o.facts['column'], o.facts['selected_slot']), (1, 0, 1))
        self.assertTrue(o.facts['filled_1'])
        self.assertNotIn(1, o.facts['empty_slots'])
        p = Planner('register'); p.ctx.update(row=1, column=0, grid=[797,245], slot=1)
        self.assertIsInstance(p.plan(o), Wait)
        self.assertEqual(p.ctx['grid'], [])
        self.assertIn([797,245], p.ctx['visited'])

    def test_registration_positive_receipt_matches_persistent_badge(self):
        p = Planner('register'); p.ctx.update(row=1,column=0,grid=[797,245],slot=1,armed='registration')
        a = p.plan(self.observations['confirmation'])
        self.assertTrue(a.expected[0].matches(self.observations['filled_with_badge']))
        self.assertFalse(a.expected[0].matches(self.observations['filled_no_badge']))
        self.assertEqual(a.kind, 'commit'); self.assertEqual(a.confirmations, 2)

    def test_strength_ready_is_not_empty(self):
        self.assertEqual(self.observations['20261124-153831'].facts['status'], 'empty')
        self.assertEqual(self.observations['20261124-153846'].facts['status'], 'ready')
        self.assertTrue(self.observations['20261124-153846'].facts['four_star'])

    def test_sale_types_and_selection(self):
        for name, category, selection in [('20261124-154549',3,'selected'),
            ('20261124-155046',1,'empty'), ('20261125-011239',0,'selected')]:
            with self.subTest(name=name):
                self.assertEqual(self.observations[name].facts['category'],category)
                self.assertEqual(self.observations[name].facts['selection'],selection)

    def test_dim_background_not_recognized_as_active_shop(self):
        self.assertFalse(v.seen(read('20261124-154102'), 'shop'))
        self.assertTrue(v.seen(read('20261124-153538'), 'shop'))

    def test_empty_and_noise_do_not_authorize_actions(self):
        rng = np.random.default_rng(42)
        for image in [np.zeros((720,1280,3),np.uint8), rng.integers(0,256,(720,1280,3),dtype=np.uint8)]:
            o=Detector().observe(image)
            self.assertEqual(o.state,'unknown')
            for mode in ('hero','soul','exclusive','accessory','gear','gem','register','sweep'):
                self.assertIsInstance(Planner(mode).plan(o),Wait)

    def test_frame_distance_rejects_stale_ai_screen(self):
        self.assertEqual(frame_distance(None,None),255)
        self.assertEqual(frame_distance(read('empty_slots'),read('empty_slots')),0)
        self.assertGreater(frame_distance(read('empty_slots'),read('confirmation')),2)

for name, state in CASES.items():
    def test(self, name=name, state=state):
        self.assertEqual(self.observations[name].state,state)
    setattr(RealScreensTests,'test_screen_'+name.replace('-','_'),test)

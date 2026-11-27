import unittest
from pathlib import Path
import cv2
from newsk.vision import Detector
from newsk.planner import Planner
from newsk.types import Observation, Wait, MODES
import test_engine as base

class Regression8110(unittest.TestCase):
    def harness(self, mode):
        h=base.EngineTests();h.setUp();h.p=Planner(mode);h.e=h.make_engine();return h

    def test_live_diagnostic_images(self):
        d=Detector();root=Path(__file__).parent/'fixtures'
        for image,mode,state in [('warning_8110','hero','strength_high_grade_warning'),('connecting_8110','hero','network_connecting'),('sweep_return_8110','sweep','sweep_start')]:
            self.assertEqual(d.observe(cv2.imread(str(root/(image+'.png'))),mode).state,state)

    def test_sweep_old_pending_return_does_not_count_or_repeat(self):
        h=self.harness('sweep');h.p.ctx['sweeps']=21
        h.step('sweep_confirm');self.assertEqual(h.transport.taps,[(760,620)])
        h.e=h.make_engine();h.e.restore()
        h.step('sweep_start',31);self.assertIsNotNone(h.e.pending)
        h.step('sweep_start',1);self.assertIsNone(h.e.pending)
        self.assertEqual(h.p.ctx['sweeps'],21);self.assertEqual(h.p.ctx['sweeps_unverified'],1)
        self.assertEqual(h.transport.taps,[(760,620)])
        h.step('sweep_start');self.assertEqual(h.transport.taps[-1],(1060,648))

    def test_warning_pauses_without_approval(self):
        h=self.harness('hero');h.p.ctx['phase']='strength'
        h.step('strength',status='ready',four_star=True,five_star_material=False)
        self.assertEqual(h.transport.taps,[(1040,646)])
        h.step('strength_high_grade_warning')
        self.assertTrue(h.stop.is_set());self.assertIsNone(h.e.pending)
        self.assertEqual(h.transport.taps,[(1040,646)])

    def test_network_bound_preserves_intent(self):
        h=self.harness('hero');h.step('purchase_repeat');before=h.e.pending['action'].copy()
        for _ in range(3):
            h.step('network_error',30);h.step('network_connecting',1)
        h.step('network_error',30)
        self.assertTrue(h.stop.is_set());self.assertEqual(h.e.pending['action'],before)
        self.assertEqual(h.transport.taps,[(760,621)]+[(760,562)]*3)

    def test_network_overlay_no_click_and_time_limit(self):
        h=self.harness('hero');h.step('summon_result');before=h.e.pending['action'].copy()
        h.step('network_connecting',1);h.step('network_connecting',91)
        self.assertTrue(h.stop.is_set());self.assertEqual(h.e.pending['action'],before)
        self.assertEqual(h.transport.taps,[(150,672)])

    def test_simple_repeat_name_coords_and_inventory_stop(self):
        self.assertIn('단순 소환 반복',MODES['soul'])
        h=self.harness('soul');h.step('summon_result');h.step('purchase_repeat');h.step('purchase_repeat')
        h.step('summon_result');h.step('summon_result');self.assertEqual(h.transport.taps,[(150,672),(760,621),(150,672)])
        h.step('hero_overflow');h.step('hero_overflow');self.assertTrue(h.stop.is_set());self.assertEqual(len(h.transport.taps),3)
        self.assertIsInstance(Planner('soul').plan(Observation('shop')),Wait)

if __name__=='__main__':unittest.main()

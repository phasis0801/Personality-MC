import unittest
from pathlib import Path
import cv2
import numpy as np
from newsk.planner import Planner
from newsk.types import Observation, Wait, MODES
from newsk.vision import Detector
from newsk.vision_core import T, soul_first_purchase
import test_engine as base

FIX=Path(__file__).parent/'fixtures'

class SoulAutoTests(unittest.TestCase):
    def harness(self):
        h=base.EngineTests();h.setUp();h.p=Planner('soul_auto');h.e=h.make_engine();return h

    def test_menu_and_actual_shop_offer(self):
        self.assertTrue(MODES['soul_auto'].startswith('12.'))
        img=cv2.imread(str(FIX/'20261124-153538.png'))
        o=Detector().observe(img,'soul_auto')
        self.assertEqual(o.state,'shop')
        self.assertTrue(o.facts['offer_soul_auto'])
        self.assertEqual(Planner('soul_auto').plan(o).xy,(830,535))
        img[500:532,786:952]=0
        o=Detector().observe(img,'soul_auto')
        self.assertIsInstance(Planner('soul_auto').plan(o),Wait)

    def test_first_purchase_title_and_button(self):
        im=np.zeros((720,1280,3),np.uint8)
        title=cv2.resize(T['soul_purchase'],(205,32),interpolation=cv2.INTER_AREA)
        im[545:577,400:605]=title
        b=T['purchase_button'];hh,ww=b.shape[:2]
        im[636:636+hh,666:666+ww]=b
        self.assertTrue(soul_first_purchase(im))
        self.assertFalse(soul_first_purchase(cv2.imread(str(FIX/'20261124-154102.png'))))
        o=Detector().observe(im,'soul_auto')
        self.assertEqual(o.state,'purchase_first')
        self.assertTrue(o.facts['soul_purchase'])

    def test_complete_home_to_repeat(self):
        h=self.harness()
        h.step('home');h.step('shop',tab=2);h.step('shop',tab=2)
        h.step('shop',tab=0,offer_soul_auto=True);h.step('shop',tab=0,offer_soul_auto=True)
        h.step('purchase_first',soul_purchase=True);h.step('purchase_first',soul_purchase=True)
        h.step('summon_result',soul_result=True);h.step('summon_result',soul_result=True)
        h.step('purchase_repeat',soul_purchase=True);h.step('purchase_repeat',soul_purchase=True)
        self.assertEqual(h.transport.taps,[(504,644),(744,111),(830,535),(785,666),(150,672),(760,621)])
        self.assertEqual(h.e.summon_stats.snapshot()['total'],1)

    def test_wrong_product_never_purchased(self):
        p=Planner('soul_auto')
        for state in ('purchase_first','purchase_repeat'):
            a=p.plan(Observation(state,{'soul_purchase':False}))
            self.assertNotEqual(a.kind,'commit')
        self.assertNotEqual(p.plan(Observation('summon_result',{'soul_result':False})).xy,(150,672))

    def test_relaunch_after_unconfirmed_purchase(self):
        h=self.harness()
        h.step('purchase_repeat',soul_purchase=True)
        h.step('app_launcher',1,launch_xy=[1079,172]);h.step('app_launcher',1,launch_xy=[1079,172])
        h.step('game_title');h.step('game_title')
        h.step('home');h.step('home')
        self.assertEqual(h.p.ctx['soul_unverified'],1)
        self.assertEqual(h.e.summon_stats.snapshot()['total'],0)
        self.assertEqual(h.transport.taps.count((760,621)),1)
        self.assertEqual(h.transport.taps[-1],(504,644))
        self.assertNotEqual(h.e.pending['action']['kind'],'commit')

    def test_mode_two_stays_result_only(self):
        self.assertIsInstance(Planner('soul').plan(Observation('home')),Wait)

    def test_pending_buy_does_not_resend_on_same_screen(self):
        h=self.harness()
        h.step('purchase_repeat',soul_purchase=True)
        for _ in range(3):h.step('purchase_repeat',31,soul_purchase=True)
        self.assertEqual(h.transport.taps,[(760,621)])

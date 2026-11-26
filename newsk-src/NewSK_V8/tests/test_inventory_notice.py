import copy
from pathlib import Path
import unittest
import cv2
from newsk.vision import Detector
from newsk.types import Action,Observation,C,A
from newsk.planner import Planner
import test_engine as base

FIX=Path(__file__).parent/'fixtures'
class FullNotice(unittest.TestCase):
    def test_supplied_screen_is_hero_shortage_not_equipment(self):
        image=cv2.imread(str(FIX/'hero_inventory_full_first.png'))
        obs=Detector().observe(image,'hero')
        self.assertEqual(obs.state,'hero_inventory_full')
        p=Planner('hero');action=p.plan(obs)
        self.assertEqual(action.xy,(640,533));self.assertEqual(action.kind,'navigation')
        self.assertEqual(p.ctx['phase'],'strength')
        p.completed(action,Observation('purchase_first'))
        cancel=p.plan(Observation('purchase_first'))
        self.assertEqual(cancel.xy,(500,666));self.assertEqual(cancel.kind,'navigation')
        self.assertEqual(p.plan(Observation('shop')).xy,(1184,40))
        self.assertEqual(p.plan(Observation('home')).xy,(55,643))
    def test_original_equipment_and_overflow_still_distinct(self):
        for name,state in [('20261124-154512','equipment_full'),('20261124-153646','hero_overflow')]:
            self.assertEqual(Detector().observe(cv2.imread(str(FIX/(name+'.png')))).state,state)
    def test_new_notice_is_a_rejected_purchase_receipt(self):
        p=Planner('hero');a=p.plan(Observation('purchase_first'))
        self.assertTrue(any(c.matches(Observation('hero_inventory_full')) for c in a.expected))
    def test_all_action_timing_including_animation_starts(self):
        for kind in ('navigation','coordinate','commit'):
            for old in (0,.02,.1,.2,.4,2.6,3.5,4):
                a=A('action',100,100,Observation('home'),kind=kind,delay=old)
                self.assertEqual(a.delay,.7 if kind=='commit' else .5)
        self.assertEqual(A('retry',1,1,Observation('unknown'),data={'server_response':True}).delay,.7)

class NoticeEngine(unittest.TestCase):
    setUp=base.EngineTests.setUp
    make_engine=base.EngineTests.make_engine
    step=base.EngineTests.step
    def test_old_pending_purchase_resumes_from_real_rejection(self):
        self.step('purchase_first')
        # Previous releases do not list the newly recognized modal in expected states.
        self.e.pending['action']['expected']=[C('summon_result').__dict__]
        self.cp.save(self.p.ctx,self.e.pending)
        self.e=self.make_engine();self.e.restore()
        self.step('hero_inventory_full');self.assertIsNone(self.e.pending)
        self.step('hero_inventory_full');self.assertEqual(self.transport.taps[-1],(640,533))
        self.step('purchase_first');self.step('purchase_first')
        self.assertEqual(self.transport.taps[-1],(500,666))
        self.assertEqual(self.transport.taps.count((785,666)),1)
    def test_other_pending_transaction_not_cleared_by_hero_notice(self):
        a=A('sale',760,643,Observation('sale_confirm'),C('sale_done'),kind='commit',event='sale_committed')
        self.e._send(a,Observation('sale_confirm'))
        self.step('hero_inventory_full',31)
        self.assertIsNotNone(self.e.pending);self.assertEqual(len(self.transport.taps),1)
    def test_sleep_begins_after_adb_returns(self):
        def slow_tap(*xy):
            self.transport.taps.append(xy);self.clock.advance(.8)
        self.transport.tap=slow_tap
        self.step('summon_result')
        self.assertEqual(self.e.pending['_sent'],self.clock())
        self.clock.advance(.2)
        self.transport.obs=Observation('purchase_repeat')
        self.assertAlmostEqual(self.e.step(),.2)  # sleep is chunked, still no second input
        self.assertEqual(len(self.transport.taps),1)
        self.clock.advance(.3);self.e.step();self.assertIsNone(self.e.pending)
    def test_every_summon_uses_separate_clicks_despite_saved_fast_flag(self):
        for mode in ('hero','soul','exclusive','accessory','gear','gem'):
            self.setUp();self.p=Planner(mode,fast=True);self.e=self.make_engine()
            self.assertEqual(self.step('summon_result'),.5)
            self.assertEqual(self.transport.taps,[(150,672)])
            self.step('purchase_repeat')
            self.assertEqual(self.step('purchase_repeat'),.7)
            self.assertEqual(self.transport.taps,[(150,672),(760,621)])

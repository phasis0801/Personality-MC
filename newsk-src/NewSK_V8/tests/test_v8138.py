import unittest
import numpy as np
from newsk.summon_slots import ONE,ZERO,OTHER,threshold,parse_slots
from newsk.planner import Planner
from newsk.types import Observation,Wait
import test_engine as base

MODES=('hero','soul','exclusive','accessory','gear','gem','soul_auto')

class SlotGuardTests(unittest.TestCase):
    def obs(self,mode,state,slot=None):
        facts={'soul_result':True} if state=='summon_result' and mode=='soul_auto' else {}
        if state=='purchase_repeat':
            facts['slot_guard']=True
            if mode=='soul_auto':facts['soul_purchase']=True
        if slot is not None:facts['slot_state']=slot
        return Observation(state,facts)

    def test_boundary_10_11_12(self):
        self.assertEqual(threshold([ONE[0],ZERO[0]]),'low')
        self.assertEqual(threshold([ONE[1],ONE[0]]),'low')
        self.assertEqual(threshold([ONE[0],OTHER[0]]),'high')
        self.assertEqual(threshold([OTHER[1],ZERO[0]]),'high')
        self.assertEqual(threshold([OTHER[0]]),'low')
        self.assertEqual(parse_slots(np.zeros((720,1280,3),np.uint8)),'unknown')

    def test_low_never_repeats_all_modes(self):
        for mode in MODES:
            p=Planner(mode)
            a=p.plan(self.obs(mode,'summon_result','low'))
            if mode in ('soul','soul_auto'):
                self.assertIsInstance(a,Wait);self.assertTrue(a.completed)
            else:
                self.assertEqual(a.xy,(1130,665))
                self.assertEqual(p.ctx['phase'],'strength' if mode=='hero' else 'sell')

    def test_high_then_purchase_no_added_delay_all_modes(self):
        for mode in MODES:
            p=Planner(mode)
            a=p.plan(self.obs(mode,'summon_result','high'))
            self.assertEqual(a.xy,(150,672))
            self.assertEqual(a.max_attempts,1)
            self.assertEqual(a.delay,.05)
            b=p.plan(self.obs(mode,'purchase_repeat'))
            self.assertEqual(b.kind,'commit')
            self.assertEqual(b.delay,.05)
            self.assertEqual(b.xy,(760,621))
            self.assertNotIn('slot_clearance_v8138',p.ctx)

    def test_unknown_never_buys_and_orphan_dialog_cancels(self):
        for mode in MODES:
            p=Planner(mode)
            a=p.plan(self.obs(mode,'summon_result','unknown'))
            self.assertIsInstance(a,Wait);self.assertTrue(a.protected)
            b=p.plan(self.obs(mode,'purchase_repeat'))
            self.assertEqual(b.event,'slot_dialog_cancel')
            self.assertEqual(b.max_attempts,1)

    def test_mail_notice_only_for_soul_result(self):
        p=Planner('soul_auto')
        self.assertEqual(p.plan(self.obs('soul_auto','summon_result','mail')).event,'repeat_opened')
        self.assertEqual(p.plan(self.obs('soul_auto','purchase_repeat')).kind,'commit')

    def test_first_shop_offer_can_open_purchase_dialog(self):
        p=Planner('accessory')
        p.plan(Observation('shop',dict(tab=1,offer_accessory=True)))
        self.assertEqual(p.plan(self.obs('accessory','purchase_repeat')).kind,'commit')

    def test_old_pending_repeat_low_never_sends_another_repeat(self):
        h=base.EngineTests();h.setUp();h.p=Planner('accessory');h.e=h.make_engine()
        h.step('summon_result',slot_state='high',result_token='old')
        h.step('summon_result',.5,slot_state='low',result_token='old')
        self.assertIsNone(h.e.pending)
        self.assertEqual(h.transport.taps,[(150,672)])
        h.step('summon_result',.1,slot_state='low',result_token='old')
        self.assertEqual(h.transport.taps,[(150,672),(1130,665)])

import unittest
from newsk.planner import Planner
from newsk.types import Observation
import test_engine as base

MODES=('hero','soul','exclusive','accessory','gear','gem')

class FastRepeatTests(unittest.TestCase):
    def harness(self,mode):
        h=base.EngineTests();h.setUp();h.p=Planner(mode);h.e=h.make_engine();return h

    def test_all_six_modes_wait_only_for_local_dialog_then_purchase(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                h=self.harness(mode)
                self.assertEqual(h.step('summon_result'),.05)
                self.assertEqual(h.transport.taps,[(150,672)])
                self.assertAlmostEqual(h.step('purchase_repeat',.02),.03)
                self.assertEqual(h.transport.taps,[(150,672)])
                self.assertEqual(h.step('purchase_repeat',.04),0)
                self.assertEqual(h.step('purchase_repeat',0),.05)
                self.assertEqual(h.transport.taps,[(150,672),(760,621)])
                self.assertEqual(h.cp.data['pending']['action']['kind'],'commit')
                self.assertEqual(h.step('summon_result',.1),0)
                self.assertIsNone(h.e.pending)
                self.assertEqual(len(h.transport.taps),2)

    def test_slow_dialog_not_blindly_purchased(self):
        h=self.harness('hero');h.step('summon_result')
        for _ in range(8):
            self.assertEqual(h.step('summon_result',.1),.05)
        self.assertEqual(h.transport.taps,[(150,672)])
        h.step('purchase_repeat',.1)
        h.step(advance=0)
        self.assertEqual(h.transport.taps,[(150,672),(760,621)])

    def test_purchase_pending_never_repeated(self):
        h=self.harness('gem')
        h.step('summon_result');h.step('purchase_repeat',.1);h.step(advance=0)
        for _ in range(3):h.step('purchase_repeat',31)
        self.assertEqual(h.transport.taps,[(150,672),(760,621)])

    def test_overflow_does_not_trigger_purchase(self):
        h=self.harness('hero');h.step('summon_result')
        h.step('hero_inventory_full',.1)
        h.step('hero_inventory_full',.1)
        self.assertNotIn((760,621),h.transport.taps)

    def test_restored_repeat_inherits_new_pacing(self):
        h=self.harness('hero');h.step('summon_result')
        h.cp.data['pending']['action']['delay']=.5
        h.e=h.make_engine();h.e.restore()
        self.assertEqual(h.e.pending['action']['delay'],.05)
        h.step('purchase_repeat',.1)
        h.step(advance=0)
        self.assertEqual(h.transport.taps,[(150,672),(760,621)])

    def test_first_purchase_and_other_inputs_keep_old_delays(self):
        p=Planner('hero')
        self.assertEqual(p.plan(Observation('purchase_first')).delay,.05)
        self.assertEqual(Planner('hero').plan(Observation('home')).delay,.5)

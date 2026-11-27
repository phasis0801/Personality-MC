import unittest
from newsk.planner import Planner
from newsk.types import Observation
from newsk.summon_stats import SummonStats
import test_engine as base


class AdaptiveSummonTests(unittest.TestCase):
    def harness(self,mode='hero'):
        h=base.EngineTests();h.setUp();h.p=Planner(mode);h.e=h.make_engine();return h

    def test_result_before_old_fixed_delay_all_modes(self):
        for mode in ('hero','soul','exclusive','accessory','gear','gem'):
            h=self.harness(mode)
            self.assertEqual(h.step('purchase_repeat'),.05)
            self.assertEqual(h.step('purchase_repeat',.1),.05)
            self.assertEqual(len(h.transport.taps),1)
            self.assertEqual(h.step('summon_result',.1),0)
            self.assertEqual(h.e.summon_stats.snapshot()['total'],1)
            h.step(advance=0)
            self.assertEqual(h.transport.taps,[(760,621),(150,672)])

    def test_skip_receipt_only_counts_final_result(self):
        h=self.harness()
        h.step('purchase_repeat');h.step('summon_skip',.1)
        self.assertEqual(h.e.summon_stats.snapshot()['total'],0)
        self.assertEqual(h.step('summon_skip',0),.05)
        self.assertEqual(h.transport.taps[-1],(1232,49))
        h.step('summon_result',.1)
        self.assertEqual(h.e.summon_stats.snapshot()['total'],1)
        h.step('summon_result',.1)
        self.assertEqual(h.e.summon_stats.snapshot()['total'],1)

    def test_skip_without_purchase_and_rejected_purchase_not_counted(self):
        h=self.harness()
        h.step('summon_skip');h.step('summon_result',.1)
        self.assertEqual(h.e.summon_stats.snapshot()['total'],0)
        h=self.harness()
        h.step('purchase_repeat');h.step('hero_inventory_full',.1)
        self.assertEqual(h.e.summon_stats.snapshot()['total'],0)

    def test_skip_checkpoint_restore_receipt(self):
        h=self.harness()
        h.step('purchase_repeat');h.step('summon_skip',.1)
        h.e=h.make_engine();h.e.restore()
        h.step('summon_skip');h.step('summon_result',.1)
        self.assertEqual(h.e.summon_stats.snapshot()['total'],1)

    def test_delayed_purchase_remains_protected(self):
        h=self.harness()
        h.step('purchase_repeat')
        for _ in range(8):h.step('purchase_repeat',.1)
        h.step('purchase_repeat',31)
        self.assertEqual(h.transport.taps,[(760,621)])
        self.assertEqual(h.e.summon_stats.snapshot()['total'],0)

    def test_rate_and_ruby_estimate(self):
        clock=base.Clock()
        s=SummonStats(clock,250)
        for _ in range(10):
            clock.advance(3);s.record()
        r=s.snapshot()
        self.assertEqual(r['rate'],20)
        self.assertEqual(r['hourly'],300000)
        self.assertEqual(r['spent'],2500)
        clock.advance(60)
        self.assertEqual(s.snapshot()['rate'],0)
        self.assertEqual(s.snapshot()['total'],10)
        s.stop();clock.advance(100)
        self.assertEqual(s.snapshot()['total'],10)

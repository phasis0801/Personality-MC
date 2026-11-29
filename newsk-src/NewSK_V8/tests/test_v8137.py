"""Regression for two V8.1.36 accessory diagnostics."""
import unittest
from newsk.planner import Planner
from newsk.types import Observation
import test_engine as base

class AccessoryOverflowTests(unittest.TestCase):
    def harness(self,mode):
        h=base.EngineTests();h.setUp();h.p=Planner(mode);h.e=h.make_engine();return h

    def test_shared_overflow_cancel_and_sales_route_all_equipment_modes(self):
        for mode in ('accessory','exclusive','gear','gem'):
            with self.subTest(mode=mode):
                h=self.harness(mode)
                h.p.ctx.update(phase='summon',accessory_stage=1,sale_batches=7)
                h.step('purchase_repeat')
                h.step('hero_overflow',.5)
                self.assertIsNone(h.e.pending)
                self.assertEqual(h.e.summon_stats.snapshot()['total'],0)
                h.step('hero_overflow')
                self.assertEqual(h.transport.taps,[(760,621),(520,562)])
                self.assertEqual(h.p.ctx['phase'],'sell')
                self.assertEqual(h.p.ctx['accessory_stage'],0)
                self.assertEqual(h.p.ctx['sale_batches'],0)
                h.step('summon_result')
                h.step('summon_result')
                self.assertEqual(h.transport.taps[-1],(1130,665))
                h.step('shop',tab=1)
                h.step('shop',tab=1)
                self.assertEqual(h.transport.taps[-1],(1184,40))
                h.step('home')
                h.step('home')
                self.assertEqual(h.transport.taps[-1],(55,643))
                h.step('hero')
                h.step('hero')
                self.assertEqual(h.transport.taps[-1],(740,662))
                h.step('equipment',sell_button=True)
                h.step('equipment',sell_button=True)
                self.assertEqual(h.transport.taps[-1],(974,154))

    def test_overflow_direct_from_repeat_and_preserve_hero_behavior(self):
        p=Planner('accessory')
        a=p.plan(Observation('hero_overflow'))
        self.assertEqual(a.xy,(520,562));self.assertEqual(p.ctx['phase'],'sell')
        self.assertEqual(a.kind,'navigation')
        p=Planner('hero')
        self.assertEqual(p.plan(Observation('hero_overflow')).xy,(520,562))
        self.assertEqual(p.ctx['phase'],'strength')

    def test_fast_repeat_retry_for_unchanged_result_only(self):
        for mode in ('hero','soul','exclusive','accessory','gear','gem','soul_auto'):
            with self.subTest(mode=mode):
                h=self.harness(mode)
                f={'result_token':'same'}
                if mode=='soul_auto':f['soul_result']=True
                h.step('summon_result',**f)
                h.step('summon_result',.2,**f)
                self.assertEqual(h.transport.taps,[(150,672)])
                h.step('summon_result',.3,**f)
                self.assertEqual(h.transport.taps,[(150,672),(150,672)])
                h.step('summon_result',.6,**f)
                self.assertEqual(len(h.transport.taps),2)
                purchase={'soul_purchase':True} if mode=='soul_auto' else {}
                h.step('purchase_repeat',.1,**purchase)
                h.step('purchase_repeat',.1,**purchase)
                self.assertEqual(h.transport.taps[-1],(760,621))
                for _ in range(3):h.step('purchase_repeat',.6,**purchase)
                self.assertEqual(h.transport.taps.count((760,621)),1)

    def test_changed_or_unidentified_result_not_fast_retried(self):
        for token in ('different',''):
            h=self.harness('accessory')
            h.step('summon_result',result_token='old')
            h.step('summon_result',.3,result_token=token)
            h.step('summon_result',.3,result_token=token)
            self.assertEqual(h.transport.taps,[(150,672)])

    def test_purchase_dialog_first_try_never_double_clicked(self):
        h=self.harness('accessory')
        h.step('summon_result',result_token='same')
        h.step('purchase_repeat',.5)
        h.step('purchase_repeat',.1)
        self.assertEqual(h.transport.taps,[(150,672),(760,621)])

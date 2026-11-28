"""Regression for six 06:30–06:32 V8.1.34 hero diagnostics."""
import unittest
from newsk.planner import Planner
from newsk.types import Observation,A,C,Wait
from newsk import workflows
import test_engine as base

SHOP=dict(tab=0,offer_hero=True,offer_exclusive=True,offer_accessory=False,offer_gear=False,offer_gem=False)

class ReturnRecoveryTests(unittest.TestCase):
    def harness(self,mode='hero'):
        h=base.EngineTests();h.setUp();h.p=Planner(mode);h.e=h.make_engine();return h

    def old_commit(self,h,event,source,expected,**ctx):
        h.p.ctx.update(ctx)
        o=Observation(source)
        a=A('old '+event,761,625,o,C(expected),kind='commit',event=event,timeout=30)
        h.e._send(a,o)
        h.e=h.make_engine();h.e.restore()
        return a

    def test_actual_hero_checkpoint_shop_recovers_without_replaying_strength(self):
        h=self.harness()
        h.p.ctx.update(phase='strength',armed='strength',inputs=214,skipped_summons=1,strength_five_v8127=True)
        h.step('strength_confirm')
        h.e=h.make_engine();h.e.restore()
        h.step('shop',80,**SHOP)
        self.assertEqual(h.transport.taps,[(761,625)])
        h.step('shop',1,**SHOP)
        self.assertIsNone(h.e.pending)
        self.assertEqual(h.p.ctx['unverified_return_count'],1)
        self.assertEqual(h.p.ctx['phase'],'strength')
        self.assertEqual(h.p.ctx['armed'],'')
        self.assertEqual(h.p.ctx['registered'],0)
        self.assertEqual(h.e.summon_stats.snapshot()['total'],0)
        h.step('shop',1,**SHOP)
        self.assertIn('home',h.e.pending['action']['expected'][0]['states'])
        self.assertEqual(h.transport.taps.count((761,625)),1)
        self.assertEqual(h.p.ctx['unverified_return_count'],1)
        h.step('home')
        h.step('home')
        self.assertEqual(h.transport.taps[-1],(55,643))

    def test_transient_or_unknown_never_reconciles(self):
        h=self.harness();self.old_commit(h,'strength_committed','strength_confirm','strength_result',phase='strength')
        h.step('shop',31,**SHOP);h.step('unknown',1)
        h.step('shop',1,**SHOP);h.step('unknown',1)
        self.assertIsNotNone(h.e.pending)
        for _ in range(3):h.step('strength_confirm',31)
        self.assertEqual(h.transport.taps,[(761,625)])

    def test_before_timeout_or_unrecognized_shop_never_reconciles(self):
        h=self.harness();self.old_commit(h,'strength_committed','strength_confirm','strength_result',phase='strength')
        h.step('shop',1,**SHOP);h.step('shop',1,**SHOP)
        self.assertIsNotNone(h.e.pending)
        h.step('shop',40,tab=-1);h.step('shop',1,tab=-1)
        self.assertIsNotNone(h.e.pending)

    def test_sale_and_fusion_preserve_management_phase(self):
        for mode,event,src,expected,phase in (
            ('hero','fusion_committed','fusion_confirm','fusion_result','fusion'),
            *[(m,'sale_committed','sale_confirm','sale_done','sell') for m in ('exclusive','accessory','gear','gem')]):
            h=self.harness(mode)
            self.old_commit(h,event,src,expected,phase=phase,armed=phase,sale_batches=4)
            h.step('home',40);h.step('home')
            self.assertIsNone(h.e.pending)
            self.assertEqual(h.p.ctx['phase'],phase)
            self.assertEqual(h.p.ctx['sale_batches'],4)
            h.step('home')
            self.assertEqual(h.transport.taps[-1],(55,643))

    def test_purchase_and_sweep_do_not_count_unknown_success(self):
        for mode,event,src,expected in (
            ('hero','summon_bought','purchase_repeat','summon_result'),
            ('soul','summon_bought','purchase_repeat','summon_result'),
            ('sweep','sweep_committed','sweep_confirm','sweep_reward')):
            h=self.harness(mode)
            self.old_commit(h,event,src,expected,phase='summon',sweeps=7)
            h.step('home',40);h.step('home')
            self.assertIsNone(h.e.pending)
            self.assertEqual(h.p.ctx['sweeps'],7)
            self.assertEqual(h.e.summon_stats.snapshot()['total'],0)
            if mode in ('soul','sweep'):
                h.step('home');self.assertEqual(len(h.transport.taps),1)

    def test_registration_keeps_counts_and_holds_uncertain_gem(self):
        h=self.harness('register')
        self.old_commit(h,'registration_committed','registration_confirm','account',registered=8,row=2,column=3,grid=[100,200],slot=1,visited=[[1,2]])
        h.step('home',40);h.step('home')
        self.assertIsNone(h.e.pending)
        self.assertEqual((h.p.ctx['row'],h.p.ctx['column'],h.p.ctx['registered']),(2,3,8))
        self.assertEqual(h.p.ctx['grid'],[])
        h=self.harness('gem_register')
        self.old_commit(h,'gem_registered','registration_confirm','account',registered=8,row=2,column=3,gem_cell={'id':'cell','xy':[100,200]},gem_end_v816=True,gem_list_down_v815=True,gem_select_v817=True,scroll_scope_v8124=True,scroll_probe_upgrade_v8126=True)
        h.step('home',40);h.step('home')
        self.assertIsNone(h.e.pending)
        self.assertEqual(h.p.ctx['gem_unverified']['2:3'],['cell'])
        self.assertEqual(h.p.ctx['registered'],8)

    def test_gem_awaken_rechecks_only_lost_active_group(self):
        h=self.harness('gem_awaken');workflows.init(h.p.ctx)
        flags={k:True for k in ('bottom_rule_v819','awaken_scroll_v816','awaken_bounce_v8120','awaken_text_v8121','awaken_gap_v8122','awaken_once_v8123','scroll_probe_upgrade_v8126','awaken_short_gap_v8125')}
        self.old_commit(h,'gem_awakened','gem_awakening','gem_awaken_result',**flags,awaken_active_tab=3,awaken_bottom_tabs=[2,3],awaken_done_tabs=[2],gem_counts={'red':4,'blue':0,'green':0},gem_target={'type':'red'})
        h.step('shop',40,**SHOP);h.step('shop',1,**SHOP)
        self.assertIsNone(h.e.pending)
        self.assertEqual(h.p.ctx['awaken_bottom_tabs'],[2])
        self.assertEqual(h.p.ctx['awaken_done_tabs'],[2])
        self.assertEqual(h.p.ctx['gem_counts']['red'],4)
        self.assertFalse(isinstance(h.p.plan(Observation('shop',SHOP)),Wait))

    def test_breakthrough_holds_uncertain_grid_without_counting_upgrade(self):
        h=self.harness('breakthrough');workflows.init(h.p.ctx)
        self.old_commit(h,'transcended','transcend','account',row=1,column=2,grid=[100,200],slot=1,upgraded=5,upgrade_stage='transcend_ready',scroll_scope_v8124=True,scroll_probe_upgrade_v8126=True)
        h.step('home',40);h.step('home')
        self.assertIsNone(h.e.pending)
        self.assertIn([100,200],h.p.ctx['visited'])
        self.assertEqual(h.p.ctx['upgrade_stage'],'scan')
        self.assertEqual(h.p.ctx['upgraded'],5)

    def test_soul_auto_existing_relaunch_rule_unchanged(self):
        h=self.harness('soul_auto')
        h.step('purchase_repeat',soul_purchase=True)
        h.step('shop',40,tab=0,offer_soul_auto=True)
        h.step('shop',40,tab=0,offer_soul_auto=True)
        self.assertIsNotNone(h.e.pending)
        self.assertNotIn('unverified_return_count',h.p.ctx)

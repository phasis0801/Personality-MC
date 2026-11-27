"""Mode 9 direction, latency, checkpoint migration and transaction safety."""
import unittest
from newsk import workflows
from newsk.planner import Planner
from newsk.types import Observation, Action
import test_engine as base


def account(**overrides):
    facts=dict(row=0,column=0,gem_tab=True,grouped=False,cells=[],list_token='page1',selected_flat=[],occupied_action=False)
    facts.update(overrides)
    return Observation('account',facts,'test')


class GemSpeedTests(unittest.TestCase):
    def test_visible_before_any_scroll(self):
        p=Planner('gem_register')
        a=p.plan(account(cells=[dict(id='target',red=True,xy=[396,265])]))
        self.assertEqual(a.xy,(396,265));self.assertNotIn('gesture',a.data);self.assertEqual(a.delay,.25)
        self.assertFalse(p.ctx['reset_scroll'])

    def test_every_scan_drag_reveals_lower_entries(self):
        p=Planner('gem_register')
        for i in range(5):
            o=account(list_token=str(i));a=p.plan(o)
            self.assertEqual(a.event,'account_scroll');self.assertLess(a.data['end'][1],a.xy[1])
            self.assertEqual(a.data['duration'],300);self.assertEqual(a.delay,.25)
            p.completed(a,account(list_token=str(i+1)))
        self.assertEqual(p.ctx['bottom_hits'],0)

    def test_two_stalls_switch_tab_without_reversal(self):
        p=Planner('gem_register');o=account()
        for _ in range(2):
            a=p.plan(o);self.assertLess(a.data['end'][1],a.xy[1]);p.completed(a,o)
        self.assertFalse(hasattr(p.plan(o),'xy'));self.assertEqual(p.ctx['column'],1)
        a=p.plan(o);self.assertEqual(a.event,'reset_page');p.completed(a,account(column=1))
        a=p.plan(account(column=1));self.assertLess(a.data['end'][1],a.xy[1]);self.assertFalse(p.ctx['reset_scroll'])

    def test_engine_pacing_and_early_uncertain_result(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register');h.e=h.make_engine()
        h.step('account',**account(cells=[dict(id='target',red=True,xy=[396,265])]).facts)
        self.assertEqual(h.e.pending['action']['delay'],.25)
        h.p.ctx.update(armed='registration');h.e.pending=None;h.e._ready_obs=None
        h.step('registration_confirm');self.assertEqual(h.e.pending['action']['delay'],.7)
        n=len(h.transport.taps)
        returned=account(list_token='other').facts
        h.step('account',2.1,**returned);self.assertIsNotNone(h.e.pending)
        h.step('account',.1,**returned);self.assertIsNone(h.e.pending)
        self.assertEqual(h.p.ctx['registered'],0);self.assertEqual(h.p.ctx['gem_unverified'],{'0:0':['target']})
        self.assertEqual(len(h.transport.taps),n);self.assertFalse(h.p.ctx['reset_scroll'])

    def test_expected_receipt_still_counts_only_after_two_frames(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register');h.e=h.make_engine()
        h.p.ctx.update(armed='registration',gem_cell={'id':'target','xy':[396,265]})
        h.step('registration_confirm');f=account(selected_flat=[396,265],occupied_action=True).facts
        h.step('account',.8,**f);self.assertEqual(h.p.ctx['registered'],0)
        h.step('account',.1,**f);self.assertEqual(h.p.ctx['registered'],1)
        self.assertEqual(len(h.transport.taps),1)

    def test_legacy_reverse_scroll_not_replayed(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register');workflows.init(h.p.ctx)
        a=workflows.scroll(account(),(820,348,582),'account_scroll',up=True)
        h.cp.save(h.p.ctx,dict(action=a.dump(),attempt=1,sent_wall=h.clock()))
        h.e=h.make_engine();h.e.restore();self.assertIsNone(h.e.pending)
        self.assertIsNone(h.cp.data['pending']);self.assertFalse(h.p.ctx['reset_scroll'])
        self.assertEqual(h.p.plan(account()).data['end'],[820,348])

    def test_legacy_commit_preserved(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register');h.e=h.make_engine()
        h.p.ctx.update(armed='registration',gem_cell={'id':'target','xy':[396,265]})
        h.step('registration_confirm');h.e=h.make_engine();h.e.restore()
        self.assertEqual(h.e.pending['action']['kind'],'commit');self.assertEqual(h.e.pending['action']['delay'],.7)
        h.step('registration_confirm',40);self.assertEqual(len(h.transport.taps),1)

    def test_non_gem_pacing_unchanged(self):
        h=base.EngineTests();h.setUp();h.step('summon_result');self.assertEqual(h.e.pending['action']['delay'],.05)
        h.step('purchase_repeat');h.step('purchase_repeat');self.assertEqual(h.e.pending['action']['delay'],.05)

"""Each awakening category receives only one initial bottom traversal."""
import unittest
from newsk import workflows
from newsk.planner import Planner
from newsk.types import Observation, A, C, Wait
import test_engine as base

def inventory(tab=3,gap=0,empty=False,selected=False):
    cards=[] if empty else [
        dict(xy=[425,310],id='a',type='red',selected=False),
        dict(xy=[812,441],id='b',type='red',selected=selected)]
    return Observation('equipment',dict(gem_tab=True,awaken_filter=True,
        awaken_tab=tab,filter_menu=False,gems=cards,awaken_bottom_gap=gap,
        awaken_empty=empty,myth_action=selected,list_token='same'))

class OncePerGroupTests(unittest.TestCase):
    def test_repeat_awakening_never_rescrolls_same_group(self):
        p=Planner('gem_awaken')
        a=p.plan(inventory())
        self.assertEqual(a.event,'gem_scroll')
        p.completed(a,inventory())
        a=p.plan(inventory())
        self.assertEqual(a.event,'gem_scroll')
        p.completed(a,inventory())
        for _ in range(10):
            a=p.plan(inventory())
            self.assertEqual(a.name,'목록 마지막 보석 선택')
            self.assertEqual(a.xy,(812,441))
            self.assertNotIn('gesture',a.data)
            a=p.plan(inventory(selected=True))
            self.assertEqual(a.name,'보석 신화각성 열기')
            receipt=p.plan(Observation('gem_awaken_result'))
            p.completed(receipt,inventory())
            self.assertEqual(p.ctx['bottom_hits'],2)
            self.assertEqual(p.ctx['awaken_bottom_tabs'],[3])

    def test_visual_bottom_also_persists_after_result(self):
        p=Planner('gem_awaken')
        self.assertEqual(p.plan(inventory(gap=114)).event,'gem_selected')
        p.completed(p.plan(Observation('gem_awaken_result')),inventory())
        self.assertEqual(p.plan(inventory()).event,'gem_selected')
        self.assertEqual(p.ctx['awaken_bottom_tabs'],[3])

    def test_new_group_gets_its_own_first_scan(self):
        p=Planner('gem_awaken')
        p.plan(inventory(gap=114))
        self.assertIsInstance(p.plan(inventory(empty=True)),Wait)
        a=p.plan(inventory(empty=True))
        self.assertEqual(a.event,'awaken_tab_changed')
        tab=p.ctx['awaken_active_tab']
        self.assertNotEqual(tab,3)
        self.assertNotEqual(tab,1)
        p.completed(a,inventory(tab))
        self.assertEqual(p.plan(inventory(tab)).event,'gem_scroll')
        self.assertEqual(p.ctx['awaken_bottom_tabs'],[3])

    def test_restore_keeps_already_scanned_group(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_awaken')
        workflows.init(h.p.ctx)
        h.p.ctx.update(bottom_rule_v819=True,awaken_scroll_v816=True,
            awaken_bounce_v8120=True,awaken_text_v8121=True,awaken_gap_v8122=True,
            awaken_active_tab=3,bottom_hits=2)
        a=workflows.awaken_scroll(inventory(),'gem_scroll')
        h.cp.save(h.p.ctx,dict(action=a.dump(),attempt=1,sent_wall=h.clock()))
        h.e=h.make_engine();h.e.restore()
        self.assertIsNone(h.e.pending)
        self.assertEqual(h.p.ctx['awaken_bottom_tabs'],[3])
        self.assertEqual(h.p.plan(inventory()).event,'gem_selected')

    def test_dark_knights_remains_excluded(self):
        p=Planner('gem_awaken')
        a=p.plan(inventory(tab=1,gap=114))
        self.assertEqual(a.event,'awaken_tab_changed')
        self.assertEqual(a.xy,(140,305))

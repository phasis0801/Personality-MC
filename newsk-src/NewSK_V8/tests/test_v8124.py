"""Scroll scope and independent traversal receipts."""
import unittest
from newsk import workflows
from newsk.planner import Planner
from newsk.types import Observation
import test_engine as base


def sig(level):
    return (bytes([level])*1440).hex()


def account(level=80,token='a',row=0):
    return Observation('account',dict(row=row,column=0,selected_grid=[362,245],
        equipment_tab=True,grouped=True,list_token=token,scroll_text_signature=sig(level),
        right_cards=[dict(xy=[1060,320],red=True,selected=False,empty=False)]))


def material(level=80,token='a'):
    return Observation('transcend',dict(material_count=0,materials=[],
        list_token=token,scroll_text_signature=sig(level)))


class ScrollScopeTests(unittest.TestCase):
    def test_breakthrough_text_comparison_tolerates_icon_change(self):
        self.assertTrue(workflows.same_breakthrough_page(account().facts,account(81,'changed').facts))
        self.assertFalse(workflows.same_breakthrough_page(account().facts,account(100,'changed').facts))

    def test_tab_change_not_same_page_and_not_expected(self):
        a=workflows.scroll(account(),(1190,349,581),'account_scroll')
        b=account(row=1)
        self.assertFalse(a.expected[0].matches(b))
        self.assertFalse(workflows.same_breakthrough_page(account().facts,b.facts))

    def test_material_scan_does_not_pollute_equipment_scan(self):
        p=Planner('breakthrough')
        workflows.init(p.ctx)
        p.ctx.update(bottom_hits=1,scroll_count=12,page=3)
        a=workflows.scroll(material(),(1160,335,565),'material_scroll')
        p.completed(a,material(81,'b'))
        p.completed(a,material(82,'c'))
        self.assertTrue(p.ctx['material_bottom'])
        self.assertEqual(p.ctx['bottom_hits'],1)
        self.assertEqual(p.ctx['scroll_count'],12)
        self.assertEqual(p.ctx['page'],3)

    def test_changed_page_with_no_registration_cells(self):
        a=dict(row=0,column=0,cells=[],list_token='same',scroll_text_signature=sig(70))
        b=dict(a,scroll_text_signature=sig(95))
        self.assertFalse(workflows.same_gem_page(a,b))
        b.update(list_token='different',scroll_text_signature=sig(71))
        self.assertTrue(workflows.same_gem_page(a,b))

    def test_breakthrough_hard_limit_does_not_claim_completion(self):
        p=Planner('breakthrough')
        workflows.init(p.ctx)
        p.ctx['scroll_count']=79
        a=workflows.scroll(account(),(1190,349,581),'account_scroll')
        p.completed(a,account(100,'b'))
        self.assertTrue(p.ctx['scan_error'])
        self.assertEqual(p.ctx['bottom_hits'],0)

    def test_upgrade_preserves_target_and_progress(self):
        h=base.EngineTests();h.setUp();h.p=Planner('breakthrough')
        workflows.init(h.p.ctx)
        h.p.ctx.update(grid=[362,245],slot=1,upgraded=7,scan_error=True,
                       upgrade_stage='after_transcend',scroll_count=90)
        h.cp.save(h.p.ctx,None);h.e=h.make_engine();h.e.restore()
        self.assertEqual(h.p.ctx['upgraded'],7)
        self.assertEqual(h.p.ctx['upgrade_stage'],'after_transcend')
        self.assertEqual(h.p.ctx['grid'],[362,245])
        self.assertFalse(h.p.ctx.get('scan_error',False))

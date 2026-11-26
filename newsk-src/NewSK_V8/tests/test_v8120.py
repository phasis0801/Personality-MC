"""Regression: the 03:57:08 report's 6px bottom bounce."""
import unittest
from newsk import workflows
from newsk.planner import Planner
from newsk.types import Observation
import test_engine as base


def page(y, level, token, tail, prefix='p'):
    cards=[]
    for x,kind,last in ((425,'unknown',tail[0]),(812,'red',tail[1])):
        for i in range(3):
            cards.append(dict(xy=[x,y+i*131],type=kind,
                id=last if i==2 else prefix+str(x)+str(i),selected=False))
    return Observation('equipment',dict(gem_tab=True,awaken_filter=True,
        awaken_tab=3,gems=cards,list_token=token,myth_action=False,
        awaken_page_signature=(bytes([level])*1344).hex()))


class BottomBounceTests(unittest.TestCase):
    def test_three_swipes_then_bottom_right(self):
        p=Planner('gem_awaken')
        frames=[page(287,100,'return',('old-left','old-right')),
                page(285,103,'a',('3b5db6785a2b517e','6fcc9e2e388ab874'),'a'),
                page(291,111,'b',('3b5db6785a2b517e','6fcc9e2e388ab874'),'b'),
                page(285,103,'c',('3b5db6785a2b517e','6fcc9e2e388ab874'),'a')]
        for i,expected in enumerate((0,1,2)):
            a=p.plan(frames[i])
            self.assertEqual(a.event,'gem_scroll')
            p.completed(a,frames[i+1])
            self.assertEqual(p.ctx['bottom_hits'],expected)
            self.assertFalse(p.ctx['awaken_forward_cycle'])
        a=p.plan(frames[-1])
        self.assertEqual(a.xy,(812,547))
        self.assertEqual(a.name,'목록 마지막 보석 선택')

    def test_real_motion_with_new_last_card_not_bottom(self):
        a=page(285,100,'a',('left','right'))
        b=page(285,101,'b',('left2','right2'))
        self.assertFalse(workflows.same_awaken_page(workflows.awaken_page(a.facts),workflows.awaken_page(b.facts)))

    def test_large_motion_not_bottom_even_with_same_tail(self):
        a=page(285,100,'a',('left','right'))
        b=page(260,101,'b',('left','right'))
        self.assertFalse(workflows.same_awaken_page(workflows.awaken_page(a.facts),workflows.awaken_page(b.facts)))

    def test_stale_cycle_is_reset_but_confirmed_counts_are_kept(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_awaken')
        workflows.init(h.p.ctx)
        h.p.ctx.update(bottom_rule_v819=True,awaken_scroll_v816=True,
            awaken_active_tab=3,awaken_forward_cycle=True,scroll_count=3,
            gem_counts={'red':6,'green':0,'blue':0})
        h.cp.save(h.p.ctx,None)
        h.e=h.make_engine();h.e.restore()
        self.assertFalse(h.p.ctx['awaken_forward_cycle'])
        self.assertEqual(h.p.ctx['awaken_active_tab'],3)
        self.assertEqual(h.p.ctx['gem_counts']['red'],6)
        self.assertEqual(h.p.ctx['scroll_count'],0)

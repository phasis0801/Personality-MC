"""Short, genuine bottom margin from the 04:39 report."""
import unittest
import numpy as np
from newsk.advanced_vision import awaken_bottom_gap
from newsk.planner import Planner
from newsk.types import Observation
from newsk import workflows
import test_engine as base


def fixture(last=546,boundary=603):
    img=np.zeros((720,1280,3),np.uint8)
    img[:]=(41,29,0)
    cards=[]
    for x in (230,617):
        for y in (last-261,last-131,last):
            cards.append(dict(xy=[x+195,y],type='blue',id=str(x)+str(y),selected=False))
            img[y-66:y+57,x:x+375]=(49,44,41)
        img[last-66:boundary,x:x+375]=(49,44,41)
        img[boundary:620,x:x+375]=(41,29,0)
    return img,cards


def observation(gap,cards):
    return Observation('equipment',dict(gem_tab=True,awaken_filter=True,awaken_tab=3,
        filter_menu=False,gems=cards,awaken_bottom_gap=gap,awaken_empty=False))


class ShortGapTests(unittest.TestCase):
    def test_complete_bottom_with_17px_margin(self):
        im,g=fixture()
        self.assertEqual(awaken_bottom_gap(im,g),17)

    def test_clipped_next_card_rejected(self):
        im,g=fixture(last=528,boundary=585)
        im[592:606,230:605]=(49,44,41)
        im[592:606,617:992]=(49,44,41)
        self.assertEqual(awaken_bottom_gap(im,g),0)

    def test_viewport_clipping_margin_rejected(self):
        im,g=fixture(last=550,boundary=606)
        self.assertEqual(awaken_bottom_gap(im,g),0)

    def test_missing_last_right_card_rejected(self):
        im,g=fixture()
        self.assertEqual(awaken_bottom_gap(im,g[:-1]),0)

    def test_short_gap_overrides_cycle_and_does_not_rescroll(self):
        im,g=fixture()
        p=Planner('gem_awaken');workflows.init(p.ctx)
        p.ctx.update(awaken_active_tab=3,scroll_count=44,awaken_forward_cycle=True)
        obs=observation(awaken_bottom_gap(im,g),g)
        self.assertEqual(p.plan(obs).xy,(812,546))
        self.assertEqual(p.ctx['awaken_bottom_tabs'],[3])
        p.completed(p.plan(Observation('gem_awaken_result')),obs)
        self.assertEqual(p.plan(observation(0,g)).event,'gem_selected')

    def test_old_scroll_intent_discarded_but_completed_groups_preserved(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_awaken')
        workflows.init(h.p.ctx)
        h.p.ctx.update(bottom_rule_v819=True,awaken_scroll_v816=True,
            awaken_bounce_v8120=True,awaken_text_v8121=True,awaken_gap_v8122=True,
            awaken_once_v8123=True,awaken_active_tab=3,awaken_bottom_tabs=[2],
            awaken_done_tabs=[2],scroll_count=44,awaken_forward_cycle=True)
        im,g=fixture()
        obs=observation(17,g)
        a=workflows.awaken_scroll(obs,'gem_scroll')
        h.cp.save(h.p.ctx,dict(action=a.dump(),attempt=1,sent_wall=h.clock()))
        h.e=h.make_engine();h.e.restore()
        self.assertIsNone(h.e.pending)
        self.assertEqual(h.p.ctx['awaken_bottom_tabs'],[2])
        self.assertEqual(h.p.ctx['awaken_done_tabs'],[2])
        self.assertEqual(h.p.plan(obs).xy,(812,546))

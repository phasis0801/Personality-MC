"""Direct bottom-gap regression for the user's 19:14:53 screenshot."""
import unittest
import numpy as np
from newsk.advanced_vision import awaken_bottom_gap
from newsk.planner import Planner
from newsk.types import Observation
from newsk import workflows


def cards():
    return [dict(xy=[x,y],type='red',id=f'{x}-{y}',selected=False)
            for x in (425,812) for y in (310,441)]


def sample():
    # Reproduce measured card bounds and RGB colors of the supplied screen.
    img=np.zeros((720,1280,3),np.uint8)
    img[:]=(41,29,0)
    for x in (230,617):
        for top in (244,375):
            img[top:top+124,x:x+375]=(49,44,41)
    return img


def obs(tab=3,**kw):
    f=dict(gem_tab=True,awaken_filter=True,awaken_tab=tab,filter_menu=False,
           gems=cards(),awaken_bottom_gap=114,myth_action=False)
    f.update(kw)
    return Observation('equipment',f)


class VisualBottomTests(unittest.TestCase):
    def test_visible_empty_bottom_is_detected(self):
        self.assertEqual(awaken_bottom_gap(sample(),cards()),114)

    def test_unrecognized_card_below_blocks_direct_bottom(self):
        im=sample()
        im[550:620,320:600]=(49,44,41)
        self.assertEqual(awaken_bottom_gap(im,cards()),0)

    def test_missed_right_card_blocks_wrong_last_card(self):
        self.assertEqual(awaken_bottom_gap(sample(),cards()[:-1]),0)

    def test_short_gap_is_not_proof(self):
        g=cards()
        g[-1]['xy'][1]=535
        self.assertEqual(awaken_bottom_gap(sample(),g),0)

    def test_select_last_without_any_swipes_even_with_old_cycle_flag(self):
        p=Planner('gem_awaken');workflows.init(p.ctx)
        p.ctx.update(awaken_active_tab=3,awaken_forward_cycle=True,scroll_count=160)
        a=p.plan(obs())
        self.assertEqual(a.xy,(812,441))
        self.assertEqual(a.event,'gem_selected')
        self.assertNotIn('gesture',a.data)
        g=cards();g[-1]['selected']=True
        a=p.plan(obs(gems=g,myth_action=True))
        self.assertEqual(a.name,'보석 신화각성 열기')

    def test_dark_knights_still_skipped(self):
        a=Planner('gem_awaken').plan(obs(tab=1))
        self.assertEqual(a.event,'awaken_tab_changed')
        self.assertEqual(a.xy,(140,305))

    def test_no_gap_retains_normal_scroll(self):
        a=Planner('gem_awaken').plan(obs(awaken_bottom_gap=0))
        self.assertEqual(a.event,'gem_scroll')

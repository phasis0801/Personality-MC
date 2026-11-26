"""Regression from the five 04:05–04:08 diagnostic archives."""
import unittest
import numpy as np
from newsk import workflows
from newsk.advanced_vision import gem_card_text_id
from newsk.planner import Planner
from newsk.types import Observation, Wait
import test_engine as base

# These six card-relative text IDs were identical in all 30 actual PNGs.
TEXT=('0c3a6039b9391786','25b2db834a9ce3fc','ec695693521d3b91',
      '326827b9e4fda342','6b0001df2895c552','67add1463e8a4e5e')
def page(n=0,shift=0,changed=False):
    cards=[]
    for i,t in enumerate(TEXT):
        x=425 if i<3 else 812
        y=(285,416,546)[i%3]+shift
        cards.append(dict(xy=[x,y],type='unknown' if i<3 else 'red',
                          id=f'animated-{n}-{i}',text_id='different' if changed and i==5 else t,
                          selected=False))
    return Observation('equipment',dict(gem_tab=True,awaken_filter=True,awaken_tab=3,
        gems=cards,list_token=str(n),myth_action=False,
        awaken_page_signature=(bytes([50+n])*1344).hex()))

class StableTextTests(unittest.TestCase):
    def test_actual_text_ids_ignore_changing_icon_hashes_and_bounce(self):
        p=Planner('gem_awaken')
        a=p.plan(page(1))
        p.completed(a,page(2,11))
        self.assertEqual(p.ctx['bottom_hits'],1)
        a=p.plan(page(2,11))
        self.assertEqual(a.data['end'],[500,370])
        p.completed(a,page(3))
        self.assertEqual(p.ctx['bottom_hits'],2)
        self.assertEqual(p.plan(page(3)).xy,(812,546))
        self.assertFalse(p.ctx['awaken_forward_cycle'])

    def test_changed_option_even_with_same_geometry_is_not_bottom(self):
        a,b=page(1),page(2,changed=True)
        self.assertFalse(workflows.same_awaken_page(workflows.awaken_page(a.facts),
                                                    workflows.awaken_page(b.facts)))

    def test_large_movement_even_with_same_text_is_not_bottom(self):
        a,b=page(1),page(2,shift=35)
        self.assertFalse(workflows.same_awaken_page(workflows.awaken_page(a.facts),
                                                    workflows.awaken_page(b.facts)))

    def test_icon_area_does_not_affect_text_id(self):
        a=np.zeros((720,1280,3),np.uint8)
        a[240:300,350:550]=130
        b=a.copy()
        b[220:320,230:315]=255
        self.assertEqual(gem_card_text_id(a,230,225),gem_card_text_id(b,230,225))
        b[270:290,380:500]=220
        self.assertNotEqual(gem_card_text_id(a,230,225),gem_card_text_id(b,230,225))

    def test_stuck_checkpoint_resumes_without_erasing_counts_or_tab(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_awaken')
        workflows.init(h.p.ctx)
        h.p.ctx.update(bottom_rule_v819=True,awaken_scroll_v816=True,awaken_bounce_v8120=True,
            awaken_active_tab=3,awaken_forward_cycle=True,scroll_count=6,
            gem_counts={'red':6,'blue':0,'green':0})
        h.cp.save(h.p.ctx,None);h.e=h.make_engine();h.e.restore()
        self.assertFalse(h.p.ctx['awaken_forward_cycle'])
        self.assertEqual(h.p.ctx['gem_counts']['red'],6)
        self.assertEqual(h.p.ctx['awaken_active_tab'],3)
        self.assertEqual(h.p.plan(page()).event,'gem_scroll')

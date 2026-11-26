import unittest
import cv2
import numpy as np
from newsk.sale_notice import REGIONS, REFS, exclusive_sale_shortage
from newsk.vision import Detector
from newsk.planner import Planner
from newsk.types import Observation
import test_engine as base


class ExclusiveShortageTests(unittest.TestCase):
    def sample(self):
        image=np.zeros((720,1280,3),np.uint8)
        for (x,y,w,h,_,_),ref in zip(REGIONS,REFS):
            patch=cv2.resize(ref*8+3,(w,h),interpolation=cv2.INTER_NEAREST)
            image[y:y+h,x:x+w]=cv2.cvtColor(patch,cv2.COLOR_GRAY2BGR)
        return image

    def test_notice_is_recognized(self):
        image=self.sample()
        self.assertTrue(exclusive_sale_shortage(image))
        self.assertEqual(Detector().observe(image,'exclusive').state,'sale_shortage')

    def test_all_three_regions_required(self):
        for x,y,w,h,_,_ in REGIONS:
            image=self.sample()
            image[y:y+h,x:x+w]=0
            self.assertFalse(exclusive_sale_shortage(image))

    def test_pending_bulk_selection_closes_notice_and_returns(self):
        h=base.EngineTests();h.setUp()
        h.p=Planner('exclusive')
        h.p.ctx.update(phase='sell',sale_batches=5)
        h.e=h.make_engine()
        facts=dict(category=3,selection='empty',select_normal=True)
        h.step('sale',**facts)
        self.assertEqual(h.transport.taps,[(535,443)])
        # Resume a previously persisted selection command, as in the incident.
        h.e=h.make_engine();h.e.restore()
        h.step('sale_shortage',100)
        self.assertIsNone(h.e.pending)
        h.step('sale_shortage')
        self.assertEqual(h.transport.taps,[(535,443),(640,560)])
        h.step('sale',**facts)
        self.assertEqual(h.p.ctx['phase'],'return')
        self.assertEqual(h.p.ctx['sale_batches'],5)
        h.step('sale',**facts)
        self.assertEqual(h.e.pending['action']['name'],'홈으로 이동')
        self.assertEqual(h.transport.taps.count((535,443)),1)

    def test_shortage_without_prior_selection_is_safe(self):
        p=Planner('exclusive')
        a=p.plan(Observation('sale_shortage'))
        self.assertEqual(a.xy,(640,560))
        self.assertEqual(a.event,'sale_exhausted')
        self.assertEqual(a.kind,'navigation')
        p.completed(a,Observation('sale',dict(category=3,selection='empty')))
        self.assertEqual(p.ctx['phase'],'return')

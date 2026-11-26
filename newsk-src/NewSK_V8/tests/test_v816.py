"""Actual mode-9 stall screenshots and checkpoint regression."""
import unittest
from pathlib import Path
import cv2
import numpy as np
from newsk.vision import Detector
from newsk.planner import Planner
from newsk import workflows
from newsk.types import Wait
from test_v814 import account
import test_engine as base


def obs(name):
    return Detector().observe(cv2.imread(str(Path(__file__).parent/'fixtures'/('v816_'+name+'.png'))),'gem_register')


class GemBottomTests(unittest.TestCase):
    def test_actual_capture_small_changes_and_real_movement(self):
        a,b,c,d,e=map(obs,('recent_02_account','recent_03_account','recent_04_account','recent_05_account','last_screen'))
        self.assertNotEqual(a.facts['list_token'],b.facts['list_token'])
        self.assertTrue(workflows.same_gem_page(a.facts,b.facts))
        self.assertTrue(workflows.same_gem_page(c.facts,d.facts))
        self.assertFalse(workflows.same_gem_page(b.facts,c.facts))
        self.assertFalse(workflows.same_gem_page(d.facts,e.facts))

    def test_bottom_jitter_advances_tab(self):
        p=Planner('gem_register');a=obs('last_screen');img=a.image
        # Real bottom image with a 1px scroll bounce and a minor lighting variation.
        shifted=cv2.warpAffine(img,np.float32([[1,0,0],[0,1,1]]),(1280,720),borderMode=cv2.BORDER_REPLICATE)
        b=Detector().observe(shifted,'gem_register')
        self.assertNotEqual(a.facts['list_token'],b.facts['list_token'])
        for x,y in ((a,b),(b,a)):
            action=p.plan(x);self.assertEqual(action.event,'account_scroll');p.completed(action,y)
        self.assertEqual(p.ctx['bottom_hits'],2)
        self.assertIsInstance(p.plan(a),Wait);self.assertEqual(p.ctx['column'],1)
        action=p.plan(a);self.assertEqual(action.name,'다음 종류');self.assertEqual(action.xy,(424,164))

    def test_resumes_107_scroll_checkpoint_without_resetting_tab_or_registration(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register');workflows.init(h.p.ctx)
        action=h.p.plan(account());h.p.ctx.pop('gem_end_v816',None)
        h.p.ctx.update(row=0,column=0,registered=8,scroll_count=107,scan_error=True)
        h.cp.save(h.p.ctx,dict(action=action.dump(),attempt=1,sent_wall=h.clock()))
        h.e=h.make_engine();h.e.restore()
        self.assertIsNone(h.e.pending);self.assertEqual(h.p.ctx['scroll_count'],0)
        self.assertEqual(h.p.ctx['registered'],8);self.assertFalse(h.p.ctx.get('scan_error'))
        self.assertEqual(h.p.plan(account()).data['end'],[820,348])

    def test_nonconvergence_stops_without_claiming_completion(self):
        p=Planner('gem_register');workflows.init(p.ctx);p.ctx['scroll_count']=40
        a=p.plan(account(list_token='a'));p.completed(a,account(list_token='b'))
        w=p.plan(account(list_token='b'));self.assertIsInstance(w,Wait);self.assertTrue(w.protected);self.assertFalse(w.completed)
        self.assertEqual(p.ctx['column'],0)

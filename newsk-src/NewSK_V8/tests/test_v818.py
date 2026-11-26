import copy
from pathlib import Path
import unittest
import cv2
from newsk.vision import Detector
from newsk.planner import Planner
import test_engine as base

ROOT=Path(__file__).parent/'fixtures'

class Regression818(unittest.TestCase):
    def test_real_grade_screen_and_menu(self):
        d=Detector();p=Planner('hero');p.ctx['phase']='strength'
        closed=d.observe(cv2.imread(str(ROOT/'strength_five_818.png')))
        self.assertEqual(p.plan(closed).xy,(567,150))
        menu=d.observe(cv2.imread(str(ROOT/'strength_menu_818.png')))
        self.assertTrue(menu.facts['grade_menu'])
        x,y=p.plan(menu).xy
        self.assertTrue(524<x<611 and 174<y<211)
        # A closed 3-star selector must also open instead of waiting forever.
        im=cv2.imread(str(ROOT/'strength_five_818.png'))
        im[130:170,523:613]=cv2.imread(str(ROOT/'strength_menu_818.png'))[130:170,523:613]
        self.assertEqual(p.plan(d.observe(im)).xy,(567,150))
    def test_launcher_two_independent_visual_anchors(self):
        d=Detector();im=cv2.imread(str(ROOT/'launcher_818.png'))
        self.assertEqual(d.observe(im,'soul').state,'app_launcher')
        no_icon=im.copy();no_icon[130:240,1035:1125]=0
        self.assertNotEqual(d.observe(no_icon).state,'app_launcher')
        no_search=im.copy();no_search[54:100,378:902]=0
        self.assertNotEqual(d.observe(no_search).state,'app_launcher')
    def test_existing_game_fixtures_never_launcher(self):
        d=Detector()
        for path in ROOT.rglob('*.png'):
            if path.name=='launcher_818.png':continue
            im=cv2.imread(str(path))
            if im is not None and im.shape[:2]==(720,1280):
                self.assertNotEqual(d.observe(im).state,'app_launcher',str(path))
    def harness(self):
        h=base.EngineTests();h.setUp();return h
    def test_crash_preserves_commit_and_bounded_relaunch_across_restart(self):
        h=self.harness();h.step('purchase_repeat');before=copy.deepcopy(h.e.pending)
        h.step('app_launcher',1,launch_xy=[1079,172]);self.assertEqual(len(h.transport.taps),1)
        h.step('app_launcher',1,launch_xy=[1079,172]);self.assertEqual(h.transport.taps[-1],(1079,172))
        self.assertEqual(h.e.pending,before)
        h.step('app_launcher',10,launch_xy=[1079,172]);self.assertEqual(len(h.transport.taps),2)
        h.e=h.make_engine();h.e.restore()
        h.step('app_launcher',31,launch_xy=[1079,172]);h.step('app_launcher',1,launch_xy=[1079,172])
        self.assertEqual(len(h.transport.taps),3)
        for _ in range(5):h.step('app_launcher',60,launch_xy=[1079,172])
        self.assertEqual(len(h.transport.taps),3)
        self.assertEqual(h.e.pending['action']['kind'],'commit')
        h.step('unknown',60);self.assertEqual(len(h.transport.taps),3)
    def test_navigation_resumes_after_game_returns(self):
        h=self.harness();h.step('summon_result')
        h.step('app_launcher',1,launch_xy=[1079,172]);h.step('app_launcher',1,launch_xy=[1079,172])
        h.step('purchase_repeat',3);self.assertIsNone(h.e.pending)
        h.step('purchase_repeat');self.assertEqual(h.transport.taps[-1],(760,621))
    def test_saved_wrong_arrow_is_migrated(self):
        h=self.harness();h.p.ctx['phase']='strength'
        h.step('strength',four_star=False,five_star_filter=True)
        h.cp.data['pending']['action']['xy']=[634,150]
        h.e=h.make_engine();h.e.restore()
        self.assertEqual(tuple(h.e.pending['action']['xy']),(567,150))
        h.step('strength',3,four_star=False,five_star_filter=True)
        h.step('strength',.1,four_star=False,five_star_filter=True)
        self.assertEqual(h.transport.taps[-1],(567,150))
    def test_save_failure_blocks_relaunch(self):
        h=self.harness();h.step('app_launcher',1,launch_xy=[1079,172]);h.cp.fail=True
        with self.assertRaises(OSError):h.step('app_launcher',1,launch_xy=[1079,172])
        self.assertFalse(h.transport.taps)

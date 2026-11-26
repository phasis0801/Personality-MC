import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import cv2
import numpy as np

from newsk.journal import Journal
from newsk.planner import Planner
from newsk.types import Observation
from newsk.title_screen import REGIONS, REFS, is_title_screen
from newsk.vision import Detector
import test_engine as base


class DebugTests(unittest.TestCase):
    def test_duplicate_limit_persists_between_journals_and_manual_bypasses(self):
        with tempfile.TemporaryDirectory() as tmp:
            im=np.full((72,128,3),50,np.uint8)
            obs=Observation('account',{'row':1,'column':2},image=im)
            j=Journal(tmp,'gem_register')
            for i in range(5):
                j.last_snapshot=float('-inf')
                self.assertIsNotNone(j.snapshot('stuck',obs))
            j.close()
            j=Journal(tmp,'gem_register')
            try:
                obs.facts['list_token']='sparkle'
                self.assertIsNone(j.snapshot('stuck',obs))
                self.assertIsNotNone(j.snapshot('사용자 요청',obs,manual=True))
                j.last_snapshot=float('-inf')
                self.assertIsNone(j.snapshot('stuck',obs))
                obs.facts['column']=3
                j.last_snapshot=float('-inf')
                self.assertIsNotNone(j.snapshot('stuck',obs))
                self.assertEqual(len(list((Path(tmp)/'debug').glob('*.zip'))),7)
            finally:
                j.close()

    def test_total_cap_and_manual_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            j=Journal(tmp,'hero')
            try:
                manual=j.snapshot('사용자 요청',manual=True)
                first=None
                for i in range(32):
                    j.last_snapshot=float('-inf')
                    path=j.snapshot('different error '+str(i))
                    if i==0:first=path
                self.assertEqual(len(list((Path(tmp)/'debug').glob('*.zip'))),30)
                self.assertTrue(manual.is_file())
                self.assertFalse(first.exists())
                with zipfile.ZipFile(path) as z:self.assertIsNone(z.testzip())
            finally:j.close()

    def test_failed_replace_reports_error_not_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs=[]
            j=Journal(tmp,'hero',logs.append)
            try:
                with patch('newsk.journal.os.replace',side_effect=PermissionError('denied')):
                    self.assertIsNone(j.snapshot('failure'))
                self.assertTrue(any('진단 저장 실패' in x for x in logs))
                self.assertFalse(any('진단 ZIP 저장:' in x for x in logs))
                self.assertFalse(list((Path(tmp)/'debug').glob('*.zip*')))
            finally:j.close()


class TitleTests(unittest.TestCase):
    def test_two_regions_are_required(self):
        image=np.zeros((720,1280,3),np.uint8)
        for (x,y,w,h,_,_),ref in zip(REGIONS,REFS):
            patch=cv2.resize(ref*8+3,(w,h),interpolation=cv2.INTER_NEAREST)
            image[y:y+h,x:x+w]=cv2.cvtColor(patch,cv2.COLOR_GRAY2BGR)
        self.assertTrue(is_title_screen(image))
        self.assertEqual(Detector().observe(image).state,'game_title')
        image[610:655,510:770]=0
        self.assertFalse(is_title_screen(image))

    def test_three_touches_only_and_pending_preserved(self):
        h=base.EngineTests();h.setUp()
        h.step('purchase_repeat')
        old=h.e.pending
        for _ in range(7):h.step('game_title',1)
        self.assertEqual(h.transport.taps.count((640,360)),3)
        self.assertEqual(h.e.pending,old)
        h.e=h.make_engine();h.e.restore()
        for _ in range(4):h.step('game_title',1)
        self.assertEqual(h.transport.taps.count((640,360)),3)

    def test_stop_touching_when_title_disappears(self):
        h=base.EngineTests();h.setUp()
        h.step('game_title');h.step('game_title')
        h.step('home');h.step('home')
        self.assertEqual(h.transport.taps.count((640,360)),1)

    def test_volatile_gem_return_token_no_longer_blocks(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register');h.e=h.make_engine()
        h.p.ctx.update(armed='registration',gem_cell={'id':'target','xy':[728,395]})
        h.step('registration_confirm')
        facts=dict(row=1,column=1,gem_tab=True,grouped=False,selected_flat=[],
                   occupied_action=True,register_action=False,cells=[{'xy':[728,405],'red':False,'selected':False}])
        h.step('account',3,list_token='first',**facts)
        h.step('account',1,list_token='second',**facts)
        self.assertIsNone(h.e.pending)
        self.assertEqual(h.p.ctx['registered'],0)
        self.assertEqual(len(h.transport.taps),1)

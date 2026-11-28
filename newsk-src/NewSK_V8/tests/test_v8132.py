import unittest
from unittest.mock import Mock
import cv2
import numpy as np
from newsk.launcher_blank import REF,blank_launcher
from newsk.vision import Detector
from newsk.transport import Adb
from newsk.planner import Planner
import test_engine as base

class BlankLauncherTests(unittest.TestCase):
    def sample(self):
        im=np.zeros((720,1280,3),np.uint8)
        im[40:710]=cv2.resize(REF*4,(1280,670),interpolation=cv2.INTER_NEAREST)
        return im
    def test_background_and_black_are_distinct(self):
        im=self.sample()
        self.assertTrue(blank_launcher(im))
        self.assertEqual(Detector().observe(im,'soul_auto').state,'app_launcher_blank')
        self.assertFalse(blank_launcher(np.zeros_like(im)))
        im[100:300,100:300]=255
        self.assertFalse(blank_launcher(im))
    def harness(self):
        h=base.EngineTests();h.setUp();h.p=Planner('soul_auto');h.e=h.make_engine()
        h.transport.remember_game_component=Mock(return_value='com.example.game/.Main')
        h.transport.open_verified_game=Mock()
        h.transport.home_key=Mock()
        return h
    def test_blank_relaunch_preserves_purchase_until_home(self):
        h=self.harness()
        h.step('purchase_repeat',soul_purchase=True)
        h.step('app_launcher_blank',15);h.step('app_launcher_blank')
        h.transport.open_verified_game.assert_called_once_with('com.example.game/.Main')
        self.assertIsNotNone(h.e.pending)
        h.step('app_launcher_blank',1)
        self.assertEqual(h.transport.open_verified_game.call_count,1)
        h.step('game_title');h.step('game_title');h.step('home');h.step('home')
        self.assertEqual(h.p.ctx['soul_unverified'],1)
        self.assertEqual(h.transport.taps.count((760,621)),1)
        self.assertEqual(h.transport.taps[-1],(504,644))
    def test_no_component_home_once_then_wait(self):
        h=self.harness()
        h.step('app_launcher_blank');h.step('app_launcher_blank');h.step('app_launcher_blank')
        h.transport.home_key.assert_called_once()
        h.transport.open_verified_game.assert_not_called()
    def test_component_validation(self):
        self.assertTrue(Adb.valid_component('com.example.game/.Main'))
        self.assertFalse(Adb.valid_component('com.example.game/.Main;input tap 1 1'))
        self.assertFalse(Adb.valid_component(''))
    def test_launcher_component_package_binding(self):
        a=Adb(Mock(),device='127.0.0.1:21513');a.command=Mock(return_value=b'com.other/.Main\n')
        self.assertEqual(a.launcher_component('com.example.game'),'')
        a.command.return_value=b'priority=0\ncom.example.game/.Main\n'
        self.assertEqual(a.launcher_component('com.example.game'),'com.example.game/.Main')

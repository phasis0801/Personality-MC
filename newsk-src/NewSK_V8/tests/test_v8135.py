import base64,zlib,unittest
from unittest.mock import Mock
import cv2
import numpy as np
from newsk.launcher_blank import _LAUNCHER_REGIONS,launcher_panel,launcher_search,REF
from newsk.vision import Detector
from newsk.planner import Planner
import test_engine as base

def panel():
    im=np.zeros((720,1280,3),np.uint8)
    for (x,y,X,Y),size,data in _LAUNCHER_REGIONS:
        a=np.frombuffer(zlib.decompress(base64.b64decode(data)),np.uint8).reshape(size[1],size[0],3)
        im[y:Y,x:X]=cv2.resize(a*4,(X-x,Y-y),interpolation=cv2.INTER_NEAREST)
    return im

class LauncherPanelTests(unittest.TestCase):
    def harness(self):
        h=base.EngineTests();h.setUp();h.p=Planner('soul_auto');h.e=h.make_engine()
        h.transport.open_verified_game=Mock()
        h.p.ctx['soul_game_component']='com.example.game/.Main'
        return h

    def test_panel_and_search_are_distinct(self):
        im=panel()
        self.assertTrue(launcher_panel(im))
        self.assertEqual(Detector().observe(im,'soul_auto').state,'app_launcher_panel')
        im[616:658,1193:1235]=0
        self.assertFalse(launcher_panel(im))
        self.assertTrue(launcher_search(im))
        self.assertFalse(launcher_panel(np.zeros_like(im)))

    def test_actual_sequence_blank_panel_close_once_then_relaunch(self):
        h=self.harness()
        h.step('summon_result',soul_result=True)
        h.step('app_launcher_blank')
        self.assertTrue(h.p.ctx['soul_relaunch_pending'])
        h.step('app_launcher_panel')
        self.assertEqual(h.transport.taps,[(150,672),(1214,637)])
        h.step('app_launcher_panel',.5)
        h.step('app_launcher_blank',2)
        h.step('app_launcher_blank')
        h.transport.open_verified_game.assert_called_once_with('com.example.game/.Main')
        h.step('game_title');h.step('game_title')
        h.step('home');h.step('home')
        self.assertEqual(h.transport.taps[-1],(504,644))
        self.assertEqual(h.transport.taps.count((1214,637)),1)
        self.assertNotIn('launcher_panel_closed_v8135',h.p.ctx)
        h.step('shop',tab=0,offer_soul_auto=True)
        h.step('shop',tab=0,offer_soul_auto=True)
        self.assertEqual(h.transport.taps[-1],(830,535))
        h.step('purchase_first',soul_purchase=True)
        h.step('purchase_first',soul_purchase=True)
        self.assertEqual(h.transport.taps[-1],(785,666))

    def test_persistent_panel_and_restart_never_double_close(self):
        h=self.harness()
        h.step('purchase_repeat',soul_purchase=True)
        h.step('app_launcher_panel')
        h.e=h.make_engine();h.e.restore()
        for _ in range(4):h.step('app_launcher_panel',1)
        self.assertEqual(h.transport.taps.count((1214,637)),1)
        self.assertEqual(h.transport.taps.count((760,621)),1)
        h.transport.open_verified_game.assert_called_once()
        self.assertEqual(h.e.pending['action']['kind'],'commit')

    def test_new_episode_allows_one_close_again(self):
        h=self.harness();h.step('app_launcher_panel')
        h.step('home');h.step('home')
        h.step('app_launcher_panel')
        self.assertEqual(h.transport.taps.count((1214,637)),2)

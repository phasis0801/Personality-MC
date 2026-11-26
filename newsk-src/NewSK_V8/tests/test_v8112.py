"""Superseded V8.1.12 fallback: unknown screens must not receive entry taps."""
import unittest
import numpy as np
from newsk.types import Observation
import test_engine as base


class RelaunchEntryTests(unittest.TestCase):
    def test_unknown_screen_after_relaunch_is_not_tapped(self):
        h=base.EngineTests();h.setUp()
        h.step('app_launcher',1,launch_xy=[1079,172])
        h.step('app_launcher',1,launch_xy=[1079,172])
        image=np.zeros((720,1280,3),np.uint8);image[:,640:]=160
        h.transport.obs=Observation('unknown',{},'unknown',image)
        for _ in range(6):
            h.step(advance=2)
        self.assertNotIn((640,360),h.transport.taps)
        self.assertEqual(h.transport.taps.count((1079,172)),1)

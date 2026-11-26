import copy
import unittest

import numpy as np

from newsk.types import Observation
import test_engine as base


class RelaunchEntryTests(unittest.TestCase):
    def setUp(self):
        self.h = base.EngineTests()
        self.h.setUp()
        self.h.step('purchase_repeat')
        self.original = copy.deepcopy(self.h.e.pending)
        self.h.step('app_launcher', 1, launch_xy=[1079,172])
        self.h.step('app_launcher', 1, launch_xy=[1079,172])
        # Synthetic stable nonblank screen; not a claim of real title recognition.
        self.image = np.zeros((720,1280,3), dtype=np.uint8)
        self.image[:,640:] = 160

    def frame(self, state='unknown', seconds=.5, image=None, local=True):
        self.h.clock.advance(seconds)
        self.h.transport.obs = Observation(state, {}, state, self.image if image is None else image, local=local)
        return self.h.e.step()

    def enter(self):
        self.frame(seconds=11)
        self.frame()
        self.frame()

    def test_one_touch_and_pending_commit_preserved(self):
        self.enter()
        self.assertEqual(self.h.transport.taps[-1], (640,360))
        self.assertEqual(self.h.transport.taps.count((640,360)), 1)
        self.assertEqual(self.h.e.pending, self.original)
        for _ in range(4):
            self.frame(seconds=2)
        self.assertEqual(self.h.transport.taps.count((640,360)), 1)

    def test_restart_after_touch_never_replays(self):
        self.enter()
        self.h.e = self.h.make_engine()
        self.h.e.restore()
        for _ in range(4):
            self.frame(seconds=2)
        self.assertEqual(self.h.transport.taps.count((640,360)), 1)

    def test_blank_alert_and_loading_never_touch(self):
        for _ in range(4):
            self.frame(seconds=3, image=np.zeros_like(self.image))
        for _ in range(4):
            self.frame('alert', seconds=1)
        for _ in range(4):
            self.frame('network_connecting', seconds=1)
        self.assertNotIn((640,360),self.h.transport.taps)

    def test_already_in_home_no_extra_touch(self):
        self.frame('home', seconds=11)
        self.frame('home', seconds=1)
        self.assertNotIn((640,360),self.h.transport.taps)
        self.assertNotIn('launcher_entry_pending', self.h.p.ctx)

    def test_no_relaunch_no_entry_touch(self):
        h=base.EngineTests()
        h.setUp()
        h.transport.obs=Observation('unknown', {}, 'unknown', self.image)
        for _ in range(4):
            h.step(advance=11)
        self.assertNotIn((640,360),h.transport.taps)

    def test_uncertain_tap_is_persisted_before_send(self):
        self.frame(seconds=11)
        self.frame()
        self.h.transport.failure = True
        from newsk.transport import TransportUnavailable
        with self.assertRaises(TransportUnavailable):
            self.frame()
        self.assertTrue(self.h.cp.data['context']['launcher_entry_tapped'])
        self.h.transport.failure = False
        self.h.e=self.h.make_engine()
        self.h.e.restore()
        for _ in range(4):
            self.frame(seconds=2)
        self.assertEqual(self.h.transport.taps.count((640,360)),1)


if __name__ == '__main__':
    unittest.main()

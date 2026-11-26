import threading
import unittest

from newsk.engine import Engine
from newsk.planner import Planner
from newsk.types import Observation
from test_engine import Clock, MemoryCheckpoint, Journal, Transport, Detector


class AccessoryOneTapTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.transport = Transport()
        self.cp = MemoryCheckpoint()
        self.journal = Journal()
        self.stop = threading.Event()
        self.p = Planner('accessory')
        self.e = self.make_engine()
        self.empty = Observation('sale', {'category': 1, 'selection': 'empty',
                                         'filter': True, 'select_6': True}, 'empty')

    def make_engine(self):
        return Engine(self.p, self.transport, Detector(), self.cp, self.journal,
                      self.stop, clock=self.clock, wall=self.clock)

    def step(self, obs, elapsed=1):
        self.clock.advance(elapsed)
        self.transport.obs = obs
        return self.e.step()

    def test_one_tap_then_sell_even_when_selection_is_delayed(self):
        self.step(self.empty)
        self.step(self.empty, 3.5)
        self.step(self.empty, .4)
        self.assertEqual(self.transport.taps, [(535, 443)])
        selected = Observation('sale', {'category': 1, 'selection': 'selected',
                                        'filter': True}, 'selected')
        self.step(selected, .4)
        self.assertIsNone(self.e.pending)
        self.step(selected)
        self.assertEqual(self.transport.taps, [(535, 443), (330, 646)])

    def test_timeout_does_not_repeat_same_bulk_selection(self):
        self.step(self.empty)
        self.step(self.empty, 5)
        self.step(self.empty, .2)
        self.assertEqual(self.transport.taps, [(535, 443)])
        self.assertIsNone(self.e.pending)
        self.assertEqual(self.p.ctx['accessory_stage'], 1)

    def test_old_pending_intent_does_not_retry_after_restart(self):
        self.step(self.empty)
        self.cp.data['pending']['action']['max_attempts'] = 2
        self.cp.data['pending']['action']['timeout'] = 3
        self.p = Planner('accessory')
        self.e = self.make_engine()
        self.e.restore()
        self.assertEqual(self.e.pending['action']['max_attempts'], 1)
        self.step(self.empty, 6)
        self.step(self.empty, .2)
        self.assertEqual(self.transport.taps, [(535, 443)])
        self.assertIsNone(self.e.pending)

    def test_other_grade_and_mode_keep_existing_attempt_limit(self):
        self.assertEqual(Planner('gear').plan(Observation('sale', {
            'category': 0, 'selection': 'empty', 'select_6': True})).max_attempts, 2)
        self.assertEqual(Planner('accessory').plan(Observation('sale', {
            'category': 1, 'selection': 'empty', 'filter': False,
            'select_5': True})).max_attempts, 2)

    def test_new_sale_batch_can_select_again(self):
        self.step(self.empty)
        selected = Observation('sale', {'category': 1, 'selection': 'selected',
                                        'filter': True}, 'selected')
        self.step(selected)
        self.step(selected)
        confirm = Observation('sale_confirm')
        self.step(confirm)
        self.step(confirm)
        self.step(self.empty)
        self.step(self.empty)
        self.step(self.empty)
        self.assertEqual(self.transport.taps.count((535,443)), 2)


if __name__ == '__main__':
    unittest.main()

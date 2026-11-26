import unittest

from newsk.planner import Planner
from newsk.types import Observation
import test_engine as base


class GemFilterTests(unittest.TestCase):
    def closed(self):
        return dict(gem_tab=True,awaken_filter=False,filter_menu=False,filter_choice=[])

    def opened(self):
        return dict(gem_tab=True,awaken_filter=False,filter_menu=True,filter_choice=[1115,280])

    def test_filter_text_not_arrow(self):
        a=Planner('gem_awaken').plan(Observation('equipment',self.closed()))
        self.assertEqual(a.xy,(1115,154))
        self.assertFalse(any(c.matches(Observation('equipment',self.closed())) for c in a.expected))
        self.assertTrue(any(c.matches(Observation('equipment',self.opened())) for c in a.expected))
        self.assertEqual(a.max_attempts,1)

    def test_wait_for_dropdown_then_select(self):
        h=base.EngineTests();h.setUp()
        h.p=Planner('gem_awaken');h.e=h.make_engine()
        h.step('equipment',**self.closed())
        h.step('equipment',1,**self.closed())
        h.step('equipment',1,**self.closed())
        self.assertEqual(h.transport.taps,[(1115,154)])
        self.assertIsNotNone(h.e.pending)
        h.step('equipment',.5,**self.opened())
        self.assertIsNone(h.e.pending)
        h.step('equipment',**self.opened())
        self.assertEqual(h.transport.taps,[(1115,154),(1115,280)])

    def test_old_arrow_pending_not_replayed(self):
        h=base.EngineTests();h.setUp()
        h.p=Planner('gem_awaken');h.e=h.make_engine()
        h.step('equipment',**self.closed())
        h.cp.data['pending']['action']['xy']=[1194,154]
        h.e=h.make_engine();h.e.restore()
        self.assertIsNone(h.e.pending)
        h.step('equipment',**self.opened())
        self.assertEqual(h.transport.taps,[(1115,154),(1115,280)])

    def test_strength_filter_keeps_text_coordinate(self):
        a=Planner('hero').plan(Observation('strength',dict(status='empty',four_star=False,grade_selector=True)))
        self.assertEqual(a.xy,(567,150))

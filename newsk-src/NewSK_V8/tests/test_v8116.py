"""Regression checks retained for scrolling and the new bottom-only traversal."""
import unittest
from newsk import workflows
from newsk.planner import Planner
from newsk.types import Observation, Wait
import test_engine as base

def page(value=100,token='a',gems=None):
    return Observation('equipment',dict(gem_tab=True,awaken_filter=True,filter_menu=False,
        awaken_tab=2,gems=gems or [],myth_action=True,list_token=token,
        awaken_page_signature=(bytes([value])*1344).hex()))

class AwakenScrollTests(unittest.TestCase):
    def test_scrolls_down_even_with_visible_target(self):
        p=Planner('gem_awaken')
        a=p.plan(page(gems=[dict(type='red',id='r',xy=[425,271],selected=False)]))
        self.assertEqual(a.event,'gem_scroll')
        self.assertEqual(a.xy,(500,535))
        self.assertEqual(a.data['end'],[500,315])

    def test_bottom_tolerates_hash_noise(self):
        p=Planner('gem_awaken')
        gems=[dict(type='red',id='r',xy=[425,271],selected=False)]
        for i in range(2):
            a=p.plan(page(100,'old'+str(i),gems))
            p.completed(a,page(102,'new'+str(i),gems))
        self.assertEqual(p.plan(page(101,'different',gems)).xy,(425,271))

    def test_movement_does_not_count_as_bottom(self):
        p=Planner('gem_awaken')
        a=p.plan(page(30,'a'));p.completed(a,page(70,'b'))
        self.assertEqual(p.ctx['bottom_hits'],0)

    def test_forward_oscillation_stops(self):
        p=Planner('gem_awaken')
        a=p.plan(page(30,'a'));p.completed(a,page(80,'b'))
        a=p.plan(page(80,'b'));p.completed(a,page(31,'c'))
        self.assertTrue(p.ctx['awaken_forward_cycle'])
        self.assertIsInstance(p.plan(page(31,'c')),Wait)

    def test_old_pending_scroll_migrates_without_resetting_counts(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_awaken')
        workflows.init(h.p.ctx);h.p.ctx['gem_counts']['blue']=4
        a=workflows.scroll(page(),(930,300,580),'gem_reset_scroll',up=True)
        h.cp.save(h.p.ctx,dict(action=a.dump(),attempt=1,sent_wall=h.clock()))
        h.e=h.make_engine();h.e.restore()
        self.assertIsNone(h.e.pending)
        self.assertEqual(h.p.ctx['gem_counts']['blue'],4)
        self.assertEqual(h.p.ctx['scroll_count'],0)
        self.assertIsNone(h.cp.data['pending'])

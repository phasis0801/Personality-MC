import unittest
from newsk import workflows
from newsk.planner import Planner
from newsk.types import Observation, Wait
import test_engine as base


def page(value=100,token='a',gems=None):
    return Observation('equipment',dict(gem_tab=True,awaken_filter=True,filter_menu=False,
        gems=gems or [],myth_action=True,list_token=token,
        awaken_page_signature=(bytes([value])*1344).hex()))


class AwakenScrollTests(unittest.TestCase):
    def test_visible_target_precedes_rewind(self):
        p=Planner('gem_awaken')
        a=p.plan(page(gems=[dict(type='red',id='r',xy=[425,271],selected=False)]))
        self.assertEqual(a.name,'균등 각성 대상 보석 선택')
        self.assertEqual(a.xy,(425,271))

    def test_rewind_tolerates_hash_noise_and_switches_direction(self):
        p=Planner('gem_awaken')
        for i in range(2):
            a=p.plan(page(100,'old'+str(i)))
            self.assertEqual(a.event,'gem_reset_scroll')
            self.assertEqual(a.xy,(500,315))
            p.completed(a,page(102,'new'+str(i)))
        a=p.plan(page(101,'different'))
        self.assertEqual(a.event,'gem_scroll')
        self.assertEqual(a.xy,(500,535))
        self.assertEqual(a.data['end'],[500,315])
        self.assertEqual(a.data['duration'],350)

    def test_movement_does_not_count_as_bottom(self):
        p=Planner('gem_awaken')
        a=p.plan(page(30,'a'))
        p.completed(a,page(70,'b'))
        self.assertEqual(p.ctx['bottom_hits'],0)

    def test_rewind_is_bounded_and_missing_prefix_is_not_exhaustion(self):
        p=Planner('gem_awaken')
        workflows.init(p.ctx)
        p.ctx['scroll_count']=12
        a=p.plan(page())
        self.assertEqual(a.event,'gem_scroll')
        self.assertTrue(p.ctx['awaken_partial_scan'])
        p.ctx['bottom_hits']=2
        self.assertIsInstance(p.plan(page()),Wait)
        self.assertTrue(p.ctx['scan_error'])
        self.assertEqual(p.ctx['gem_exhausted'],[])

    def test_rewind_oscillation_stops_reversing(self):
        p=Planner('gem_awaken')
        a=p.plan(page(30,'a'));p.completed(a,page(80,'b'))
        a=p.plan(page(80,'b'));p.completed(a,page(31,'c'))
        self.assertTrue(p.ctx['awaken_rewind_cycle'])
        self.assertEqual(p.plan(page(31,'c')).event,'gem_scroll')

    def test_material_scroll_does_not_pollute_inventory_counter(self):
        p=Planner('gem_awaken');workflows.init(p.ctx)
        p.ctx.update(gem_target={'type':'red','id':'r'},bottom_hits=1,scroll_count=7)
        o=Observation('gem_awakening',dict(material_count=0,materials=[],list_token='m',warning_ignore=True))
        a=p.plan(o)
        self.assertEqual(a.event,'material_scroll')
        p.completed(a,o);p.completed(a,o)
        self.assertTrue(p.ctx['material_bottom'])
        self.assertEqual(p.ctx['bottom_hits'],1)
        self.assertEqual(p.ctx['scroll_count'],7)

    def test_old_pending_scroll_migrates_without_resetting_counts(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_awaken')
        workflows.init(h.p.ctx)
        h.p.ctx['gem_counts']['blue']=4
        a=workflows.scroll(page(),(930,300,580),'gem_reset_scroll',up=True)
        h.cp.save(h.p.ctx,dict(action=a.dump(),attempt=1,sent_wall=h.clock()))
        h.e=h.make_engine();h.e.restore()
        self.assertIsNone(h.e.pending)
        self.assertEqual(h.p.ctx['gem_counts']['blue'],4)
        self.assertEqual(h.p.ctx['scroll_count'],0)
        self.assertIsNone(h.cp.data['pending'])

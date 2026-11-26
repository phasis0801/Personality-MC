import unittest
import numpy as np
from newsk import workflows
from newsk.advanced_vision import awakening_tab, AWAKEN_TAB_Y
from newsk.planner import Planner
from newsk.types import Observation, Wait

def gem(x,y,name='r',selected=False):
    return dict(xy=[x,y],id=name,type='red',selected=selected)

def inv(tab,**kw):
    f=dict(gem_tab=True,awaken_filter=True,awaken_tab=tab,gems=[],list_token='page')
    f.update(kw);return Observation('equipment',f)

class BottomRuleTests(unittest.TestCase):
    def test_tab_detection(self):
        for i,y in enumerate(AWAKEN_TAB_Y):
            im=np.zeros((720,1280,3),np.uint8)
            im[y-17:y+17,65:83]=(180,70,20)
            self.assertEqual(awakening_tab(im),i)

    def test_all_and_dark_are_never_scanned(self):
        for tab in (0,1):
            p=Planner('gem_awaken')
            a=p.plan(inv(tab,gems=[gem(425,271)]))
            self.assertEqual(a.xy,(140,305))
            self.assertEqual(a.event,'awaken_tab_changed')

    def test_bottom_right_in_last_row(self):
        p=Planner('gem_awaken');workflows.init(p.ctx)
        p.ctx.update(awaken_active_tab=2,bottom_hits=2)
        a=p.plan(inv(2,gems=[gem(812,270),gem(425,531),gem(812,527)]))
        self.assertEqual(a.xy,(812,527))
        self.assertEqual(p.ctx['gem_target']['tab'],2)

    def test_single_left_last_row(self):
        p=Planner('gem_awaken');workflows.init(p.ctx)
        p.ctx.update(awaken_active_tab=2,bottom_hits=2)
        self.assertEqual(p.plan(inv(2,gems=[gem(812,400),gem(425,531)])).xy,(425,531))

    def test_empty_tab_advance_and_no_unconfirmed_empty_skip(self):
        p=Planner('gem_awaken');workflows.init(p.ctx)
        p.ctx.update(awaken_active_tab=2,bottom_hits=2)
        self.assertIsInstance(p.plan(inv(2)),Wait)
        self.assertEqual(p.ctx.get('awaken_done_tabs',[]),[])
        p.plan(inv(2,awaken_empty=True))
        self.assertEqual(p.plan(inv(2)).xy,(140,354))

    def test_selected_third_material_cannot_authorize_commit(self):
        p=Planner('gem_awaken');p.ctx['gem_target']=gem(425,531)
        rows=[dict(xy=[940,y],selected=y!=213) for y in (213,366,519)]
        o=Observation('gem_awakening',dict(warning_ignore=True,material_count=2,materials=rows))
        self.assertIsInstance(p.plan(o),Wait)

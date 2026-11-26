"""Mode 9: selected empty card with a clipped top border."""
import unittest
from pathlib import Path
import cv2
from newsk.vision import Detector
from newsk.advanced_vision import selected_flat
from newsk.planner import Planner
from newsk.types import Observation
from test_v814 import account
import test_engine as base

ROOT=Path(__file__).parent/'fixtures'
def screen(name='last_screen'):
    return Detector().observe(cv2.imread(str(ROOT/('v817_'+name+'.png'))),'gem_register')

class GemSelectionTests(unittest.TestCase):
    def test_all_six_actual_stall_frames(self):
        for name in ['last_screen']+[f'recent_{i:02}_account' for i in range(1,6)]:
            with self.subTest(name=name):
                o=screen(name)
                self.assertEqual(o.facts['selected_flat'],[1060,262])
                self.assertTrue(o.facts['register_action'])
                self.assertTrue(o.facts['cells'][0]['selected'])
                p=Planner('gem_register');p.ctx.update(row=4,column=2)
                a=p.plan(o)
                self.assertEqual(a.name,'보석 등록 목록');self.assertEqual(a.xy,(980,651))
                self.assertEqual(a.kind,'navigation')
    def test_single_edge_not_enough(self):
        o=screen();im=o.image.copy()
        im[200:335,1225:1232]=0
        self.assertEqual(selected_flat(im,o.facts['cells']),[])
    def test_old_pending_selection_restores_and_opens_list(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register');h.p.ctx.update(row=4,column=2,registered=6)
        o=screen();f=dict(o.facts,selected_flat=[])
        a=h.p.plan(Observation('account',f));self.assertEqual(a.name,'빈 보석 칸 선택')
        h.cp.save(h.p.ctx,dict(action=a.dump(),attempt=1,sent_wall=h.clock()))
        h.e=h.make_engine();h.e.restore();self.assertIsNone(h.e.pending)
        h.step('account',**o.facts);self.assertEqual(h.transport.taps,[(980,651)])
        self.assertEqual(h.p.ctx['registered'],6)
    def test_retry_with_changed_page_hash_is_bounded(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register');h.e=h.make_engine()
        cells=[dict(id='target',red=True,xy=[396,265])]
        for i,t in enumerate((1,1,3,1,3)):
            h.step('account',t,**account(cells=cells,list_token=str(i)).facts)
        self.assertEqual(h.transport.taps,[(396,265),(396,265)])
        self.assertIsNone(h.e.pending);self.assertEqual(h.p.ctx['gem_unverified'],{'0:0':['target']})
        self.assertEqual(h.p.ctx['registered'],0)
    def test_changed_target_does_not_replay_stale_click(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register');h.e=h.make_engine()
        h.step('account',**account(cells=[dict(id='target',red=True,xy=[396,265])]).facts)
        h.step('account',4,**account(cells=[dict(id='target',red=True,xy=[396,405])]).facts)
        self.assertEqual(h.transport.taps,[(396,265)]);self.assertIsNone(h.e.pending)
        h.step('account',**account(cells=[dict(id='target',red=True,xy=[396,405])]).facts)
        self.assertEqual(h.transport.taps[-1],(396,405))

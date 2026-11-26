import unittest
import numpy as np
from unittest.mock import patch
from newsk.advanced_vision import awakening_materials, awakening_slot_count
from newsk.planner import Planner
from newsk.types import Observation, Wait
from newsk import workflows
import test_engine as base


def observation(count,selected=()):
    rows=[dict(xy=[940,y],selected=y in selected) for y in (213,366,519)]
    return Observation('gem_awakening',dict(warning_ignore=True,material_count=count,
        materials=rows,material_selection_consistent=len(selected)<=count))


class AwakeningMaterials(unittest.TestCase):
    def test_actual_border_geometry(self):
        image=np.zeros((720,1280,3),np.uint8)
        image[300:446,643:646]=(240,200,10)
        image[300:446,1221:1225]=(240,200,10)
        image[300:303,660:1208]=(240,200,10)
        rows=[dict(xy=[940,y],selected=False) for y in (213,366,519)]
        with patch('newsk.advanced_vision.materials',return_value=rows):
            self.assertEqual([m['selected'] for m in awakening_materials(image)],[False,True,False])

    def test_slot_needs_icon_and_frame(self):
        image=np.zeros((720,1280,3),np.uint8)
        image[325:415,177:277]=(255,0,255)
        self.assertEqual(awakening_slot_count(image),0)
        image[310:410,159:164]=(240,200,10)
        self.assertEqual(awakening_slot_count(image),1)
        image[325:415,414:514]=(255,0,255)
        self.assertEqual(awakening_slot_count(image),1)
        image[310:410,395:400]=(240,200,10)
        self.assertEqual(awakening_slot_count(image),2)

    def test_second_row_selected_not_toggled(self):
        p=Planner('gem_awaken');workflows.init(p.ctx)
        p.ctx.update(gem_target=dict(type='blue',id='b'),gem_seek='blue')
        a=p.plan(observation(1,(366,)))
        self.assertEqual(a.xy,(940,213))
        self.assertEqual(a.confirmations,2)
        self.assertEqual(a.event,'gem_material_selected')
        p.completed(a,observation(2,(213,366)))
        self.assertEqual(p.plan(observation(2,(213,366))).kind,'commit')
        self.assertIsInstance(p.plan(observation(1,(366,))),Wait)

    def test_first_row_then_second_and_confirmed_count_only(self):
        p=Planner('gem_awaken');workflows.init(p.ctx)
        p.ctx.update(gem_target=dict(type='red',id='r'),gem_seek='red')
        a=p.plan(observation(0))
        self.assertEqual(a.xy,(940,213))
        p.completed(a,observation(1,(213,)))
        a=p.plan(observation(1,(213,)))
        self.assertEqual(a.xy,(940,366))
        self.assertEqual(p.ctx['gem_counts'],dict(red=0,blue=0,green=0))

    def test_mismatched_selection_not_accepted_and_never_reclicked(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_awaken');h.e=h.make_engine()
        h.p.ctx.update(gem_target=dict(type='red',id='r'),gem_seek='red')
        h.step('gem_awakening',**observation(0).facts)
        h.step('gem_awakening',1,**observation(1,(366,)).facts)
        self.assertIsNotNone(h.e.pending)
        h.step('gem_awakening',6,**observation(1,(366,)).facts)
        self.assertEqual(h.transport.taps,[(940,213)])
        self.assertTrue(h.stop.is_set())
        self.assertIsNotNone(h.e.pending)

import unittest
from pathlib import Path
import cv2
from newsk.vision import Detector
from newsk.vision_core import strength_five_material
from newsk.planner import Planner
from newsk.types import Observation, Wait
import test_engine as base

FIXTURE=Path(__file__).parent/'fixtures'/'20261124-153846.png'

def ready(five):
    return Observation('strength',dict(status='ready',four_star=True,five_star_material=five))

class StrengthMaterialTests(unittest.TestCase):
    def test_real_off_lamp_and_simulated_on_lamp(self):
        img=cv2.imread(str(FIXTURE))
        self.assertIs(strength_five_material(img),False)
        self.assertIs(Detector().observe(img).facts['five_star_material'],False)
        # Transfer the actual illuminated 4-star lamp to the 5-star lamp.
        changed=img.copy()
        changed[487:522,685:720]=img[416:451,685:720]
        self.assertIs(strength_five_material(changed),True)

    def test_only_disable_checked_five_material_then_confirm(self):
        p=Planner('hero')
        a=p.plan(ready(True))
        self.assertEqual(a.xy,(702,504))
        self.assertEqual(a.max_attempts,1)
        self.assertFalse(a.expected[0].matches(ready(True)))
        self.assertTrue(a.expected[0].matches(ready(False)))
        self.assertEqual(p.plan(ready(False)).xy,(1040,646))
        self.assertIsInstance(p.plan(ready(None)),Wait)

    def test_no_material_rechecked_after_toggle(self):
        p=Planner('hero')
        o=Observation('strength',dict(status='no_material',four_star=True,five_star_material=True))
        self.assertEqual(p.plan(o).xy,(702,504))
        o.facts['five_star_material']=False
        self.assertEqual(p.plan(o).xy,(360,93))

    def test_toggle_waits_for_two_receipts(self):
        h=base.EngineTests();h.setUp()
        h.step('strength',**ready(True).facts)
        h.step('strength',1,**ready(False).facts)
        self.assertEqual(h.transport.taps,[(702,504)])
        h.step('strength',1,**ready(False).facts)
        h.step('strength',1,**ready(False).facts)
        self.assertEqual(h.transport.taps,[(702,504),(1040,646)])

    def test_legacy_open_confirmation_is_not_approved(self):
        h=base.EngineTests();h.setUp()
        h.p.ctx.update(phase='strength',armed='strength')
        h.cp.save(h.p.ctx,None)
        h.e=h.make_engine();h.e.restore()
        h.step('strength_confirm')
        self.assertEqual(h.transport.taps,[(520,625)])

    def test_other_target_grade_does_not_toggle_material(self):
        p=Planner('hero')
        a=p.plan(Observation('strength',dict(four_star=False,five_star_filter=True,five_star_material=True)))
        self.assertEqual(a.xy,(567,150))

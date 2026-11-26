import unittest
from unittest.mock import Mock, patch
import numpy as np

from newsk import workflows
from newsk.advanced_vision import gem_warning_ignore
from newsk.advisor import Advisor
from newsk.planner import Planner
from newsk.types import Observation, Wait, A, C
import test_engine as base


class WarningIgnoreTests(unittest.TestCase):
    def setUp(self):
        self.p=Planner('gem_awaken')
        workflows.init(self.p.ctx)
        self.p.ctx.update(gem_seek='red',gem_target={'type':'red','id':'r','xy':[425,271]})

    def obs(self,on,count=0):
        return Observation('gem_awakening',dict(warning_ignore=on,material_count=count,
            materials=[{'xy':[940,216],'selected':count>=1},
                       {'xy':[940,369],'selected':count>=2}]))

    def test_off_first_then_two_materials_then_commit(self):
        self.assertEqual(self.p.plan(self.obs(False)).xy,(1145,112))
        self.assertEqual(self.p.plan(self.obs(True)).xy,(940,216))
        self.assertEqual(self.p.plan(self.obs(True,1)).xy,(940,369))
        self.assertEqual(self.p.plan(self.obs(True,2)).kind,'commit')

    def test_unknown_switch_waits(self):
        self.assertIsInstance(self.p.plan(self.obs(None)),Wait)
        self.assertEqual(self.p.plan(self.obs(False,2)).name,'경고 무시 켜기')

    def test_toggle_lamp_classification(self):
        image=np.zeros((720,1280,3),np.uint8)
        self.assertIs(gem_warning_ignore(image),False)
        image[103:122,1081:1100]=(220,190,20)
        self.assertIs(gem_warning_ignore(image),True)
        image[103:122,1081:1100]=(100,100,100)
        self.assertIsNone(gem_warning_ignore(image))

    def test_bottom_selection_overrides_old_color_counts(self):
        self.p.ctx.update(awaken_active_tab=2,bottom_hits=2,gem_target={},gem_counts={'red':4,'blue':1,'green':3})
        o=Observation('equipment',dict(gem_tab=True,awaken_filter=True,awaken_tab=2,gems=[
            dict(type='blue',id='b',xy=[425,271],selected=False),
            dict(type='red',id='r',xy=[812,271],selected=False)]))
        self.assertEqual(self.p.plan(o).xy,(812,271))


class AIWatchdogTests(unittest.TestCase):
    def test_repeated_navigation_requests_diagnosis(self):
        h=base.EngineTests();h.setUp()
        o=Observation('equipment',{},'same',np.zeros((720,1280,3),np.uint8))
        a=A('scroll',500,535,o,C('equipment'))
        for _ in range(8):h.e._finish(a,o)
        advisor=Mock();advisor.poll.return_value=None
        h.e.advisor=advisor
        h.transport.obs=o
        h.clock.advance(1)
        h.e.step()
        advisor.request.assert_called()

    def test_advisor_logs_disabled_and_deduplicates(self):
        logs=[]
        a=Advisor(enabled=False,log=logs.append)
        o=Observation('unknown')
        self.assertFalse(a.request(o,'hero','auto',False))
        self.assertFalse(a.request(o,'hero','auto',False))
        self.assertEqual(len(logs),1)
        self.assertIn('비활성화',logs[0])

    def test_advisor_logs_sent_request(self):
        logs=[]
        a=Advisor(key='test',enabled=True,log=logs.append)
        o=Observation('unknown',image=np.zeros((20,30,3),np.uint8),fingerprint='a')
        with patch('threading.Thread'):
            self.assertTrue(a.request(o,'hero','auto',False))
        self.assertTrue(any('AI API 요청 시작' in s for s in logs))

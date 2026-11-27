import copy
import threading
import unittest
import urllib.error
from unittest.mock import patch
import numpy as np
from newsk.advisor import Advisor
from newsk.planner import Planner
from newsk.types import Observation, C
from newsk import workflows
import test_engine as base

class NewCases(unittest.TestCase):
    def setUp(self):
        self.h=base.EngineTests(); self.h.setUp()
    def test_repeat_animation_retries_even_with_different_token(self):
        h=self.h;h.step('summon_result',result_token='a');h.step('summon_result',3,result_token='b');h.step('summon_result',.1,result_token='c')
        self.assertEqual(h.transport.taps,[(150,672),(150,672)])
        h.step('purchase_repeat');self.assertIsNone(h.e.pending)
    def test_legacy_repeat_checkpoint_migrates(self):
        h=self.h;h.step('summon_result',result_token='a');h.cp.data['pending']['action']['source']['facts']={'result_token':'a'}
        h.e=h.make_engine();h.e.restore();h.step('summon_result',3,result_token='b');h.step('summon_result',.1,result_token='c')
        self.assertEqual(len(h.transport.taps),2)
    def test_five_star_opens_selector_and_only_detected_option_clicked(self):
        p=Planner('hero');p.ctx['phase']='strength'
        a=p.plan(Observation('strength',{'four_star':False,'five_star_filter':True}));self.assertEqual(a.xy,(567,150))
        a=p.plan(Observation('strength',{'four_star':False,'four_star_option':[565,220]}));self.assertEqual(a.xy,(565,220));self.assertEqual(a.expected[0],C('strength',four_star=True))
        self.assertFalse(hasattr(p.plan(Observation('strength',{'four_star':False})), 'xy'))
    def test_gem_redirect_quarantines_without_count_or_replay(self):
        h=self.h;h.p=Planner('gem_register');workflows.init(h.p.ctx);h.p.ctx.update(armed='registration',gem_cell={'id':'target','xy':[396,447]});h.e=h.make_engine()
        h.step('registration_confirm');self.assertEqual(len(h.transport.taps),1)
        f=dict(row=1,column=0,gem_tab=True,grouped=False,selected_flat=[396,265],occupied_action=False,list_token='other')
        h.step('account',31,**f);h.step('account',.5,**f)
        self.assertIsNone(h.e.pending);self.assertEqual(h.p.ctx['registered'],0);self.assertEqual(h.p.ctx['gem_unverified'],{'0:0':['target']});self.assertEqual(len(h.transport.taps),1)
        h.p.ctx.update(reset_scroll=False,bottom_hits=0)
        o=Observation('account',dict(f,row=0,cells=[{'id':'target','red':True,'xy':[396,447]},{'id':'next','red':True,'xy':[728,447]}]))
        self.assertEqual(h.p.plan(o).xy,(728,447))
    def test_unresolved_confirmation_not_replayed(self):
        h=self.h;h.p=Planner('gem_register');h.p.ctx.update(armed='registration',gem_cell={'id':'target','xy':[396,447]});h.e=h.make_engine()
        h.step('registration_confirm');h.step('registration_confirm',31);h.step('registration_confirm',31)
        self.assertIsNotNone(h.e.pending);self.assertEqual(len(h.transport.taps),1)
    def test_503_backoff_same_frame_with_cap(self):
        now=[100.];logs=[]
        def fail(_):raise urllib.error.HTTPError('https://example.com',503,'busy',{},None)
        a=Advisor(key='test',enabled=True,sender=fail,clock=lambda:now[0],log=logs.append)
        o=Observation('unknown',fingerprint='same',image=np.zeros((30,30,3),np.uint8))
        def request():
            with patch('threading.Thread') as t:
                accepted=a.request(o,'hero','',False)
                if accepted:t.call_args.kwargs['target']()
                return accepted
        self.assertTrue(request())
        for wait in (2,4,8):
            self.assertFalse(request());now[0]+=wait;self.assertTrue(request())
        # Four primary attempts plus exactly one alternate model request, not one per retry.
        now[0]+=100;self.assertFalse(request());self.assertEqual(len(a.calls),5)

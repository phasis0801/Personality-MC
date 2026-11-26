import unittest
import urllib.error
from unittest.mock import patch
import numpy as np

from newsk import workflows
from newsk.advisor import Advisor
from newsk.planner import Planner
from newsk.types import Observation, Wait
from test_system import response


def account(level=80,token='a',row=0):
    return Observation('account',dict(row=row,column=0,selected_grid=[362,245],
        equipment_tab=True,grouped=True,list_token=token,
        scroll_text_signature=(bytes([level])*1440).hex(),
        right_cards=[dict(xy=[1060,320],red=True,selected=False,empty=False)]))


class ScrollProbeTests(unittest.TestCase):
    def test_five_uncertain_stalls_then_shorter_same_direction(self):
        p=Planner('breakthrough')
        for i in range(5):
            a=workflows.scroll(account(80+i,str(i)),(1190,349,581),'account_scroll')
            self.assertNotIn('scroll_probe_v8126',a.data)
            p.completed(a,account(85+i,str(i+1)))
        a=workflows.prepare_scroll(p,workflows.scroll(account(85,'6'),(1190,349,581),'account_scroll'))
        self.assertTrue(a.data['scroll_probe_v8126'])
        self.assertEqual(a.xy,(1190,581))
        self.assertEqual(a.data['end'],[1190,454])
        p.completed(a,account(90,'7'))
        self.assertIsInstance(workflows.prepare_scroll(p,workflows.scroll(account(90,'7'),(1190,349,581),'account_scroll')),Wait)

    def test_movement_resets_probe_and_scope_isolated(self):
        p=Planner('breakthrough')
        for i in range(5):
            a=workflows.scroll(account(80,str(i)),(1190,349,581),'account_scroll')
            p.completed(a,account(85,str(i+1)))
        other=workflows.prepare_scroll(p,workflows.scroll(account(row=1),(1190,349,581),'account_scroll'))
        self.assertNotIn('scroll_probe_v8126',other.data)
        a=workflows.prepare_scroll(p,workflows.scroll(account(85),(1190,349,581),'account_scroll'))
        p.completed(a,account(150,'new'))
        self.assertEqual(p.ctx['scroll_guard_v8126']['stalls'],0)
        self.assertFalse(p.ctx['scroll_guard_v8126']['probe_failed'])

    def test_true_bottom_does_not_wait_for_five(self):
        p=Planner('gem_awaken')
        f=dict(gem_tab=True,awaken_filter=True,awaken_tab=3,filter_menu=False,
               gems=[dict(xy=[812,546],type='red',id='a',selected=False)],
               awaken_bottom_gap=17)
        a=p.plan(Observation('equipment',f))
        self.assertEqual(a.event,'gem_selected')
        self.assertEqual(p.ctx['awaken_bottom_tabs'],[3])
        f['awaken_bottom_gap']=0
        p.completed(p.plan(Observation('gem_awaken_result')),Observation('equipment',f))
        self.assertEqual(p.plan(Observation('equipment',f)).event,'gem_selected')


def error(code):
    return urllib.error.HTTPError('https://example.invalid',code,'test',None,None)


class ModelFallbackTests(unittest.TestCase):
    def req(self,a,fp='a'):
        o=Observation('unknown',fingerprint=fp,image=np.zeros((20,30,3),np.uint8))
        with patch('threading.Thread') as thread:
            r=a.request(o,'hero','',False)
            if r:thread.call_args.kwargs['target']()
        return r

    def test_503_one_fallback_counts_both_and_temporarily_sticks(self):
        sent=[];clock=[100.]
        def sender(payload):
            sent.append(payload['model'])
            if len(sent)==1:raise error(503)
            return response()
        a=Advisor(key='test',enabled=True,max_per_hour=4,sender=sender,clock=lambda:clock[0])
        self.assertTrue(self.req(a))
        self.assertEqual(sent,['gpt-4.1-mini','gpt-4.1-nano'])
        self.assertEqual(len(a.calls),2)
        self.assertIsNotNone(a.poll())
        clock[0]+=61
        self.assertTrue(self.req(a,'b'))
        self.assertEqual(sent[-1],'gpt-4.1-nano')
        clock[0]+=300
        self.assertTrue(self.req(a,'c'))
        self.assertEqual(sent[-1],'gpt-4.1-mini')

    def test_503_no_budget_does_not_switch(self):
        sent=[]
        def sender(p):sent.append(p['model']);raise error(503)
        a=Advisor(key='test',enabled=True,max_per_hour=1,sender=sender)
        self.req(a)
        self.assertEqual(len(sent),1)
        self.assertIsNone(a.fallback_model)

    def test_429_never_switches(self):
        sent=[]
        def sender(p):sent.append(p['model']);raise error(429)
        a=Advisor(key='test',enabled=True,sender=sender)
        self.req(a)
        self.assertEqual(sent,['gpt-4.1-mini'])

    def test_gemini_503_uses_same_provider_and_stops_after_two_failures(self):
        sent=[]
        def sender(p):sent.append(p['model']);raise error(503)
        a=Advisor(key='test',enabled=True,provider='gemini',sender=sender)
        self.req(a)
        self.assertEqual(sent,['gemini-4-hydrogen','gemini-3.5-flash-lite'])
        self.assertEqual(len(a.calls),2)
        self.assertIsNone(a.fallback_model)
        self.assertIsNotNone(a.retry_at)

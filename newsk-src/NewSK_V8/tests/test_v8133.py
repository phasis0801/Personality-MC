import tempfile
import unittest
import urllib.error
from pathlib import Path
import numpy as np

from newsk.watchdog import Lease,read_lease,decision
from newsk.runtime_policy import speed_config,input_delay,Repetition,next_mode,report
from newsk.types import A,C,Observation
from newsk.planner import Planner
from newsk.advisor import Advisor
from newsk.credentials import KeyStore
from test_credentials import codec
import test_engine as base

class RuntimeTests(unittest.TestCase):
    def test_watchdog_active_only_and_limit(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'lease.json'
            clock=base.Clock()
            lease=Lease(path,clock)
            lease.arm(True);self.assertEqual(read_lease(path),(True,100.))
            clock.advance(3);lease.beat()
            self.assertEqual(read_lease(path),(True,103.))
            self.assertEqual(decision(True,103,False,283,0),'restart')
            self.assertEqual(decision(True,103,True,104,2),'stop')
            lease.disarm()
            self.assertEqual(decision(False,103,True,500,0),'exit')

    def test_speed_defaults_and_adaptive_safe_transition(self):
        cfg=speed_config({},'hero')
        a=A('strength',100,100,Observation('strength'),C('strength_confirm'))
        self.assertEqual(input_delay(a,cfg),.5)
        cfg['adaptive']=True
        self.assertEqual(input_delay(a,cfg),.05)
        b=A('select',100,100,Observation('strength'),C('strength',selected=True))
        self.assertEqual(input_delay(b,cfg),.5)
        self.assertEqual(speed_config({},'gem_register')['general'],.25)
        self.assertRaises(ValueError,speed_config,{'hero':{'drag':0}},'hero')

    def test_navigation_repeat_and_commit_reset(self):
        r=Repetition();obs=Observation('shop')
        a=A('one',100,100,obs,C('shop'))
        b=A('two',200,100,obs,C('shop'))
        for i in range(9):self.assertFalse(r.record((a,b)[i%2],obs))
        self.assertTrue(r.record(b,obs))
        commit=A('buy',100,100,obs,C('summon_result'),kind='commit')
        self.assertFalse(r.record(commit,obs))
        self.assertFalse(r.record(a,obs))

    def test_chain_rules_and_report(self):
        self.assertEqual(next_mode({'next_modes':{'hero':'gem'}},'hero'),'gem')
        self.assertEqual(next_mode({'next_modes':{'hero':'hero'}},'hero'),'')
        h=base.EngineTests();h.setUp()
        h.e.summon_stats.record()
        with tempfile.TemporaryDirectory() as d:
            p,data=report(h.e,d)
            self.assertTrue(p.exists());self.assertEqual(data['summons'],1)
            self.assertEqual(data['ruby_estimate'],200)
            self.assertIsNone(data['verified_game_relaunch_rate'])

    def test_encrypted_login_storage_separate(self):
        with tempfile.TemporaryDirectory() as d:
            store=KeyStore(d,codec)
            store.save('game_login','{"id":"dummy","password":"dummy-password"}')
            store.save('openai','test-key')
            self.assertNotIn(b'dummy-password',store.path('game_login').read_bytes())
            self.assertIn('dummy-password',store.load('game_login'))
            self.assertEqual(store.load('openai'),'test-key')

    def test_memory_threshold_and_frozen_screen_do_not_use_unknown_component(self):
        h=base.EngineTests();h.setUp()
        h.p=Planner('soul_auto');h.e=h.make_engine()
        h.e.runtime={'freeze_seconds':60,'memory_limit_mb':1024}
        h.transport.restart_verified_game=lambda *_:self.fail('unverified component restart')
        obs=Observation('unknown',image=np.zeros((720,1280,3),np.uint8))
        self.assertFalse(h.e._health_check(obs))
        h.clock.advance(120);self.assertFalse(h.e._health_check(obs))

class AdvisorRuntimeTests(unittest.TestCase):
    def test_cooldown_after_two_rate_errors(self):
        clock=base.Clock()
        a=Advisor(key='main',sub_provider='gemini',sub_key='sub',clock=clock)
        error=urllib.error.HTTPError('https://example.invalid',429,'test',None,None)
        a.note_slot('main',error);self.assertEqual(a.slot_until['main'],0)
        a.note_slot('main',error);self.assertEqual(a.slot_until['main'],400)
        a.note_slot('main');self.assertEqual(a.slot_until['main'],0)

    def test_history_excludes_login_unknown_and_limits_frames(self):
        a=Advisor(key='test')
        img=np.zeros((720,1280,3),np.uint8)
        a.set_history([{'action':'test','state':'shop'}],
                      [('unknown',img),('shop',img),('equipment',img),('home',img)])
        self.assertEqual([s for s,_ in a.recent_frames],['shop','equipment'])
        payload=a.payload(Observation('home',image=img),'hero','',False)
        self.assertEqual(len(payload['input'][0]['content']),4)
        self.assertIn('recent_actions',payload['input'][0]['content'][0]['text'])

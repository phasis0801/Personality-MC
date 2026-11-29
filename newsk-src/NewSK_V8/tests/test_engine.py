import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from newsk.engine import Engine
from newsk.planner import Planner
from newsk.storage import Checkpoint
from newsk.transport import TransportUnavailable
from newsk.types import Observation, Action, C, Wait

class Clock:
    def __init__(self):self.now=100.
    def __call__(self):return self.now
    def advance(self,t=1):self.now+=t

class MemoryCheckpoint:
    def __init__(self):self.data=None;self.writes=0;self.fail=False
    def load(self):return copy.deepcopy(self.data)
    def save(self,context,pending):
        if self.fail:raise OSError('disk full')
        self.writes+=1;self.data=copy.deepcopy({'context':context,'pending':pending})

class Journal:
    def __init__(self):self.events=[];self.snapshots=0
    def event(self,*args,**kw):self.events.append((args,kw))
    def remember(self,o):pass
    def snapshot(self,*args):self.snapshots+=1

class Transport:
    def __init__(self):self.obs=Observation('summon_result',{},'frame1');self.taps=[];self.failure=False;self.read_failure=False
    def capture(self):
        if self.read_failure:raise TransportUnavailable('offline')
        return self.obs
    def tap(self,*xy):
        self.taps.append(xy)
        if self.failure:raise TransportUnavailable('uncertain timeout')
    def reconnect(self):pass

class Detector:
    def observe(self,img,mode):return img

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.clock=Clock();self.transport=Transport();self.cp=MemoryCheckpoint();self.journal=Journal();self.stop=threading.Event()
        self.p=Planner('hero')
        self.e=self.make_engine()
    def make_engine(self):
        return Engine(self.p,self.transport,Detector(),self.cp,self.journal,self.stop,clock=self.clock,wall=self.clock)
    def step(self,state=None,advance=1,**facts):
        self.clock.advance(advance)
        if state:self.transport.obs=Observation(state,facts,'frame'+str(self.clock.now))
        return self.e.step()

    def test_missing_repeat_click_pauses_without_replaying_navigation(self):
        self.step('summon_result');self.step('summon_result',3)
        self.assertEqual(self.transport.taps,[(150,672)])
        self.assertTrue(self.stop.is_set());self.assertIsNotNone(self.e.pending)
        self.stop.clear()
        self.step('purchase_repeat');self.assertIsNone(self.e.pending)
        self.step();self.assertEqual(self.transport.taps,[(150,672),(760,621)])

    def test_delayed_purchase_not_repeated_and_late_receipt_resumes(self):
        self.step('purchase_repeat')
        for _ in range(100):self.step('purchase_repeat',31)
        self.assertEqual(len(self.transport.taps),1)
        self.assertIsNotNone(self.e.pending)
        self.step('summon_result');self.assertIsNone(self.e.pending)
        self.step();self.assertEqual(self.transport.taps[-1],(150,672))

    def test_timeout_after_touch_keeps_intent_for_restart(self):
        self.transport.failure=True
        with self.assertRaises(TransportUnavailable):self.step('purchase_repeat')
        self.assertIsNotNone(self.cp.data['pending'])
        self.transport.failure=False
        self.e=self.make_engine();self.e.restore()
        self.step('purchase_repeat',100);self.step('purchase_repeat',100)
        self.assertEqual(len(self.transport.taps),1)
        self.step('summon_result');self.assertIsNone(self.e.pending)

    def test_persisted_checkpoint_restore_no_duplicate_sale(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.p=Planner('gear');self.p.ctx.update(phase='sell',armed='sale')
            self.cp=Checkpoint(tmp,'127.0.0.1:21503','gear');self.e=self.make_engine()
            self.step('sale_confirm')
            self.p=Planner('gear');self.e=self.make_engine();self.e.restore()
            self.step('sale_confirm',100);self.assertEqual(len(self.transport.taps),1)
            self.step('sale_done');self.assertIsNotNone(self.e.pending)
            self.step('sale_done');self.assertIsNone(self.e.pending)
            self.assertEqual(self.p.ctx['sale_batches'],1)

    def test_checkpoint_write_failure_prevents_touch(self):
        self.cp.fail=True
        with self.assertRaises(OSError):self.step('purchase_repeat')
        self.assertEqual(self.transport.taps,[])

    def test_animation_does_not_prevent_verified_redirect(self):
        self.step('summon_result')
        self.step('hero',4);self.step('hero',.2)
        self.assertIsNone(self.e.pending)
        self.assertEqual(self.e.recoveries,1)

    def test_unknown_never_discards_pending_transaction(self):
        self.step('purchase_repeat')
        for _ in range(8):self.step('unknown',100)
        self.assertIsNotNone(self.e.pending);self.assertEqual(len(self.transport.taps),1)

    def test_two_frames_must_be_consecutive(self):
        self.p=Planner('gear');self.p.ctx.update(phase='sell',armed='sale');self.e=self.make_engine()
        self.step('sale_confirm');self.step('sale_done');self.step('unknown')
        self.step('sale_done');self.assertIsNotNone(self.e.pending)
        self.step('sale_done');self.assertIsNone(self.e.pending)

    def test_stop_before_step_sends_nothing(self):
        self.stop.set()
        with self.assertRaises(InterruptedError):self.e.step()
        self.assertEqual(self.transport.taps,[])

    def test_stop_during_reconnect_exits_cleanly(self):
        self.transport.read_failure=True
        def reconnect(): self.stop.set();raise InterruptedError()
        self.transport.reconnect=reconnect
        self.e.run();self.assertEqual(self.transport.taps,[])

    def test_navigation_retry_exhaustion_advances_empty_selection(self):
        self.transport.obs=Observation('strength',{'status':'empty','four_star':True},'same')
        self.step();self.step(advance=3);self.step(advance=.1)
        self.assertEqual(len(self.transport.taps),2)
        self.step(advance=3);self.step(advance=.1)
        self.assertEqual(self.p.ctx['phase'],'fusion');self.assertIsNone(self.e.pending)

    def test_nonlocal_never_satisfies_commit_receipt(self):
        self.step('purchase_repeat');self.transport.obs=Observation('summon_result',local=False)
        self.step(advance=100);self.assertIsNotNone(self.e.pending)
        self.assertEqual(len(self.transport.taps),1)

    def test_nonlocal_commit_send_rejected(self):
        a=Action('bad',(1,1),C('unknown'),kind='commit')
        with self.assertRaises(RuntimeError):self.e._send(a,Observation('unknown',local=False))
        self.assertEqual(self.transport.taps,[])

    def test_changed_sale_selection_is_not_retried_as_old_selection(self):
        self.p=Planner('gear');self.e=self.make_engine()
        self.step('sale',category=0,selection='selected')
        self.step('sale',4,category=3,selection='selected')
        self.step('sale',1,category=3,selection='selected')
        self.step('sale',1,category=3,selection='selected')
        self.assertEqual(len(self.transport.taps),1)
        self.assertIsNone(self.e.pending)

    def test_soul_uses_fast_dialog_and_adaptive_purchase(self):
        self.p=Planner('soul');self.e=self.make_engine()
        self.assertEqual(self.step('summon_result'),.05)
        self.assertEqual(self.step('purchase_repeat'),0)
        self.assertEqual(self.step('purchase_repeat'),.05)
        self.assertIsNotNone(self.e.pending)

    def test_ai_retry_requires_unchanged_unknown_screen_and_no_pending(self):
        import numpy as np
        from newsk.advisor import Advice
        from unittest.mock import Mock
        decision=Advice('connection_notice','network',.99,True,False,'재시도',640,500)
        image=np.zeros((720,1280,3),np.uint8)
        self.e.stable=2
        advisor=Mock();advisor.allow_retry.return_value=True;self.e.advisor=advisor
        for state,pending,delta,expected in [('unknown',None,0,1),('unknown',{'action':{}},0,0),
                                            ('sale_confirm',None,0,0),('unknown',None,100,0)]:
            with self.subTest(state=state,pending=pending,delta=delta):
                before=len(self.transport.taps);self.e.pending=pending
                advisor.poll.return_value=(decision,image)
                self.e._ai(Observation(state,image=image+delta))
                self.assertEqual(len(self.transport.taps)-before,expected)

    def test_long_run_six_summon_modes_with_periodic_lost_navigation(self):
        # 12,000 complete purchases, 48,000+ observed steps; no wall-time sleeps or game writes.
        for mode in ('hero','soul','exclusive','accessory','gear','gem'):
            self.p=Planner(mode);self.transport=Transport();self.cp=MemoryCheckpoint();self.journal=Journal();self.e=self.make_engine()
            count=0
            for cycle in range(2000):
                self.step('summon_result')
                if cycle%97==0:
                    before=len(self.transport.taps)
                    self.step('summon_result',3)
                    self.assertTrue(self.stop.is_set())
                    self.assertEqual(len(self.transport.taps),before)
                    # User resumes only after the delayed dialog is visible.
                    self.stop.clear()
                self.step('purchase_repeat');self.step('purchase_repeat')
                count+=1
                if cycle%137==0:
                    self.step('purchase_repeat',40)
                self.step('summon_result')
            buys=sum(xy==(760,621) for xy in self.transport.taps)
            self.assertEqual(buys,count,mode)
            self.assertEqual(sum(xy==(150,672) for xy in self.transport.taps),count,mode)
            self.assertIsNone(self.e.pending)
            self.assertLess(len(json.dumps(self.cp.data)),2500)

import threading
import unittest
from unittest.mock import Mock
from newsk import workflows
from newsk.planner import Planner
from newsk.transport import Adb
import test_engine as base
from test_v814 import account

class GemDirectionTests(unittest.TestCase):
    def test_exact_adb_command_and_scaling(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register')
        adb=Adb(threading.Event(),path='adb',device='127.0.0.1:21513')
        adb.command=Mock();h.transport=adb;h.e=h.make_engine()
        for size,coords in [((1280,720),('820','582','820','348')),((1920,1080),('1230','873','1230','522'))]:
            adb.size=size;obs=account();a=h.p.plan(obs)
            h.e._send(a,obs)
            adb.command.assert_called_with('-s','127.0.0.1:21513','shell','input','swipe',*coords,'300',timeout=5)
        self.assertTrue(any(args[0]=='swipe' and kw['start']==[820,582] and kw['end']==[820,348] for args,kw in h.journal.events))

    def test_wrong_direction_blocked_before_touch_or_checkpoint(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register');h.e=h.make_engine()
        h.transport.swipe=Mock();obs=account()
        wrong=workflows.scroll(obs,(820,348,582),'account_scroll',up=True)
        with self.assertRaisesRegex(RuntimeError,'역방향'):h.e._send(wrong,obs)
        h.transport.swipe.assert_not_called();self.assertIsNone(h.cp.data)

    def test_previous_v814_checkpoint_drops_reversed_swipe(self):
        h=base.EngineTests();h.setUp();h.p=Planner('gem_register');workflows.init(h.p.ctx)
        h.p.ctx.update(gem_down_scan_v814=True,bottom_hits=1,scroll_count=3)
        a=workflows.scroll(account(),(820,348,582),'account_scroll',up=True)
        h.cp.save(h.p.ctx,dict(action=a.dump(),attempt=1,sent_wall=h.clock()))
        h.e=h.make_engine();h.e.restore()
        self.assertIsNone(h.e.pending);self.assertIsNone(h.cp.data['pending'])
        self.assertEqual(h.p.ctx['bottom_hits'],0)
        self.assertEqual(h.p.plan(account()).xy,(820,582))

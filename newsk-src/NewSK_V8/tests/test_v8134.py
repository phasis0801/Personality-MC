import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from newsk.watchdog import Lease,read_lease,decision
from newsk.planner import Planner
import test_engine as base

class ShopRecoveryTests(unittest.TestCase):
    def harness(self):
        h=base.EngineTests();h.setUp();h.p=Planner('soul_auto');h.e=h.make_engine();return h

    def test_relaunch_direct_shop_reconciles_old_purchase_once(self):
        h=self.harness()
        h.step('purchase_repeat',soul_purchase=True)
        h.p.ctx.update(soul_relaunch_pending=True,launcher_entry_pending=True,
                       launcher_last_wall=h.clock(),summon_next='buy')
        h.e._save(force=True)
        # Reproduce the supplied diagnostic: old commit restored, shop visible.
        h.e=h.make_engine();h.e.restore()
        h.step('shop',180,tab=0,offer_soul_auto=True)
        self.assertEqual(h.transport.taps,[(760,621)])
        h.step('shop',1,tab=0,offer_soul_auto=True)
        self.assertEqual(h.transport.taps,[(760,621),(830,535)])
        self.assertEqual(h.p.ctx['soul_unverified'],1)
        self.assertNotIn('soul_relaunch_pending',h.p.ctx)
        self.assertNotIn('launcher_entry_pending',h.p.ctx)
        self.assertEqual(h.e.summon_stats.snapshot()['total'],0)
        h.step('purchase_first',soul_purchase=True)
        h.step('purchase_first',soul_purchase=True)
        self.assertEqual(h.transport.taps[-1],(785,666))
        self.assertEqual(h.p.ctx['soul_unverified'],1)

    def test_shop_without_relaunch_does_not_discard_pending(self):
        h=self.harness();h.step('purchase_repeat',soul_purchase=True)
        for _ in range(3):h.step('shop',40,tab=0,offer_soul_auto=True)
        self.assertEqual(h.transport.taps,[(760,621)])
        self.assertEqual(h.e.pending['action']['kind'],'commit')
        self.assertNotIn('soul_unverified',h.p.ctx)

    def test_wrong_shop_tab_never_reconciles(self):
        h=self.harness();h.step('purchase_repeat',soul_purchase=True)
        h.p.ctx['soul_relaunch_pending']=True
        for _ in range(3):h.step('shop',40,tab=2,offer_soul_auto=False)
        self.assertEqual(h.transport.taps,[(760,621)])
        self.assertEqual(h.e.pending['action']['kind'],'commit')

class LeaseRegressionTests(unittest.TestCase):
    def test_heartbeat_permission_error_nonfatal_and_recovers(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'lease.json';clock=base.Clock();lease=Lease(p,clock)
            self.assertTrue(lease.arm(True))
            clock.advance(3)
            with patch('pathlib.Path.open',side_effect=PermissionError(5,'sharing denied')):
                self.assertFalse(lease.beat())
            self.assertEqual(read_lease(p),(True,100.))
            clock.advance(3);self.assertTrue(lease.beat())
            self.assertEqual(read_lease(p),(True,106.))

    def test_no_file_replace_and_partial_tail(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'lease.json';clock=base.Clock();lease=Lease(p,clock)
            with patch('newsk.watchdog.os.replace',side_effect=PermissionError(5,'sharing denied')):
                self.assertTrue(lease.arm(True))
                clock.advance(3);self.assertTrue(lease.beat())
            with p.open('ab') as f:f.write(b'{"active":')
            self.assertEqual(read_lease(p),(True,103.))
            clock.advance(3);self.assertTrue(lease.beat())
            self.assertEqual(read_lease(p),(True,106.))
            self.assertTrue(lease.disarm())
            self.assertEqual(read_lease(p),(False,0))
            self.assertTrue(lease.arm(True))
            self.assertEqual(read_lease(p),(True,106.))

    def test_unreadable_lease_does_not_trigger_restart(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'lease.json';lease=Lease(p,base.Clock());lease.arm(True)
            with patch('pathlib.Path.open',side_effect=PermissionError(5,'sharing denied')):
                active,last=read_lease(p)
            self.assertIsNone(active)
            self.assertEqual(decision(active,last,False,1000,0),'wait')

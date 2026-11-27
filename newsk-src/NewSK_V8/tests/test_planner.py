import unittest
from newsk.planner import Planner
from newsk.types import Observation, Action, Wait, MODES


def O(state, **facts): return Observation(state,facts,state)

def finish(p,a,o):
    assert isinstance(a,Action),a
    assert any(c.matches(o) for c in a.expected),(a,o)
    p.completed(a,o)
    return p.plan(o)


class PlannerTests(unittest.TestCase):
    def test_every_mode_unknown_waits(self):
        for mode in MODES:
            for s in ('unknown','alert'):
                self.assertIsInstance(Planner(mode).plan(O(s)),Wait)

    def test_hero_overflow_strength_then_fusion_returns_to_summon(self):
        p=Planner('hero')
        a=p.plan(O('hero_overflow'))
        for o in [O('summon_result'),O('shop'),O('home'),O('hero'),O('multi'),O('fusion',empty=True),
                  O('strength',status='empty',four_star=True),O('strength',status='ready',four_star=True,five_star_material=False),
                  O('strength_confirm'),O('strength_result'),O('strength',status='no_material',four_star=True,five_star_material=False),
                  O('fusion',empty=False),O('fusion_confirm'),O('fusion_open_all'),O('fusion_result'),
                  O('hero'),O('home'),O('shop',tab=0,offer_hero=True),O('purchase_first'),O('summon_result')]:
            a=finish(p,a,o)
        self.assertEqual(a.name,'한번 더 좌표 클릭')
        self.assertEqual(p.ctx['phase'],'summon')

    def test_fusion_redirect_after_commit_does_not_start_another_batch(self):
        for target in ('hero','multi'):
            p=Planner('hero');p.ctx.update(phase='fusion',armed='fusion')
            a=p.plan(O('fusion_confirm')); a=finish(p,a,O(target))
            self.assertEqual(p.ctx['phase'],'return')
            self.assertNotEqual(a.kind,'commit')
            self.assertIn(a.name,('다중관리 닫기','홈으로 이동'))

    def test_strength_no_material_and_fusion_no_heroes(self):
        p=Planner('hero')
        a=p.plan(O('strength_shortage'));self.assertEqual(p.ctx['phase'],'fusion')
        a=finish(p,a,O('strength',four_star=True,status='empty'))
        self.assertEqual(a.name,'다중 합성 탭')
        p.plan(O('fusion_no_heroes'));self.assertEqual(p.ctx['phase'],'return')

    def test_strength_empty_waits_two_full_timeouts_before_advancing(self):
        p=Planner('hero');a=p.plan(O('strength',four_star=True,status='empty'))
        self.assertEqual(a.timeout,3);self.assertEqual(a.max_attempts,2)
        self.assertEqual(p.ctx['phase'],'strength')
        p.timed_out(a,O('strength',four_star=True,status='empty'))
        self.assertEqual(p.ctx['phase'],'fusion')

    def test_unarmed_destructive_modals_cancel(self):
        for mode,state in [('hero','strength_confirm'),('hero','fusion_confirm'),
                           ('gear','sale_confirm'),('register','registration_confirm')]:
            a=Planner(mode).plan(O(state))
            self.assertEqual(a.kind,'navigation')
            self.assertIn('취소',a.name)

    def test_summon_fixed_coordinates_and_delays(self):
        for mode in ('hero','soul','exclusive','accessory','gear','gem'):
            p=Planner(mode);a=p.plan(O('summon_result'))
            self.assertEqual(a.xy,(150,672));self.assertEqual(a.delay,.05)
            a=finish(p,a,O('purchase_repeat'))
            self.assertEqual(a.xy,(760,621));self.assertEqual(a.kind,'commit')
            self.assertEqual(a.delay,.05)
            a=finish(p,a,O('summon_result'));self.assertEqual(a.xy,(150,672))

    def test_soul_does_not_buy_general_shop_offer(self):
        self.assertIsInstance(Planner('soul').plan(O('purchase_first')),Wait)

    def test_accessory_normal_six_then_all_five(self):
        p=Planner('accessory')
        o=O('sale',category=1,selection='empty',filter=True,select_6=True,select_5=True)
        a=p.plan(o);self.assertEqual(a.xy,(535,443))
        a=finish(p,a,O('sale',category=1,selection='selected',filter=True))
        a=finish(p,a,O('sale_confirm'));self.assertEqual(a.kind,'commit')
        a=finish(p,a,O('sale_done'));self.assertEqual(p.ctx['sale_batches'],1)
        a=finish(p,a,o);p.timed_out(a,o)
        self.assertEqual(p.ctx['accessory_stage'],1)
        a=p.plan(o);self.assertEqual(a.name,'일반 장신구 필터 변경')
        o2=O('sale',category=1,selection='empty',filter=False,select_5=True)
        a=finish(p,a,o2);self.assertEqual(a.xy,(398,443))
        p.timed_out(a,o2);self.assertEqual(p.ctx['phase'],'return')
        self.assertEqual(p.plan(o2).name,'홈으로 이동')

    def test_gear_gem_exclusive_selection_and_sale_finish(self):
        for mode,cat,x,facts in [('gear',0,535,{'select_6':True}),
           ('gem',2,398,{'select_5':True}),('exclusive',3,535,{'select_normal':True})]:
            p=Planner(mode);o=O('sale',category=cat,selection='empty',**facts)
            a=p.plan(o);self.assertEqual(a.xy,(x,443))
            a=finish(p,a,O('sale',category=cat,selection='selected'))
            a=finish(p,a,O('sale_confirm'));self.assertEqual(a.kind,'commit')
            self.assertTrue(any(c.matches(O('sale',category=cat,selection='empty')) for c in a.expected))
            finish(p,a,O('sale_done'));self.assertEqual(p.ctx['sale_batches'],1)

    def test_override_sale_star_limits(self):
        for mode,cat,x,opts in [('gear',0,398,{'gear_limit':5}),('gem',2,535,{'gem_limit':6})]:
            a=Planner(mode,**opts).plan(O('sale',category=cat,selection='empty',select_5=True,select_6=True))
            self.assertEqual(a.xy[0],x)

    def test_wrong_sale_tab_selected_waits(self):
        a=Planner('gear').plan(O('sale',category=3,selection='selected'))
        self.assertIsInstance(a,Wait);self.assertTrue(a.protected)

    def test_empty_inventory_full_cycle_does_not_loop_endlessly(self):
        p=Planner('gear');o=O('sale',category=0,selection='empty',select_6=True)
        for i in range(2):
            p.plan(O('equipment_full'));a=p.plan(o);p.timed_out(a,o)
        self.assertEqual(p.ctx['phase'],'blocked_full');self.assertIsInstance(p.plan(o),Wait)

    def test_registration_empty_slot_only_and_complete_cursor(self):
        p=Planner('register')
        for row in range(11):
            for column in range(10):
                a=p.plan(O('account',row=row,column=column,equipment_tab=True,grid_dots=[]))
                self.assertIsInstance(a,Wait)
        a=p.plan(O('account',row=10,column=9,equipment_tab=True,grid_dots=[]))
        self.assertTrue(a.completed)

    def test_registration_slot_selection_and_transaction(self):
        p=Planner('register');p.ctx.update(grid=[254,245])
        base=dict(row=0,column=0,equipment_tab=True,selected_grid=[254,245],empty_slots=[2],selected_slot=0)
        a=p.plan(O('account',**base));self.assertEqual(p.ctx['slot'],2)
        base.update(selected_slot=2,register_action=True)
        a=finish(p,a,O('account',**base));self.assertEqual(a.name,'등록 장비 목록 열기')
        a=finish(p,a,O('registration_candidates',candidate_selected=False))
        a=finish(p,a,O('registration_candidates',candidate_selected=True,register_button=True))
        a=finish(p,a,O('registration_confirm'));self.assertEqual(a.kind,'commit')
        base.update(filled_2=True,empty_slots=[])
        a=finish(p,a,O('account',**base));self.assertEqual(p.ctx['registered'],1)
        self.assertIsInstance(a,Wait)

    def test_sweep_cycle_and_blocked_dungeon(self):
        p=Planner('sweep');a=p.plan(O('sweep_start'))
        a=finish(p,a,O('sweep_confirm'));self.assertEqual(a.xy,(760,620));self.assertEqual(a.kind,'commit')
        a=finish(p,a,O('sweep_reward'));self.assertEqual(p.ctx['sweeps'],1)
        a=finish(p,a,O('sweep_start'));self.assertEqual(a.name,'소탕 열기')
        self.assertIsInstance(p.plan(O('sweep_blocked')),Wait)

    def test_nonlocal_observation_cannot_authorize(self):
        for mode in MODES:
            o=O('sweep_confirm');o.local=False
            self.assertIsInstance(Planner(mode).plan(o),Wait)

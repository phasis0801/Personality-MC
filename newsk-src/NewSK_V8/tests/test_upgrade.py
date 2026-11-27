"""8.1 regression cases from the user's screenshots and interrupted transactions."""
import copy
import unittest
from pathlib import Path
import cv2
import numpy as np
from newsk.vision import Detector
from newsk.planner import Planner
from newsk.types import Observation,Action,Wait,C,A
from newsk.advisor import Advisor,Advice
from newsk import workflows
import test_engine as engine_base

ROOT=Path(__file__).parent/'fixtures'
def screen(stamp,mode='breakthrough'):
    return Detector().observe(cv2.imread(str(ROOT/('new_20261125-'+stamp+'.png'))),mode)
def o(s,**facts):return Observation(s,facts,'test')

class Screens(unittest.TestCase):
    def test_server_disconnect_real_report(self):
        im=cv2.imread(str(ROOT/'network_soul.png'))
        for mode in ('soul','hero','register','gem_awaken','breakthrough'):
            self.assertEqual(Detector().observe(im,mode).state,'network_error')
    def test_evolution_one_or_two_cards(self):
        a=screen('081140');b=screen('081239')
        self.assertEqual(a.state,'evolution_choice');self.assertEqual(b.state,'evolution_choice')
        self.assertGreater(a.facts['evolve_xy'][0],600)
        self.assertLess(b.facts['evolve_xy'][0],600)
        self.assertFalse(a.facts['conversion_visible']);self.assertTrue(b.facts['conversion_visible'])
    def test_gem_view_on_off_and_positive_receipt(self):
        a=screen('075708','gem_register');b=screen('075720','gem_register');c=screen('075800','gem_register')
        self.assertTrue(a.facts['grouped']);self.assertFalse(b.facts['grouped']);self.assertFalse(c.facts['grouped'])
        self.assertEqual(sum(x['red'] for x in b.facts['cells']),2)
        self.assertEqual(sum(x['red'] for x in c.facts['cells']),1)
        self.assertEqual(c.facts['selected_flat'],[396,265]);self.assertTrue(c.facts['occupied_action'])
    def test_gem_material_warning_and_two_slots(self):
        self.assertEqual(screen('080249','gem_awaken').facts['material_count'],0)
        self.assertEqual(screen('080321','gem_awaken').facts['material_count'],2)
        self.assertEqual(screen('080303','gem_awaken').state,'material_warning')
        self.assertEqual(screen('080335','gem_awaken').state,'gem_awaken_result')
    def test_breakthrough_material_count_and_changed_receipt(self):
        self.assertEqual(screen('081105').facts['material_count'],0)
        full=screen('081110');self.assertEqual(full.facts['material_count'],5)
        self.assertTrue(all(m['selected'] for m in full.facts['materials']))
        before,after=screen('081100'),screen('081115')
        self.assertEqual(before.facts['action'],'transcend');self.assertEqual(after.facts['action'],'myth')
        self.assertNotEqual(before.facts['slot_token'],after.facts['slot_token'])
    def test_equipment_enhancement_and_confirmation(self):
        self.assertEqual(screen('081246').state,'evolution_prep')
        self.assertEqual(screen('081334').facts['action'],'enhance')
        self.assertEqual(screen('081343').state,'equipment_enhance')
        self.assertFalse(screen('081343').facts['gold_on']);self.assertTrue(screen('081343').facts['gold_off'])
        self.assertEqual(screen('081349').state,'gold_confirm')
    def test_inventory_stat_categories_and_selection(self):
        a=screen('080148','gem_awaken');b=screen('080227','gem_awaken')
        self.assertEqual([x['type'] for x in a.facts['gems']].count('blue'),3)
        self.assertEqual([x['type'] for x in a.facts['gems']].count('green'),3)
        self.assertTrue(b.facts['awaken_filter']);self.assertEqual(b.facts['selected_gem'],[425,271])
    def test_blank_never_authorizes_new_modes(self):
        for mode in ('gem_register','gem_awaken','breakthrough'):
            obs=Detector().observe(np.zeros((720,1280,3),np.uint8),mode)
            self.assertIsInstance(Planner(mode).plan(obs),Wait)

class ForegroundReceipt(unittest.TestCase):
    def test_sparkling_background_does_not_acknowledge_new_result(self):
        from newsk.advanced_vision import result_token
        im=cv2.imread(str(ROOT/'20261124-153703.png'));changed=im.copy()
        changed[300:450,300:500]=255-changed[300:450,300:500]
        self.assertEqual(result_token(im),result_token(changed))
        changed[286:326,126:260]=0
        self.assertNotEqual(result_token(im),result_token(changed))

class Workflows(unittest.TestCase):
    def test_all_inventory_summons_skip_first_buy_and_resume_cleanup(self):
        for mode in ('hero','exclusive','accessory','gear','gem'):
            with self.subTest(mode=mode):
                p=Planner(mode,fast=True)
                first=p.plan(o('purchase_first'));self.assertEqual(first.kind,'commit')
                full=o('hero_overflow' if mode=='hero' else 'equipment_full')
                self.assertTrue(any(e.matches(full) for e in first.expected))
                p.completed(first,full)
                skip=p.plan(full);self.assertEqual(skip.event,'summon_skipped')
                p.completed(skip,o('purchase_first'))
                cancel=p.plan(o('purchase_first'));self.assertEqual(cancel.kind,'navigation')
                self.assertEqual(cancel.xy,(500,666))
                self.assertEqual(p.ctx['skipped_summons'],1)
                self.assertEqual(p.ctx['phase'],'strength' if mode=='hero' else 'sell')
                restored=Planner(mode,context=copy.deepcopy(p.ctx),fast=True)
                self.assertEqual(restored.plan(o('purchase_first')).kind,'navigation')
                self.assertEqual(restored.plan(o('shop')).xy,(1184,40))
                self.assertEqual(restored.plan(o('home')).xy,(55,643))
                if mode!='hero':
                    restored.ctx['sale_batches']=1;restored.sale_exhausted(o('sale'))
                    if mode=='accessory':restored.sale_exhausted(o('sale'))
                    self.assertEqual(restored.ctx['phase'],'return')
                    self.assertEqual(restored.plan(o('purchase_first')).kind,'commit')

    def test_full_hero_inventory_at_first_purchase(self):
        p=Planner('hero');a=p.plan(o('hero_overflow'))
        self.assertTrue(any(e.matches(o('purchase_first')) for e in a.expected))
        p.completed(a,o('purchase_first'))
        a=p.plan(o('purchase_first'));self.assertEqual(a.xy,(500,666));self.assertEqual(a.kind,'navigation')
        p.completed(a,o('shop'));self.assertEqual(p.plan(o('shop')).xy,(1184,40))
    def test_full_gear_inventory_at_first_purchase(self):
        p=Planner('gear');p.plan(o('equipment_full'))
        self.assertEqual(p.plan(o('purchase_first')).xy,(500,666))
    def test_old_fast_setting_cannot_bypass_new_input_delays(self):
        for mode in ('hero','soul','exclusive','accessory','gear','gem'):
            p=Planner(mode,fast=True);a=p.plan(o('summon_result'))
            self.assertEqual(a.kind,'navigation');self.assertNotIn('gesture',a.data)
            self.assertEqual(a.delay,.05)
            b=p.plan(o('purchase_repeat'))
            self.assertEqual(b.delay,.05);self.assertEqual(b.kind,'commit')
    def test_equipment_register_enables_grouped_view(self):
        p=Planner('register');a=p.plan(o('account',equipment_tab=True,grouped=False))
        self.assertEqual(a.xy,(750,107));self.assertTrue(a.expected[0].facts['grouped'])
    def test_gem_register_disables_grouped_view(self):
        p=Planner('gem_register');a=p.plan(screen('075708','gem_register'))
        self.assertEqual(a.xy,(750,107));self.assertFalse(a.expected[0].facts['grouped'])
    def test_real_gem_registration_flow(self):
        p=Planner('gem_register');p.ctx['reset_scroll']=False;a=p.plan(screen('075720','gem_register'))
        self.assertTrue(a.expected[0].matches(screen('075751','gem_register')))
        a=p.plan(screen('075751','gem_register'));p.completed(a,screen('075759','gem_register'))
        self.assertEqual(p.ctx['armed'],'registration')
        a=p.plan(screen('075759','gem_register'));self.assertEqual(a.kind,'commit')
        self.assertTrue(a.expected[0].matches(screen('075800','gem_register')))
        p.completed(a,screen('075800','gem_register'));self.assertEqual(p.ctx['registered'],1)
        a=p.plan(screen('075800','gem_register'));self.assertEqual(a.xy,(396,545))
    def test_new_collection_checks_visible_slots_without_rewind(self):
        p=Planner('gem_register');obs=screen('075720','gem_register')
        a=p.plan(obs);self.assertEqual(a.expected[0].states,('registration_candidates',))
        self.assertNotIn('gesture',a.data);self.assertFalse(p.ctx['reset_scroll'])

    def test_scroll_requires_two_unchanged_observations_at_end(self):
        p=Planner('gem_register');workflows.init(p.ctx);p.ctx['reset_scroll']=False
        obs=o('account',gem_tab=True,grouped=False,row=0,column=0,cells=[],list_token='bottom')
        for _ in range(2):
            a=p.plan(obs);self.assertEqual(a.data['gesture'],'swipe');p.completed(a,obs)
        self.assertIsInstance(p.plan(obs),Wait);self.assertEqual(p.ctx['column'],1)
    def test_scroll_changes_not_mistaken_for_end(self):
        p=Planner('gem_register');workflows.init(p.ctx);p.ctx['reset_scroll']=False
        for i in range(5):
            before=o('account',gem_tab=True,grouped=False,row=0,column=0,cells=[],list_token=str(i))
            a=p.plan(before);after=copy.deepcopy(before);after.facts['list_token']=str(i+1);p.completed(a,after)
        self.assertEqual(p.ctx['bottom_hits'],0);self.assertEqual(p.ctx['column'],0)
    def test_breakthrough_real_material_then_evolution(self):
        p=Planner('breakthrough');p.ctx.update(row=1,column=0,grid=[362,245],reset_scroll=False)
        a=p.plan(screen('081100'));self.assertEqual(a.xy,(1150,651));self.assertEqual(p.ctx['slot'],1)
        a=p.plan(screen('081110'));self.assertEqual(a.xy,(930,648));p.completed(a,screen('081110'))
        a=p.plan(screen('081110'));self.assertEqual(a.kind,'commit');self.assertEqual(a.event,'transcended')
        p.completed(a,screen('081115'));a=p.plan(screen('081115'))
        self.assertEqual(a.xy,(1150,651));self.assertEqual(p.ctx['upgrade_stage'],'evolve')
        for stamp in ('081140','081239'):
            a=p.plan(screen(stamp));self.assertEqual(a.expected[0].states,('evolution_prep',))
            self.assertEqual(a.xy,tuple(screen(stamp).facts['evolve_xy']))
    def test_fewer_than_five_materials_allowed(self):
        p=Planner('breakthrough');workflows.init(p.ctx);p.ctx.update(grid=[362,245],slot=1,material_bottom=True)
        a=p.plan(o('transcend',material_count=2,materials=[]));self.assertEqual(a.event,'transcend_ready')
        p.completed(a,o('transcend',material_count=2));self.assertEqual(p.plan(o('transcend',material_count=2)).kind,'commit')
    def test_no_material_skips_without_start(self):
        p=Planner('breakthrough');workflows.init(p.ctx);p.ctx.update(grid=[362,245],slot=1,material_bottom=True)
        a=p.plan(o('transcend',material_count=0,materials=[]));self.assertEqual(a.kind,'navigation');self.assertEqual(a.xy,(40,40))
    def test_evolve_then_gold_same_selection(self):
        p=Planner('breakthrough');workflows.init(p.ctx)
        p.ctx.update(row=1,column=2,grid=[471,245],slot=0,upgrade_stage='evolve')
        a=p.plan(screen('081246'));self.assertEqual(a.kind,'commit');p.completed(a,screen('081334'))
        a=p.plan(screen('081334'));self.assertEqual(a.xy,(1150,651))
        a=p.plan(screen('081343'));self.assertEqual(a.xy,(350,41))
        a=p.plan(o('equipment_enhance',gold_on=True,gold_off=False));p.completed(a,screen('081349'))
        self.assertEqual(p.ctx['armed'],'gold')
        a=p.plan(screen('081349'));self.assertEqual(a.kind,'commit');self.assertEqual(a.xy,(760,655))
        p.completed(a,screen('081334'));self.assertEqual(p.ctx['upgrade_stage'],'scan')
        self.assertIn('0:0',p.ctx['touched']);self.assertIn(screen('081334').facts['slot_key'],p.ctx['touched_keys'])
    def test_never_gold_enhance_different_item(self):
        p=Planner('breakthrough');workflows.init(p.ctx)
        p.ctx.update(row=1,column=0,grid=[362,245],slot=1,upgrade_stage='gold')
        self.assertIsInstance(p.plan(screen('081334')),Wait)
        obs=screen('081115');obs.facts.update(action='enhance',selected_slot=2)
        self.assertIsInstance(p.plan(obs),Wait)
    def test_evolution_never_falls_back_to_conversion(self):
        p=Planner('breakthrough');workflows.init(p.ctx);p.ctx.update(grid=[362,245],slot=1,upgrade_stage='evolve')
        self.assertIsInstance(p.plan(o('evolution_choice',evolve_xy=[],conversion_visible=True)),Wait)
    def test_persistent_red_badge_not_reprocessed(self):
        p=Planner('breakthrough');workflows.init(p.ctx);p.ctx.update(row=1,column=0,grid=[362,245],slot=1,reset_scroll=False)
        f=screen('081115').facts;workflows.mark_upgrade(p.ctx,f)
        a=p.plan(screen('081115'));self.assertEqual(a.xy,(1060,545))
    def test_gem_bottom_order_not_color_count(self):
        p=Planner('gem_awaken');workflows.init(p.ctx)
        p.ctx.update(awaken_active_tab=2,bottom_hits=2,gem_counts={'red':20,'blue':0,'green':0})
        obs=o('equipment',gem_tab=True,awaken_filter=True,awaken_tab=2,myth_action=True,gems=[
            {'type':k,'xy':[400,240+i*130],'id':k,'selected':False} for i,k in enumerate(('blue','green','red'))])
        a=p.plan(obs);self.assertEqual(a.xy,(400,500))

    def test_gem_warning_then_result_and_rotate(self):
        p=Planner('gem_awaken');workflows.init(p.ctx)
        p.ctx.update(awaken_active_tab=2,gem_target={'type':'green','id':'x','xy':[425,271]})
        first=screen('080249','gem_awaken')
        self.assertIs(first.facts['warning_ignore'],False)
        a=p.plan(first);self.assertEqual(a.name,'경고 무시 켜기')
        first.facts['warning_ignore']=True
        a=p.plan(first);self.assertEqual(a.event,'gem_material_selected')
        a=p.plan(screen('080303','gem_awaken'));self.assertEqual(a.xy,(640,533))
        full=screen('080321','gem_awaken');full.facts['warning_ignore']=True
        # Real occupancy and material selection are checked by detector tests;
        # require both chosen rows before authorizing the final command.
        rows=sorted(full.facts['materials'],key=lambda m:m['xy'][1])
        if len(rows)>=2:
            for i,m in enumerate(rows):m['selected']=i<2
            full.facts['material_selection_consistent']=True
            a=p.plan(full);self.assertEqual(a.kind,'commit')
            p.completed(a,screen('080335','gem_awaken'));self.assertEqual(p.ctx['gem_counts']['green'],1)
        a=p.plan(screen('080335','gem_awaken'));p.completed(a,screen('080227','gem_awaken'))
        self.assertEqual(p.ctx['gem_target'],{});self.assertEqual(p.ctx['bottom_hits'],0)

    def test_empty_tab_moves_to_next_category(self):
        p=Planner('gem_awaken');workflows.init(p.ctx)
        p.ctx.update(awaken_active_tab=2,bottom_hits=2)
        p.plan(o('equipment',gem_tab=True,awaken_filter=True,awaken_tab=2,awaken_empty=True,gems=[]))
        self.assertIn(2,p.ctx['awaken_done_tabs'])
        self.assertEqual(p.plan(o('equipment',gem_tab=True,awaken_filter=True,awaken_tab=2)).xy,(140,354))

class AIRecovery(unittest.TestCase):
    def test_action_choices_and_resource_guard(self):
        a=Advisor(recovery=True)
        for action,label,x,y in [('back','뒤로',40,40),('home','홈',1184,40),('close_popup','닫기',640,550),('resume_workflow','',0,0)]:
            d=Advice('known_screen','복구',.99,False,False,label,x,y,action)
            self.assertEqual(a.recovery_choice(d),action)
            self.assertEqual(a.recovery_choice(d,True),'wait')
            d=Advice('known_screen','비용',.99,False,True,label,x,y,action)
            self.assertEqual(a.recovery_choice(d),'wait')
    def test_two_button_network_yes_supported(self):
        a=Advisor(recovery=True);d=Advice('connection_notice','서버',.99,False,False,'예',760,562,'retry_connection')
        self.assertEqual(a.recovery_choice(d,True),'retry_connection')

class TransactionRegressions(unittest.TestCase):
    setUp = engine_base.EngineTests.setUp
    make_engine = engine_base.EngineTests.make_engine
    step = engine_base.EngineTests.step
    def send_legacy_burst(self):
        # Only an old release's pending intent uses burst semantics in 8.1.2.
        obs=self.transport.obs
        a=A('legacy burst',150,672,obs,C('summon_result'),kind='commit',event='summon_bought',
            data={'gesture':'burst','second':[760,621],'require_transition':True,
                  'result_token':obs.facts.get('result_token','')})
        self.e._send(a,obs)

    def test_fast_result_background_change_without_card_change_keeps_waiting(self):
        self.p.fast=True;self.transport.burst=lambda a,b:self.transport.taps.extend([a,b])
        self.transport.obs=Observation('summon_result',{'result_token':'same cards'},'background1')
        self.send_legacy_burst();self.clock.advance(1)
        self.transport.obs=Observation('summon_result',{'result_token':'same cards'},'background2')
        self.e.step();self.assertIsNotNone(self.e.pending);self.assertEqual(len(self.transport.taps),2)
    def test_ai_back_is_checkpointed_and_destination_verified(self):
        image=np.zeros((720,1280,3),np.uint8)
        advisor=Advisor(recovery=True);advisor.result=(Advice('known_screen','뒤로 복귀',.99,False,False,'뒤로',40,40,'back'),image)
        self.e.advisor=advisor;self.e.stable=2
        self.e._ai(Observation('unknown',image=image))
        self.assertIsNotNone(self.cp.data['pending']);self.assertEqual(self.transport.taps,[(40,40)])
        self.step('home');self.assertIsNone(self.e.pending)

    def test_network_interruption_preserves_uncertain_commit(self):
        self.step('purchase_repeat');pending=copy.deepcopy(self.e.pending)
        self.step('network_error');self.assertEqual(self.e.pending['action'],pending['action'])
        self.assertEqual(self.transport.taps[-1],(760,562))
        self.step('summon_result');self.assertIsNone(self.e.pending)
    def test_burst_unchanged_result_not_accepted_as_receipt(self):
        self.p.fast=True
        self.transport.burst=lambda first,second:self.transport.taps.extend([tuple(first),tuple(second)])
        self.transport.obs=o('summon_result');self.send_legacy_burst()
        self.clock.advance(1);self.e.step();self.assertIsNotNone(self.e.pending)
        self.assertEqual(len(self.transport.taps),2)
        self.transport.obs=Observation('summon_result',{},'new result');self.clock.advance(1);self.e.step()
        self.assertIsNone(self.e.pending)
    def test_burst_restart_never_resends_purchase(self):
        self.p.fast=True;self.transport.burst=lambda a,b:self.transport.taps.extend([tuple(a),tuple(b)])
        self.send_legacy_burst();self.e=self.make_engine();self.e.restore()
        self.transport.obs.fingerprint=self.e.pending['source_fingerprint']
        for _ in range(5):self.clock.advance(31);self.e.step()
        self.assertEqual(len(self.transport.taps),2)
    def test_burst_checkpoint_failure_sends_nothing(self):
        self.p.fast=True;self.cp.fail=True
        self.transport.burst=lambda a,b:self.transport.taps.extend([a,b])
        with self.assertRaises(OSError):self.send_legacy_burst()
        self.assertEqual(self.transport.taps,[])

if __name__=='__main__':unittest.main()

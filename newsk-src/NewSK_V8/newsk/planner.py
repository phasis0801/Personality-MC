"""One observed screen -> at most one action. No blocking procedural loops."""
from .types import A, C, Wait
from . import workflows
from .vision_core import REGISTER_ROWS, REGISTER_COLS, REG_RIGHT

EQUIPMENT = {'exclusive': (0, 3, (830, 680)), 'accessory': (1, 1, (830, 625)),
             'gear': (2, 0, (830, 455)), 'gem': (2, 2, (830, 680))}
SUMMON_SCREENS = {'summon_result', 'purchase_repeat', 'purchase_first', 'summon_skip'}


def at(name, x, screenshot_y, obs, *expected, **kwargs):
    """Convert the original screenshot's 32 px emulator header exactly once."""
    return A(name, x, screenshot_y - 32, obs, *expected, **kwargs)


class Planner:
    def __init__(self, mode, gear_limit=6, gem_limit=5, context=None, fast=False):
        if mode not in ('hero', 'soul', *EQUIPMENT, 'register', 'sweep', 'gem_register', 'gem_awaken', 'breakthrough', 'soul_auto'):
            raise ValueError('알 수 없는 기능')
        if gear_limit not in (5, 6) or gem_limit not in (5, 6):
            raise ValueError('판매 등급은 5 또는 6이어야 합니다.')
        self.mode, self.gear_limit, self.gem_limit = mode, gear_limit, gem_limit
        self.fast = False  # 8.1.2: legacy setting must not enable unpaced burst input.
        self.ctx = context if context is not None else {
            'phase': 'auto', 'armed': '', 'summon_next': 'repeat',
            'accessory_stage': 0, 'sale_batches': 0, 'empty_cycles': 0,
            'row': 0, 'column': 0, 'grid': [], 'slot': -1, 'visited': [],
            'registered': 0, 'sweeps': 0, 'inputs': 0,
        }

    def plan(self, obs):
        s = obs.state
        if self.ctx.get('scan_error'):
            return Wait('목록 스크롤이 수렴하지 않습니다. 화면 확인 후 진행 위치 초기화가 필요합니다.', protected=True)
        if self.ctx.get('phase') == 'done':
            return Wait('등록작 완료: 보이는 110개 탭 검사 완료', completed=True)
        if self.ctx.get('phase') == 'blocked_full':
            return Wait('판매할 대상 없이 공간 부족이 반복됩니다. 인벤토리 정리 후 새 작업을 시작하세요.', protected=True)
        if s in ('unknown', 'alert'):
            return Wait('화면 갱신 / 알려지지 않은 알림 확인 중')
        if not obs.local:
            return Wait('AI 의견 확인 중: 실제 동작은 로컬 화면 검증 후 진행')
        if self.mode == 'gem_register':
            return workflows.prepare_scroll(self, workflows.gem_registration(self, obs))
        if self.mode == 'gem_awaken':
            return workflows.prepare_scroll(self, workflows.gem_awakening(self, obs))
        if self.mode == 'breakthrough':
            return workflows.prepare_scroll(self, workflows.breakthrough(self, obs))
        if s == 'network_error':
            return A('서버 연결 재시도', 760, 562, obs, C('summon_result','purchase_repeat','shop','home'), timeout=5)
        if self.mode in ('hero','soul','soul_auto',*EQUIPMENT):
            guard=self.summon_capacity_guard(obs)
            if guard is not None:return guard
        if self.mode == 'soul_auto':
            return self.soul_auto(obs)
        if self.mode == 'register':
            return self.registration(obs)
        if self.mode == 'sweep':
            return self.sweep(obs)
        if self.ctx['phase'] == 'auto':
            if self.mode == 'hero' and s in ('strength', 'strength_confirm', 'strength_result', 'strength_shortage'):
                self.ctx['phase'] = 'strength'
            elif self.mode == 'hero' and s in ('fusion', 'fusion_confirm', 'fusion_open_all', 'fusion_result', 'fusion_no_heroes', 'hero', 'multi'):
                self.ctx['phase'] = 'fusion'
            elif self.mode in EQUIPMENT and s in ('sale', 'sale_confirm', 'sale_done', 'sale_shortage', 'equipment', 'hero'):
                self.ctx['phase'] = 'sell'
                if self.mode == 'accessory' and obs.facts.get('filter') is False:
                    self.ctx['accessory_stage'] = 1
            else:
                self.ctx['phase'] = 'summon'
        if self.mode == 'soul' and s in ('hero_inventory_full','hero_overflow','equipment_full'):
            return Wait('단순 소환 반복: 인벤토리 부족. 정리 후 다시 시작하세요.', protected=True)
        guard = self.inventory_guard(obs)
        if guard is not None:
            return guard
        if s == 'summon_skip':
            return at('소환 연출 SKIP', 1232, 81, obs,
                      C('summon_result', 'hero_overflow', 'hero_inventory_full', 'equipment_full', 'purchase_repeat'),
                      event='summon_skip_clicked', delay=.05)
        if self.mode == 'soul':
            return self.summoning(obs)
        if self.mode == 'hero':
            return self.hero(obs)
        return self.equipment(obs)

    def summon_capacity_guard(self,obs):
        s,f,c=obs.state,obs.facts,self.ctx
        active=self.mode in ('soul','soul_auto') or c.get('phase') in ('auto','summon','return')
        if not active:return None
        if s=='summon_result' and 'slot_state' in f:
            state=f['slot_state']
            c.pop('slot_clearance_v8138',None)
            if state=='low':
                c['capacity_stop_v8138']=True
                if self.mode in ('soul','soul_auto'):
                    return Wait('소환 중단: 잔여 슬롯 11칸 이하 · 인벤토리 정리 필요',completed=True)
                c.update(phase='strength' if self.mode=='hero' else 'sell',
                         armed='',summon_next='repeat',accessory_stage=0,sale_batches=0)
                return at('잔여 슬롯 11칸 이하 · 소환 종료 후 정리',1130,697,obs,C('shop'),max_attempts=1)
            if state not in ('high','mail'):
                return Wait('잔여 슬롯 판독 대기 · 추가 구매 금지',protected=True)
            c['slot_clearance_v8138']=state
            c.pop('capacity_stop_v8138',None)
        if s=='purchase_repeat' and f.get('slot_guard') and c.get('slot_clearance_v8138') not in ('high','mail','first'):
            # A restored/externally opened dialog does not prove room for 11.
            # Close it once and re-read the underlying result, not a blind buy.
            return at('잔여 슬롯 미확인 구매창 취소',520,653,obs,C('summon_result','shop','home'),
                      event='slot_dialog_cancel',max_attempts=1,timeout=3)
        if s in ('purchase_first','purchase_repeat'):
            c.pop('slot_clearance_v8138',None)
        if s=='home':
            c.pop('slot_clearance_v8138',None)
        return None

    def inventory_guard(self, obs):
        """All inventory-consuming summons share the same rejected-first-purchase exit.

        An explicit full-inventory screen acknowledges a rejected summon, not a
        successful purchase. Never insist on reaching a result/repeat screen first.
        """
        s=obs.state
        if s=='hero_inventory_full' and self.mode=='hero':
            self.ctx.update(phase='strength',armed='',summon_next='repeat')
            return at('영웅 공간 부족 알림 닫기 → 최초 뽑기 스킵',640,565,obs,
                      C('purchase_first','purchase_repeat','summon_result','shop','home','hero'),
                      event='summon_skipped')
        if s=='hero_overflow' and self.mode=='hero':
            self.ctx.update(phase='strength',armed='',summon_next='repeat')
            return at('인벤토리 가득 참: 뽑기 스킵 → 영웅 정리',520,594,obs,
                      C('summon_result','shop','purchase_first','purchase_repeat','home','hero'),
                      event='summon_skipped')
        # This two-button temporary-storage prompt is shared by hero and
        # equipment draws. "hero_overflow" is a historical detector name.
        if s=='hero_overflow' and self.mode in EQUIPMENT:
            self.ctx.update(phase='sell',armed='',summon_next='repeat',accessory_stage=0,sale_batches=0)
            return at('임시보관함 이동 거절 → 장비 정리',520,594,obs,
                      C('summon_result','shop','purchase_first','purchase_repeat','home','equipment'),
                      event='summon_skipped',max_attempts=1)
        if s=='equipment_full' and self.mode in EQUIPMENT:
            self.ctx.update(phase='sell',armed='',summon_next='repeat',accessory_stage=0,sale_batches=0)
            return at('인벤토리 가득 참: 뽑기 스킵 → 장비 정리',640,565,obs,
                      C('summon_result','shop','purchase_first','purchase_repeat','home','equipment'),
                      event='summon_skipped')
        if s in ('purchase_first','purchase_repeat') and self.ctx.get('phase') in ('strength','fusion','sell'):
            return at('뽑기 생략: 구매창 닫고 정리 계속',500,698 if s=='purchase_first' else 653,obs,
                      C('shop','summon_result','home','hero','equipment'))
        return None

    def soul_auto(self,obs):
        s,f=obs.state,obs.facts
        self.ctx['phase']='summon'
        if s=='home':
            return at('영혼 조각: 소환상점 이동',504,676,obs,C('shop'))
        if s=='shop':
            if f.get('tab')!=0:
                return at('영웅 소환 탭 선택',744,143,obs,C('shop',tab=0))
            if f.get('offer_soul_auto') is not True:
                return Wait('영혼의 조각 소환 상품 인식 대기 · 다른 상품 구매 금지',protected=True)
            self.ctx['slot_clearance_v8138']='first'
            return A('영혼의 조각 소환 상품 열기',830,535,obs,
                     C('purchase_first',soul_purchase=True),C('purchase_repeat',soul_purchase=True),
                     timeout=5,max_attempts=2)
        if s in ('purchase_first','purchase_repeat'):
            if f.get('soul_purchase') is not True:
                # Never buy an ordinary hero/equipment offer in the dedicated mode.
                xy=(500,666) if s=='purchase_first' else (520,621)
                return A('다른 소환 구매창 취소',*xy,obs,C('shop','summon_result','home'),
                         timeout=4,max_attempts=1)
            xy=(785,666) if s=='purchase_first' else (760,621)
            action=A('영혼 조각 구매',*xy,obs,C('summon_result',soul_result=True),
                     C('summon_skip','hero_inventory_full','hero_overflow','equipment_full'),
                     kind='commit',event='first_summon' if s=='purchase_first' else 'summon_bought',
                     timeout=30,max_attempts=1)
            action.source=C(s,soul_purchase=True)
            return action
        if s=='summon_result':
            if f.get('soul_result') is not True:
                return at('다른 소환 결과 닫기',1130,697,obs,C('shop','home'),max_attempts=1)
            action=at('영혼 조각 한번 더',150,704,obs,
                      C('purchase_repeat',soul_purchase=True),C('purchase_first',soul_purchase=True),
                      timeout=3,event='repeat_opened',max_attempts=1)
            action.source=C(s,soul_result=True)
            return action
        if s=='summon_skip':
            return at('소환 연출 SKIP',1232,81,obs,C('summon_result',soul_result=True),
                      C('hero_inventory_full','hero_overflow','equipment_full'),
                      event='summon_skip_clicked',max_attempts=2)
        if s in ('hero_inventory_full','hero_overflow','equipment_full'):
            return Wait('영혼 조각: 인벤토리 부족 · 정리 후 F6',protected=True)
        return Wait('영혼 조각 전용 소환 화면 확인 중',protected=True)

    def summoning(self, obs):
        s, f = obs.state, obs.facts
        if s == 'home' and self.mode != 'soul':
            return at('소환상점 이동', 504, 676, obs, C('shop'))
        if s == 'shop' and self.mode != 'soul':
            tab, _, offer_xy = EQUIPMENT.get(self.mode, (0, -1, (830, 455)))
            if f.get('tab') != tab or not f.get('offer_' + self.mode):
                action = at('소환상점 탭 선택', (744, 858, 976)[tab], 143, obs,
                            C('shop', tab=tab, **{'offer_' + self.mode: True}))
                return action
            self.ctx['slot_clearance_v8138']='first'
            return at('소환 상품 열기', *offer_xy, obs,
                      C('purchase_first', 'purchase_repeat', 'hero_overflow', 'hero_inventory_full', 'equipment_full'), delay=.15)
        if s == 'purchase_first' and self.mode == 'soul':
            return Wait('단순 소환 반복은 소환 결과 화면에서 시작하세요.', protected=True)
        if s == 'purchase_first':
            self.ctx['summon_next'] = 'repeat'
            return at('최초 소환 구매', 785, 698, obs,
                      C('summon_result', 'summon_skip', 'hero_overflow', 'hero_inventory_full', 'equipment_full'),
                      kind='commit', delay=.40, timeout=30, event='first_summon')
        if s in ('summon_result', 'purchase_repeat'):
            # Fixed coordinates remain the normal loop. State is used to recover
            # a missed repeat click or an interrupted purchase, not template-click.
            if s == 'purchase_repeat':
                self.ctx['summon_next'] = 'buy'
            elif self.ctx.get('summon_next') == 'buy':
                # Repeat did not open a purchase dialog: retry the reversible tap.
                self.ctx['summon_next'] = 'repeat'
            delay = 0 if self.mode == 'soul' else (.15 if self.ctx['summon_next'] == 'repeat' else .40)
            if self.ctx['summon_next'] == 'repeat':
                action = at('한번 더 좌표 클릭', 150, 704, obs,
                          C('purchase_repeat', 'purchase_first', 'hero_overflow', 'hero_inventory_full', 'equipment_full', 'summon_skip'),
                          delay=delay, timeout=2.0, event='repeat_opened',max_attempts=1)
                # Result animations change hashes without changing the button.
                action.source = C('summon_result')
                return action
            return at('반복 구매 좌표 클릭', 760, 653, obs,
                      C('summon_result', 'summon_skip', 'hero_overflow', 'hero_inventory_full', 'equipment_full'),
                      kind='commit', delay=delay, timeout=30, event='summon_bought')
        return Wait('선택한 소환의 결과 화면 또는 구매창을 기다리는 중')

    def home(self, obs):
        return at('홈으로 이동', 1184, 72, obs, C('home'))

    def hero(self, obs):
        s, f, phase = obs.state, obs.facts, self.ctx['phase']
        if s == 'strength_shortage':
            self.ctx.update(phase='fusion', armed='')
            return at('강화 재료 부족 → 합성', 640, 565, obs, C('strength', 'hero', 'fusion'))
        if s == 'fusion_no_heroes':
            self.ctx.update(phase='return', armed='')
            return at('합성 대상 소진 → 소환 복귀', 640, 565, obs, C('fusion', 'hero', 'multi', 'strength'))
        if s == 'strength_confirm':
            if self.ctx.get('armed') != 'strength':
                return at('기존 강화 확인창 취소 후 재확인', 520, 657, obs, C('strength'), event='disarm')
            return at('다중 강화 실행', 761, 657, obs, C('strength_result', 'strength_shortage'),
                      kind='commit', delay=4, timeout=30, event='strength_committed')
        if s == 'strength_result':
            self.ctx.update(phase='strength', armed='')
            return at('강화 결과 확인', 640, 659, obs, C('strength', 'hero'), delay=.02)
        if s == 'fusion_confirm':
            if self.ctx.get('armed') != 'fusion':
                return at('기존 합성 확인창 취소 후 재확인', 520, 686, obs, C('fusion', 'hero'), event='disarm')
            return at('다중 합성 실행', 762, 686, obs, C('fusion_open_all', 'fusion_result', 'hero', 'multi'),
                      kind='commit', delay=.20, timeout=30, event='fusion_committed', confirmations=2)
        if s == 'fusion_open_all':
            return at('합성 카드 모두 열기', 1113, 690, obs, C('fusion_result', 'hero', 'multi'),
                      delay=3.5, timeout=15, event='fusion_revealed')
        if s == 'fusion_result':
            self.ctx.update(phase='return', armed='')
            return at('합성 결과 확인', 776, 690, obs, C('fusion', 'hero', 'multi'), delay=.02)
        if phase in ('summon', 'return'):
            if s in ('home', 'shop', *SUMMON_SCREENS):
                self.ctx['phase'] = 'summon'
                return self.summoning(obs)
            if s == 'multi':
                return at('다중관리 닫기', 1234, 79, obs, C('hero'))
            if s in ('hero', 'fusion', 'strength', 'equipment', 'account'):
                return self.home(obs)
        if s == 'summon_result':
            return at('소환 결과 나가기', 1130, 697, obs, C('shop'))
        if s == 'shop':
            return self.home(obs)
        if s == 'home':
            return at('영웅 관리', 55, 675, obs, C('hero'))
        if s == 'hero':
            return at('다중관리 열기', 563, 694, obs, C('multi'))
        if s == 'multi':
            return at('영웅 다중관리', 468, 590, obs, C('fusion', 'strength'))
        if s == 'strength':
            if phase == 'fusion':
                return at('다중 합성 탭', 360, 125, obs, C('fusion'), delay=.02)
            if not f.get('four_star'):
                option = f.get('four_star_option')
                if option:
                    return A('4성 강화 필터 선택', *option, obs, C('strength', four_star=True), max_attempts=2)
                if f.get('grade_selector') or f.get('five_star_filter'):
                    return at('강화 등급 선택창 열기', 567, 182, obs,
                              C('strength', grade_menu=True), timeout=2, max_attempts=2)
                return Wait('4성 강화 대상 화면을 확인하는 중', protected=True)
            status = f.get('status')
            five = f.get('five_star_material')
            if five is True:
                action = A('4성 강화: 5성 재료 체크 해제',702,504,obs,
                           C('strength',four_star=True,five_star_material=False),
                           event='strength_five_off',timeout=4,max_attempts=1,confirmations=2)
                action.source=C('strength',four_star=True,five_star_material=True)
                return action
            if status in ('ready','no_material') and five is not False:
                return Wait('4성 강화 5성 재료 체크 해제 상태 확인 중',protected=True)
            if status == 'empty':
                action = at('강화 모두 등록', 343, 183, obs,
                            C('strength', status='ready'), C('strength', status='no_material'), C('strength_shortage'),
                            delay=.02, timeout=3, max_attempts=2, on_timeout='strength_empty')
                action.source = C('strength', status='empty', four_star=True)
                return action
            if status == 'no_material':
                self.ctx['phase'] = 'fusion'
                return at('강화 재료 소진 → 합성 탭', 360, 125, obs, C('fusion'), delay=.02)
            if status == 'ready':
                action = at('강화 확인창 열기', 1040, 678, obs, C('strength_confirm', 'strength_shortage'),
                            delay=.02, event='arm_strength')
                action.source=C('strength',four_star=True,status='ready',five_star_material=False)
                return action
            return Wait('강화 대상 선택 갱신 대기')
        if s == 'fusion':
            if phase == 'strength':
                return at('다중 강화 탭', 155, 126, obs, C('strength'), delay=.02)
            if f.get('empty'):
                action = at('합성 모두 등록', 581, 241, obs, C('fusion', empty=False),
                            C('fusion_no_heroes', 'hero', 'multi', 'fusion_confirm'),
                            delay=.02, timeout=3, max_attempts=2, on_timeout='fusion_empty')
                action.source = C('fusion', empty=True)
                return action
            return at('합성 확인창 열기', 943, 677, obs, C('fusion_confirm', 'fusion_no_heroes', 'hero', 'multi'),
                      delay=.02, event='arm_fusion')
        return Wait('영웅 작업으로 복귀할 화면 확인 중')

    def equipment(self, obs):
        s, f = obs.state, obs.facts
        category = EQUIPMENT[self.mode][1]
        phase = self.ctx['phase']
        if s == 'sale_shortage':
            return at('판매 대상 소진 알림 닫기', 640, 592, obs, C('sale'), event='sale_exhausted')
        if s == 'sale_confirm':
            if self.ctx.get('armed') != 'sale':
                return at('기존 판매 확인창 취소 후 대상 확인', 520, 675, obs, C('sale'), event='disarm')
            return at('선택 장비 판매 실행', 760, 675, obs, C('sale_done'), C('sale', category=category, selection='empty'),
                      kind='commit', delay=.20, timeout=30, event='sale_committed', confirmations=2)
        if s == 'sale_done':
            return at('판매 완료 알림 닫기', 640, 565, obs, C('sale'), event='disarm')
        if phase in ('summon', 'return'):
            if s in ('home', 'shop', *SUMMON_SCREENS):
                self.ctx['phase'] = 'summon'
                return self.summoning(obs)
            if s in ('sale', 'equipment', 'hero', 'account'):
                return self.home(obs)
        if s == 'summon_result':
            return at('소환 결과 나가기', 1130, 697, obs, C('shop'))
        if s == 'shop':
            return self.home(obs)
        if s == 'home':
            return at('영웅 관리', 55, 675, obs, C('hero'))
        if s == 'hero':
            return at('장비 관리', 740, 694, obs, C('equipment'))
        if s == 'equipment':
            if not f.get('sell_button'):
                return Wait('장비 관리 판매 버튼 확인 중')
            return at('장비 판매 화면', 974, 186, obs, C('sale'))
        if s == 'sale':
            if f.get('category') != category:
                if f.get('selection') == 'selected':
                    return Wait('다른 판매 탭에 선택된 장비가 있습니다. 선택 해제 후 자동 재개합니다.', protected=True)
                return at('판매 종류 탭 선택', (698, 850, 1004, 1155)[category], 139, obs,
                          C('sale', category=category))
            filt = self.ctx.get('accessory_stage', 0) == 0 if category == 1 else None
            if category == 1 and f.get('filter') != filt:
                if f.get('selection') == 'selected':
                    # Explicit user start on an already selected accessory page
                    # keeps its currently visible filter; no hidden selection reset.
                    if f.get('filter') is None:
                        return Wait('장신구 필터 확인 중')
                    self.ctx['accessory_stage'] = 0 if f['filter'] else 1
                    filt = f['filter']
                elif f.get('filter') is not None:
                    return at('일반 장신구 필터 변경', 1010, 192, obs, C('sale', category=1, filter=filt))
                else:
                    return Wait('장신구 필터 확인 중')
            if f.get('selection') == 'selected':
                return at('판매 확인창 열기', 330, 678, obs, C('sale_confirm'), event='arm_sale')
            if f.get('selection') != 'empty':
                return Wait('판매 대상 선택 갱신 대기')
            limit = (6 if filt else 5) if category == 1 else (self.gem_limit if category == 2 else self.gear_limit)
            key = 'select_normal' if category == 3 else f'select_{limit}'
            if not f.get(key):
                return Wait('판매 자동 선택 버튼 확인 중')
            x = 535 if category == 3 or limit == 6 else 398
            condition = {'category': category, 'selection': 'selected'}
            source = {'category': category, 'selection': 'empty'}
            if category == 1:
                condition['filter'] = source['filter'] = filt
            # Six-star accessory bulk selection can fill all 60 slots in one tap.
            # Repeating while the selection is still rendering opens a capacity warning.
            single_tap = self.mode == 'accessory' and category == 1 and limit == 6
            action = at('판매 대상 자동 선택', x, 475, obs, C('sale', **condition), C('sale_shortage'),
                        delay=.25, timeout=5 if single_tap else 3,
                        max_attempts=1 if single_tap else 2, on_timeout='sale_empty')
            action.source = C('sale', **source)
            return action
        return Wait('장비 정리로 복귀할 화면 확인 중')

    def registration(self, obs):
        s, f, c = obs.state, obs.facts, self.ctx
        if s == 'home':
            return at('영웅 관리', 55, 675, obs, C('hero'))
        if s == 'hero':
            return at('계정 장비', 910, 693, obs, C('account'))
        if s in ('shop', 'equipment'):
            return self.home(obs)
        if s == 'registration_candidates':
            if not c.get('grid') or c.get('slot', -1) < 0:
                return self.home(obs)
            if not f.get('candidate_selected'):
                return at('등록할 첫 장비 선택', 940, 255, obs, C('registration_candidates', candidate_selected=True))
            if not f.get('register_button'):
                return Wait('등록하기 버튼 확인 중')
            return at('장비 등록 확인창', 330, 680, obs, C('registration_confirm'), event='arm_registration')
        if s == 'registration_confirm':
            if c.get('armed') != 'registration' or not c.get('grid') or c.get('slot', -1) < 0:
                return at('기존 등록 확인창 취소', 510, 680, obs, C('registration_candidates'), event='disarm')
            facts = {'row': c['row'], 'column': c['column'], 'selected_grid': c['grid'],
                     'selected_slot': c['slot'], f"filled_{c['slot']}": True}
            return at('빈 슬롯 장비 등록 실행', 770, 680, obs, C('account', **facts),
                      kind='commit', delay=.20, timeout=30, confirmations=2, event='registration_committed')
        if s != 'account':
            return Wait('계정 장비 화면으로 복귀 대기')
        if not f.get('equipment_tab'):
            return at('계정 장비 탭', 327, 143, obs, C('account', equipment_tab=True))
        if f.get('grouped') is False:
            return at('장비 등록 모아 보기 켜기', 750, 139, obs, C('account', grouped=True))
        row, col = c['row'], c['column']
        if row >= len(REGISTER_ROWS):
            c['phase'] = 'done'
            return Wait('등록작 완료', completed=True)
        if f.get('row') != row:
            return at('등록작 소속 탭', 140, REGISTER_ROWS[row], obs, C('account', row=row, equipment_tab=True))
        if f.get('column') != col:
            return at('등록작 장비군 탭', REGISTER_COLS[col], 196, obs, C('account', row=row, column=col))
        if not c.get('grid'):
            choices = [p for p in f.get('grid_dots', []) if p not in c['visited']]
            if not choices:
                c.update(column=col + 1, visited=[], grid=[], slot=-1)
                if c['column'] >= len(REGISTER_COLS):
                    c.update(row=row + 1, column=0)
                return Wait('다음 등록 탭 확인')
            c['grid'] = choices[0]
        grid = c['grid']
        if f.get('selected_grid') != grid:
            return at('등록할 중앙 장비 선택', grid[0] + 35, grid[1] + 35, obs,
                      C('account', row=row, column=col, selected_grid=grid))
        targets = f.get('empty_slots', [])
        if not targets:
            c['visited'].append(list(grid))
            c.update(grid=[], slot=-1, armed='')
            return Wait('현재 장비 빈 슬롯 검사 완료')
        slot = targets[0]
        c['slot'] = slot
        if f.get('selected_slot') != slot:
            return at('빈 등록 슬롯 선택', 1060, REG_RIGHT[slot][1] + 32, obs,
                      C('account', row=row, column=col, selected_grid=grid, selected_slot=slot))
        if not f.get('register_action'):
            return Wait('빈 슬롯 등록 버튼 확인 중')
        return at('등록 장비 목록 열기', 980, 683, obs, C('registration_candidates'))

    def sweep(self, obs):
        if obs.state == 'sweep_blocked':
            return Wait('라니아의 창고는 기존 사용 금지 대상입니다. 다른 던전을 선택하세요.', protected=True)
        if obs.state == 'sweep_start':
            return at('소탕 열기', 1060, 680, obs, C('sweep_confirm'), event='arm_sweep')
        if obs.state == 'sweep_confirm':
            # Selecting sweep mode explicitly authorizes an already open sweep popup.
            return at('소탕 실행', 760, 652, obs, C('sweep_reward'), kind='commit', delay=.20,
                      timeout=30, event='sweep_committed')
        if obs.state == 'sweep_reward':
            return at('소탕 나가기', 1208, 551, obs, C('sweep_start'), delay=.10)
        return Wait('선택한 던전의 소탕 화면 대기')

    def completed(self, action, obs):
        if self.mode in ('gem_register','gem_awaken','breakthrough'):
            workflows.completed(self, action, obs)
        event = action.event
        if event.startswith('arm_'):
            expected = {'arm_strength': 'strength_confirm', 'arm_fusion': 'fusion_confirm',
                        'arm_sale': 'sale_confirm', 'arm_registration': 'registration_confirm',
                        'arm_sweep': 'sweep_confirm', 'arm_gold': 'gold_confirm'}
            self.ctx['armed'] = event[4:] if obs.state == expected.get(event) else ''
        elif event == 'summon_skipped':
            self.ctx['skipped_summons']=self.ctx.get('skipped_summons',0)+1
        elif event == 'disarm':
            self.ctx['armed'] = ''
        elif event == 'repeat_opened':
            self.ctx['summon_next'] = 'buy'
        elif event in ('summon_bought', 'first_summon'):
            self.ctx['summon_next'] = 'repeat'
        elif event == 'sale_committed':
            self.ctx['sale_batches'] = self.ctx.get('sale_batches', 0) + 1
            self.ctx['armed'] = ''
        elif event == 'sale_exhausted':
            self.sale_exhausted(obs)
        elif event == 'registration_committed':
            self.ctx['registered'] += 1
            self.ctx.update(slot=-1, armed='')
        elif event == 'sweep_committed':
            self.ctx['sweeps'] += 1
            self.ctx['armed'] = ''
        elif event in ('fusion_committed', 'fusion_revealed') and obs.state in ('hero', 'multi'):
            # Reconcile a verified management redirect; never resend the old final tap.
            self.ctx.update(phase='return', armed='')

    def sale_exhausted(self, obs):
        if self.mode == 'accessory' and self.ctx.get('accessory_stage', 0) == 0:
            self.ctx['accessory_stage'] = 1
        else:
            self.ctx['empty_cycles'] = (self.ctx.get('empty_cycles', 0) + 1
                                        if not self.ctx.get('sale_batches') else 0)
            self.ctx['phase'] = 'blocked_full' if self.ctx['empty_cycles'] >= 2 else 'return'
            self.ctx['armed'] = ''

    def timed_out(self, action, obs):
        if action.on_timeout == 'gem_selection_failed':
            target=self.ctx.get('gem_target')
            if target:self.ctx.setdefault('gem_skip',[]).append(target['id'])
            self.ctx['gem_target']={}
        if action.on_timeout == 'material_stalled':
            self.ctx['material_stalls'] = self.ctx.get('material_stalls',0)+1
            if self.ctx['material_stalls'] >= 2:self.ctx['material_bottom']=True
        if action.on_timeout == 'gem_cell_selection_failed' or (self.mode == 'gem_register' and action.name == '빈 보석 칸 선택'):
            cell=self.ctx.get('gem_cell')
            if cell:
                key=f"{self.ctx['row']}:{self.ctx['column']}"
                held=self.ctx.setdefault('gem_unverified',{}).setdefault(key,[])
                if cell['id'] not in held:held.append(cell['id'])
            self.ctx.update(gem_cell=None,armed='')
        if action.on_timeout == 'gem_candidate_empty':
            cell=self.ctx.get('gem_cell')
            if cell:self.ctx.setdefault('page_seen',[]).append(cell['id'])
            self.ctx['gem_cell']=None
        if action.on_timeout == 'strength_empty':
            self.ctx.update(phase='fusion', armed='')
        elif action.on_timeout == 'fusion_empty':
            self.ctx.update(phase='return', armed='')
        elif action.on_timeout == 'sale_empty':
            self.sale_exhausted(obs)

    def redirected(self, action, obs):
        if action.kind == 'navigation':
            self.ctx['armed'] = ''

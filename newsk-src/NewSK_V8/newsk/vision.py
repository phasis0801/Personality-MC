import hashlib
import cv2
import numpy as np
from . import vision_core as v
from .types import Observation
from . import advanced_vision as av
from .title_screen import is_title_screen
from .launcher_blank import blank_launcher, launcher_panel, launcher_search
from .summon_slots import parse_slots

UNKNOWN_STATES = {'unknown', 'alert'}


def fingerprint(img):
    small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (64, 36))
    return hashlib.sha256((small // 16).tobytes()).hexdigest()[:20]


def frame_distance(a, b):
    if a is None or b is None:
        return 255.0
    return float(np.mean(np.abs(cv2.resize(a, (160, 90)).astype(np.float32)
                                - cv2.resize(b, (160, 90)).astype(np.float32))))


class Detector:
    def observe(self, img, mode='hero'):
        if is_title_screen(img):
            return Observation('game_title', {}, fingerprint(img), img)
        special = av.special(img, mode)
        if special:
            return Observation(special[0], special[1], fingerprint(img), img)
        if mode=='soul_auto':
            if launcher_panel(img):
                return Observation('app_launcher_panel',{},fingerprint(img),img)
            if blank_launcher(img) or launcher_search(img):
                return Observation('app_launcher_blank',{},fingerprint(img),img)
        found = {}

        def has(name):
            if name not in found:
                found[name] = bool(v.seen(img, name))
            return found[name]

        facts = {}
        state = 'unknown'
        # Modal precedence is explicit; the page underneath must never win.
        if has('strength_shortage'):
            state = 'strength_shortage'
        elif has('fusion_no_heroes'):
            state = 'fusion_no_heroes'
        elif v.sale_shortage(img):
            state = 'sale_shortage'
        elif has('overflow'):
            state = 'hero_overflow'
        elif has('ex_full') and av.has(img,'equipment_inventory_word'):
            state = 'equipment_full'
        elif has('reg_modal_title') and has('reg_modal_button'):
            state = 'registration_confirm'
        elif has('sale_confirm') and has('sale_confirm_button'):
            state = 'sale_confirm'
        elif has('strength_confirm'):
            state = 'strength_confirm'
        elif has('fusion_confirm'):
            state = 'fusion_confirm'
        elif has('sweep_modal') and has('sweep_confirm'):
            state = 'sweep_confirm'
        elif has('summon_alert') or has('summon_warning'):
            state = 'alert'
        elif has('hero_skip'):
            state = 'summon_skip'
        elif has('sale_done') or has('sale_done_alt'):
            state = 'sale_done'
        elif has('strength_result'):
            state = 'strength_result'
        elif has('open_all'):
            state = 'fusion_open_all'
        elif has('fusion_result'):
            state = 'fusion_result'
        elif has('sweep_reward') and has('sweep_exit'):
            state = 'sweep_reward'
        elif mode=='soul_auto' and has('soul_purchase') and has('soul_buy'):
            state = 'purchase_repeat'
            facts['soul_purchase']=True
        elif mode=='soul_auto' and v.soul_first_purchase(img):
            state = 'purchase_first'
            facts['soul_purchase']=True
        elif has('hero_repeat_purchase') or has('soul_buy'):
            state = 'purchase_repeat'
        elif has('purchase_button'):
            state = 'purchase_first'
        elif has('registration_title') and has('reg_candidate_header'):
            state = 'registration_candidates'
            facts['candidate_selected'] = bool(v.reg_candidate_selected(img))
            facts['register_button'] = has('registration_button')
        elif has('account_title'):
            state = 'account'
            facts['equipment_tab'] = has('reg_equipment_tab')
            facts['row'] = next((i for i, y in enumerate(v.REGISTER_ROWS) if v.reg_active(img, 140, y, 'left')), -1)
            facts['column'] = next((i for i, x in enumerate(v.REGISTER_COLS) if v.reg_active(img, x, 196, 'top')), -1)
            facts['grid_dots'] = [list(p) for p in v.reg_grid(img)]
            facts['selected_grid'] = next(([x, y] for y in (245, 359, 473, 587)
                                          for x in (254, 362, 471, 579, 688, 797)
                                          if v.reg_grid_selected(img, x, y)), [])
            facts['empty_slots'] = v.reg_empty_dots(img)
            facts['selected_slot'] = next((i for i in range(3) if v.reg_selected(img, i)), -1)
            for i in range(3):
                facts[f'filled_{i}'] = bool(v.reg_slot_filled(img, i))
            facts['register_action'] = has('reg_action') and v.reg_red_at(img, 908, 662)
        elif v.sale_page(img):
            state = 'sale'
            facts['category'] = next((i for i in range(4) if v.active_sale(img, i)), -1)
            facts['selection'] = v.sale_selection(img)
            facts['filter'] = True if has('ac_filter_on') else False if has('ac_filter_off') else None
            facts['select_6'] = has('sale_six')
            facts['select_5'] = has('sale_five')
            facts['select_normal'] = has('ex_register')
        elif has('strength'):
            state = 'strength'
            facts['status'] = v.strength_status(img)
            facts['five_star_filter'] = has('five_star_filter')
            facts['grade_selector'] = facts['five_star_filter'] or av.has(img,'strength_grade_three') or av.has(img,'strength_grade_six')
            facts['four_star'] = has('four_star') and not facts['five_star_filter']
            if facts['four_star']:
                facts['five_star_material'] = v.strength_five_material(img)
            if not facts['four_star']:
                option = v.strength_grade_option(img)
                if option:
                    facts['four_star_option'] = option
                    facts['grade_menu'] = True
                else:
                    facts['grade_menu'] = False
        elif has('fusion'):
            state = 'fusion'
            facts['empty'] = has('fusion_empty')
        elif has('multi'):
            state = 'multi'
        elif has('equip_title'):
            state = 'equipment'
            facts['sell_button'] = has('equip_sell')
            facts['exclusive_tab'] = has('equip_ex_tab')
        elif has('hero'):
            state = 'hero'
        elif has('shop'):
            state = 'shop'
            facts['tab'] = next((i for i in range(3) if v.shop_tab_active(img, i)), -1)
            for mode_name, name in [('hero', 'hero_offer'), ('exclusive', 'ex_offer'),
                                    ('accessory', 'ac_offer'), ('gear', 'gear_offer'), ('gem', 'gem_offer')]:
                facts['offer_' + mode_name] = has(name)
            if mode=='soul_auto':
                facts['offer_soul_auto']=v.soul_shop_offer(img)
        elif has('home'):
            state = 'home'
        elif has('sweep_start'):
            state = 'sweep_blocked' if has('sweep_blocked_rania') else 'sweep_start'
        elif has('result_confirm') or has('result') or has('soul_repeat'):
            state = 'summon_result'
            if mode=='soul_auto':
                facts['soul_result']=has('soul_repeat')
            facts['slot_state']=parse_slots(img,soul=mode in ('soul','soul_auto') and has('soul_repeat'))
        if state=='purchase_repeat':
            # The modal occludes the number. Use the receipt from opening it.
            facts['slot_guard']=True
        av.enrich(img, state, facts, mode)
        return Observation(state, facts, fingerprint(img), img, found)

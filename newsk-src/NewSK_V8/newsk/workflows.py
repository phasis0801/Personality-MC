"""Account collection traversal and upgrade workflows, checkpointed at each action."""
from .types import A,C,Wait,Action
from .vision_core import REGISTER_ROWS,REGISTER_COLS,REG_RIGHT
from .advanced_vision import GEM_COLS, AWAKEN_TAB_Y


def tap(name,x,y,o,*expected,**kw):return A(name,x,y-32,o,*expected,**kw)


def scroll(o,region,event='scroll',up=False):
    x,top,bottom=region
    start,end=(top,bottom) if up else (bottom,top)
    scope={k:o.facts[k] for k in ('row','column','selected_grid','grouped','equipment_tab','gem_tab') if k in o.facts} if o.state=='account' else {}
    if o.state=='transcend' and 'material_count' in o.facts:
        scope['material_count']=o.facts['material_count']
    return A('목록 처음으로' if up else '목록 조금 내리기',x,start,o,C(o.state,**scope),
             delay=.28,confirmations=2,event=event,max_attempts=1,
             data={'gesture':'swipe','end':[x,end],'duration':600,
                   'before':o.facts.get('list_token',''),'up':up})


def init(c):
    for key,val in {'page':0,'page_seen':[],'reset_scroll':True,'bottom_hits':0,'upgrade_stage':'scan',
                    'touched':[],'touched_keys':[],'gem_counts':{'red':0,'blue':0,'green':0},
                    'gem_turn':0,'gem_exhausted':[],'gem_skip':[],
                    'gem_reset':True,'gem_seek':'','gem_target':{},
                    'scroll_count':0,'material_bottom':False,'material_stalls':0}.items():
        c.setdefault(key,val)


def view(p,o,gem=False,grouped=True):
    s,f,c=o.state,o.facts,p.ctx
    if s=='home':return tap('영웅 관리',55,675,o,C('hero'))
    if s=='hero':return tap('계정 장비',910,693,o,C('account'))
    if s=='equipment':return tap('계정 장비',1130,131,o,C('account'))
    if s=='shop':return p.home(o)
    if s!='account':return Wait('계정 장비로 돌아오는 중')
    key='gem_tab' if gem else 'equipment_tab'
    if not f.get(key):return tap('보석 탭' if gem else '장비 탭',510 if gem else 327,143,o,C('account',**{key:True}))
    if f.get('grouped') is not grouped:
        if f.get('grouped') is None:return Wait('모아 보기 상태 확인 중',protected=True)
        return tap('모아 보기 켜기' if grouped else '모아 보기 끄기',750,139,o,C('account',grouped=grouped))
    if c['row']>=len(REGISTER_ROWS):
        held=sum(len(ids) for ids in c.get('gem_unverified',{}).values()) if gem else 0
        done='보석 아래 방향 순회 종료' if gem else '모든 소속과 종류 검사 완료'
        return Wait(f'{done} · 결과 미확인 {held}칸 (수동 확인 필요)' if held else done,completed=True)
    if f.get('row')!=c['row']:
        return tap('다음 소속',140,REGISTER_ROWS[c['row']],o,C('account',row=c['row']),event='reset_page')
    if f.get('column')!=c['column']:
        cols=GEM_COLS if gem else REGISTER_COLS
        return tap('다음 종류',cols[c['column']],196,o,C('account',row=c['row'],column=c['column']),event='reset_page')
    return None


def next_tab(c,gem=False):
    c.update(column=c['column']+1,grid=[],slot=-1,visited=[],page=0,page_seen=[],bottom_hits=0,
             scroll_count=0,reset_scroll=True,touched=[],touched_keys=[],upgrade_stage='scan')
    if c['column']>=len(GEM_COLS if gem else REGISTER_COLS):c.update(column=0,row=c['row']+1)


def gem_registration(p,o):
    action = _gem_registration(p,o)
    # Only mode 9 gets fast local navigation; final registration remains server paced.
    if isinstance(action, Action):
        action.delay = .7 if action.kind == 'commit' or action.data.get('server_response') else .25
    return action


def _gem_registration(p,o):
    c,f,s=p.ctx,o.facts,o.state;init(c)
    c['reset_scroll'] = False  # scan the visible page first; never rewind mode 9
    c['gem_list_down_v815'] = True
    c['gem_end_v816'] = True

    if s=='registration_candidates':
        if not c.get('gem_cell'):return tap('목록 복귀',40,72,o,C('account'))
        if not f.get('candidate_selected'):
            return tap('등록할 보석 선택',940,255,o,C(s,candidate_selected=True),on_timeout='gem_candidate_empty',max_attempts=2)
        return tap('보석 등록 확인',330,680,o,C('registration_confirm'),event='arm_registration')
    if s=='registration_confirm':
        if not c.get('gem_cell') or c.get('armed')!='registration':
            return tap('등록 대상 다시 확인',510,680,o,C('registration_candidates'),event='disarm')
        return tap('빈 칸 보석 등록',770,680,o,
                   C('account',row=c['row'],column=c['column'],gem_tab=True,grouped=False,
                     selected_flat=c['gem_cell']['xy'],occupied_action=True),
                   kind='commit',delay=.08,timeout=30,confirmations=2,event='gem_registered')
    nav=view(p,o,gem=True,grouped=False)
    if nav:return nav
    cell=c.get('gem_cell')
    if cell:
        still=next((x for x in f.get('cells',[]) if x['id']==cell['id'] and x['xy']==cell['xy']),None)
        if still is None:
            c['gem_cell']=None;return Wait('등록된 칸 건너뛰기')
        if f.get('selected_flat')!=cell['xy']:
            return A('빈 보석 칸 선택',*cell['xy'],o,C('account',row=c['row'],column=c['column'],gem_tab=True,grouped=False,selected_flat=cell['xy']), max_attempts=2,on_timeout='gem_cell_selection_failed')
        if f.get('register_action'):
            return tap('보석 등록 목록',980,683,o,C('registration_candidates'))
        c['page_seen'].append(cell['id']);c['gem_cell']=None
        return Wait('등록 재료 없는 칸 건너뛰기')
    held=c.get('gem_unverified',{}).get(f"{c['row']}:{c['column']}",[])
    cells=[x for x in f.get('cells',[]) if x['red'] and x['id'] not in c['page_seen'] and x['id'] not in held]
    if cells:
        c['gem_cell']=cells[0];return gem_registration(p,o)
    if c['bottom_hits']>=2:
        next_tab(c,gem=True);return Wait('보석 목록 끝: 다음 종류')
    # Scroll toward lower list entries: finger moves from bottom to top.
    return A('보석 목록 하단 탐색',820,582,o,
             C('account',row=c['row'],column=c['column'],gem_tab=True,grouped=False),
             confirmations=2,event='account_scroll',max_attempts=1,
             data={'gesture':'swipe','end':[820,348],'duration':300,
                   'before':f.get('list_token',''),'up':False})


def same_target(c,f):
    return (f.get('row')==c['row'] and f.get('column')==c['column']
            and f.get('selected_grid')==c.get('grid')
            and (f.get('selected_slot',-1)<0 or f.get('selected_slot')==c.get('slot')))


def target_receipt(c,**extra):
    return C('account',row=c['row'],column=c['column'],selected_grid=c['grid'],**extra)


def breakthrough(p,o):
    c,f,s=p.ctx,o.facts,o.state;init(c)
    stage=c['upgrade_stage']
    if s=='material_warning':
        return tap('잠긴 재료 안내 닫기',640,565,o,C('transcend'))
    if s=='transcend':
        if not c.get('grid') or c.get('slot',-1)<0:
            return tap('돌파 대상 다시 확인',40,72,o,C('account'))
        count=f.get('material_count',0)
        if stage=='transcend_ready':
            if count<1:return Wait('선택 재료 확인 중',protected=True)
            return tap('돌파 시작',450,680,o,target_receipt(c),kind='commit',delay=2.6,
                       timeout=30,confirmations=2,event='transcended',
                       data={'receipt_changed':'slot_token','before':c.get('before_slot','')})
        if count>=5 or (c.get('material_bottom') and count>0):
            return tap('재료 선택 완료',930,680,o,C('transcend',material_count=count),
                       event='transcend_ready',delay=.12)
        available=[m for m in f.get('materials',[]) if not m['selected']]
        if available and not c.get('material_bottom'):
            return A('돌파 재료 선택',*available[0]['xy'],o,C('transcend',material_count=count+1),C('material_warning'),
                     timeout=2,max_attempts=1,on_timeout='material_stalled')
        if c.get('material_bottom'):
            c['upgrade_stage']='skip'
            return tap('돌파 재료 없음: 복귀',40,72,o,C('account'),event='upgrade_done')
        return scroll(o,(1160,335,565),'material_scroll')
    if s=='evolution_choice':
        if stage not in ('evolve','evolving') or not c.get('grid'):
            return tap('진화 대상 다시 확인',1230,76,o,C('account'))
        xy=f.get('evolve_xy')
        if not xy:return Wait('신화 각성 진화 버튼 확인 중 (변환 선택 안 함)',protected=True)
        return A('신화 각성 진화 선택',*xy,o,C('evolution_prep'))
    if s=='evolution_prep':
        if stage!='evolve':return Wait('현재 돌파 장비의 진화 준비 여부 확인 중',protected=True)
        return tap('장비 신화각성 시작',450,680,o,target_receipt(c,action='enhance'),
                   kind='commit',delay=.2,timeout=30,confirmations=2,event='equipment_evolved')
    if s=='equipment_enhance':
        if stage!='gold':return Wait('이번 작업에서 진화한 장비만 골드 강화합니다.',protected=True)
        if not f.get('gold_on'):
            if not f.get('gold_off'):return Wait('골드 강화 체크 상태 확인 중',protected=True)
            return tap('골드로 강화 체크',350,73,o,C('equipment_enhance',gold_on=True))
        return tap('골드 강화 시작',450,680,o,C('gold_confirm'),event='arm_gold')
    if s=='gold_confirm':
        if stage!='gold' or c.get('armed')!='gold':
            return tap('골드 강화 대상 재확인',520,687,o,C('equipment_enhance'),event='disarm')
        return tap('골드 강화 실행',760,687,o,target_receipt(c),kind='commit',delay=.2,timeout=30,
                   confirmations=2,event='upgrade_done')
    if s=='account' and stage in ('after_transcend','evolve','gold'):
        # Do not navigate to a different row/grid between evolution and gold enhancement.
        if not same_target(c,f):return Wait('돌파한 장비 선택이 달라졌습니다. 원래 장비를 복원하면 이어갑니다.',protected=True)
        if stage=='after_transcend':
            if f.get('action')=='myth':c['upgrade_stage']='evolve'
            else:
                mark_upgrade(c, f);return Wait('처리한 장비 표시 후 다음 장비')
        if c['upgrade_stage']=='evolve':
            if f.get('action')!='myth':return Wait('신화각성 활성화 확인 중',protected=True)
            return tap('현재 장비 신화각성',1150,683,o,C('evolution_choice'))
        if f.get('action')!='enhance':return Wait('진화한 장비 강화 버튼 확인 중',protected=True)
        return tap('같은 장비 강화',1150,683,o,C('equipment_enhance'))
    nav=view(p,o,grouped=True)
    if nav:return nav
    if not c.get('grid'):
        choices=[x for x in f.get('grid_dots',[]) if x not in c['visited']]
        if not choices:next_tab(c);return Wait('돌파 다음 종류 확인')
        c.update(grid=choices[0],page=0,bottom_hits=0,touched=[],touched_keys=[],scroll_count=0,reset_scroll=True)
    if f.get('selected_grid')!=c['grid']:
        return tap('돌파할 장비 종류 선택',c['grid'][0]+35,c['grid'][1]+35,o,
                   target_receipt(c),event='reset_page')
    if c['reset_scroll']:
        if c['bottom_hits']>=2:c.update(reset_scroll=False,page=0,bottom_hits=0,scroll_count=0)
        else:return scroll(o,(1190,349,581),'account_reset_scroll',up=True)
    targets=[i for i in f.get('slot_dots',[]) if i not in f.get('empty_slots',[])
             and f"{c['page']}:{i}" not in c['touched']
             and (i>=len(f.get('right_cards',[])) or f['right_cards'][i]['key'] not in c['touched_keys'])]
    if targets:
        i=targets[0];c['slot']=i
        if f.get('selected_slot')!=i:
            xy=f['right_cards'][i]['xy'] if f.get('right_cards') else [1060,REG_RIGHT[i][1]]
            return A('등록된 돌파 대상 선택',*xy,o,target_receipt(c,selected_slot=i))
        if f.get(f'filled_{i}') and f.get('action')=='transcend':
            c.update(before_slot=f.get('slot_token',''),before_key=f.get('slot_key',''),material_bottom=False,material_stalls=0,
                     breakthrough_material_hits=0,breakthrough_material_scrolls=0)
            return tap('초월 열기',1150,683,o,C('transcend'))
        c['touched'].append(f"{c['page']}:{i}");return Wait('초월 불가 슬롯 건너뛰기')
    if c['bottom_hits']>=2:
        c['visited'].append(c['grid']);c.update(grid=[],slot=-1,page=0,bottom_hits=0)
        return Wait('현재 장비 슬롯 검사 완료')
    return scroll(o,(1190,349,581),'account_scroll')


def mark_upgrade(c, facts=None):
    for key in (c.get('before_key'),(facts or {}).get('slot_key')):
        if key and key not in c['touched_keys']:c['touched_keys'].append(key)
    key=f"{c['page']}:{c['slot']}"
    if key not in c['touched']:c['touched'].append(key)
    c.update(upgrade_stage='scan',armed='',slot=-1)
    c['upgraded']=c.get('upgraded',0)+1


def awaken_page(f):
    # The last row's stable card IDs distinguish end bounce from actual motion.
    cards=f.get('gems',f.get('materials',[]))
    bottom=[]
    if cards and 'gems' in f:
        lowest=max(g['xy'][1] for g in cards)
        bottom=sorted([[g['xy'][0],g.get('id','')] for g in cards if lowest-g['xy'][1]<=10])
    return {'signature': f.get('awaken_page_signature',''),
            'token': f.get('list_token',''), 'bottom': bottom,
            'text_cards':sorted([[*g['xy'],g.get('text_id','')] for g in cards]),
            'cards': sorted([[*g['xy'],g.get('type','')] for g in cards])}


def same_awaken_page(a,b):
    old,new=a.get('cards',[]),b.get('cards',[])
    if len(old)!=len(new):
        return False
    ta,tb=a.get('text_cards',[]),b.get('text_cards',[])
    # Live inventory observations now have stable, card-relative text IDs.
    # Do not veto identical text/geometry merely because animated icon IDs
    # differ. A changed option line is real content movement, not a bounce.
    if (ta and tb and len(ta)==len(tb)==len(old)
            and all(v[2] for v in ta+tb)):
        offsets=[v[1]-u[1] for u,v in zip(ta,tb)]
        return (all(abs(u[0]-v[0])<=6 and u[2]==v[2]
                    for u,v in zip(ta,tb))
                and max(map(abs,offsets))<=14
                and max(offsets)-min(offsets)<=4)
    # Legacy observations and material lists keep the conservative comparison.
    if any(abs(u[0]-v[0])>6 or abs(u[1]-v[1])>8 or u[2]!=v[2]
           for u,v in zip(old,new)):
        return False
    tail_a,tail_b=a.get('bottom',[]),b.get('bottom',[])
    identified=bool(tail_a and tail_b and all(g[1] for g in tail_a+tail_b))
    same_tail=identified and tail_a==tail_b
    if identified and not same_tail:
        return False
    if a.get('token') and a['token']==b.get('token'):
        return True
    x,y=a.get('signature'),b.get('signature')
    if not x or not y:
        return False
    try:
        x,y=bytes.fromhex(x),bytes.fromhex(y)
    except (TypeError,ValueError):
        return False
    # A small elastic bounce shifts all rows together by a few pixels. A higher
    # pixel tolerance is justified only when the last card identities agree.
    limit=10.0 if same_tail else 4.5
    return len(x)==len(y)==1344 and sum(abs(u-v) for u,v in zip(x,y))/len(x)<=limit


def awaken_scroll(o,event,rewind=False):
    # All coordinates are Android content coordinates, within the list only.
    # Avoid the right account shortcuts, bottom buttons and card icons.
    material=event=='material_scroll'
    x,top,bottom=(1030,310,525) if material else (500,315,535)
    start,end=(top,bottom) if rewind else (bottom,top)
    return A('각성 목록 위쪽 탐색' if rewind else '각성 목록 아래쪽 탐색',x,start,o,
             C(o.state,**({'gem_tab':True,'awaken_filter':True} if not material else {})),
             event=event,timeout=4,max_attempts=1,confirmations=2,
             data={'gesture':'swipe','end':[x,end],'duration':350,'up':rewind,
                   'before':o.facts.get('list_token',''),'awaken_scroll_v816':True})


AWAKEN_TABS=(2,3,4,5,6,7)
AWAKEN_NAMES=('전체','다크나이츠','구사황','사황','보스전','세븐나이츠','일반','이벤트')


def reset_awaken_bottom(c):
    c.update(gem_reset=False,bottom_hits=0,scroll_count=0,
             awaken_scroll_history=[],awaken_forward_cycle=False,awaken_cycle_hits=0,
             awaken_rewind_cycle=False,awaken_partial_scan=False)


def mark_awaken_bottom(c,tab):
    # One initial descent per category, not per awakening. Checkpoint this
    # receipt along with the next action so returning from the result preserves it.
    scanned=c.setdefault('awaken_bottom_tabs',[])
    if tab in AWAKEN_TABS and tab not in scanned:
        scanned.append(tab)
    c.update(bottom_hits=2,awaken_forward_cycle=False,awaken_cycle_hits=0)


def next_awaken_tab(c):
    tab=c.get('awaken_active_tab')
    done=c.setdefault('awaken_done_tabs',[])
    if tab in AWAKEN_TABS and tab not in done:done.append(tab)
    c.update(awaken_active_tab=None,gem_target={},gem_material_last=None)
    reset_awaken_bottom(c)


def gem_awakening(p,o):
    c,f,s=p.ctx,o.facts,o.state;init(c)
    if s=='material_warning':return tap('잠긴 보석 재료 안내 닫기',640,565,o,C('gem_awakening'))
    if s=='gem_awaken_result':
        return tap('보석 신화각성 결과 확인',1208,698,o,C('equipment'),event='gem_awaken_return')
    if s=='gem_awakening':
        if not c.get('gem_target'):
            return tap('각성 대상 분류부터 확인',40,72,o,C('equipment'))
        # Explicitly enable the requested in-game warning-ignore switch before
        # choosing either material. Never toggle an already enabled switch.
        warning=f.get('warning_ignore')
        if warning is None:
            return Wait('경고 무시 스위치 상태 확인 중',protected=True)
        if warning is False:
            action=tap('경고 무시 켜기',1145,144,o,C('gem_awakening',warning_ignore=True),
                       event='gem_warning_on',timeout=4,max_attempts=1)
            action.source=C('gem_awakening',warning_ignore=False)
            return action
        count=f.get('material_count',0)
        rows=f.get('materials',[])
        selected=[m['xy'] for m in rows if m['selected']]
        if f.get('material_selection_consistent') is False or len(selected)>count:
            return Wait('재료 선택 테두리와 슬롯 상태 불일치 · 화면 재확인',protected=True)
        if count==2:
            top_two=sorted(rows,key=lambda m:m['xy'][1])[:2]
            if len(top_two)!=2 or len(selected)!=2 or not all(m['selected'] for m in top_two):
                return Wait('재료 1·2번 두 슬롯 확인 필요 · 각성 시작 보류',protected=True)
            return tap('보석 신화각성 시작',460,690,o,C('gem_awaken_result'),kind='commit',delay=.2,
                       timeout=30,event='gem_awakened',confirmations=2)
        last=c.get('gem_material_last')
        top_two=sorted(rows,key=lambda m:m['xy'][1])[:2]
        if len(top_two)<2:
            return Wait('재료 목록 1·2번 확인 불가 · 화면 확인 필요',protected=True)
        if count==1 and (len(selected)!=1 or selected[0] not in [m['xy'] for m in top_two]):
            return Wait('재료 1·2번 선택 상태 불일치 · 같은 보석 재클릭 금지',protected=True)
        if count==1 and last and last not in selected:
            return Wait('직전 재료 선택 테두리 재확인 · 같은 보석 재클릭 금지',protected=True)
        choices=[m for m in top_two if not m['selected'] and m['xy']!=last]
        if choices:
            xy=choices[0]['xy']
            action=A('각성 재료 보석 선택',*xy,o,C(s,material_count=count+1),C('material_warning'),
                     timeout=5,max_attempts=1,confirmations=2,event='gem_material_selected',
                     data={'material_xy':xy})
            action.source=C(s,warning_ignore=True,material_count=count)
            return action
        return Wait('재료 1·2번 확인 대기',protected=True)
    if s=='shop':return p.home(o)
    if s=='home':return tap('영웅 관리',55,675,o,C('hero'))
    if s=='hero':return tap('장비 관리',740,694,o,C('equipment'))
    if s=='account':return tap('장비 관리',1150,139,o,C('equipment'))
    if s!='equipment':return Wait('장비 관리 보석 목록 확인 중')
    if not f.get('gem_tab'):return tap('보석 관리 탭',669,132,o,C('equipment',gem_tab=True))
    if not f.get('awaken_filter'):
        if f.get('filter_choice'):
            return A('각성 필터 선택',*f['filter_choice'],o,C('equipment',awaken_filter=True))
        # The arrow controls sort direction, not the filter dropdown.
        action = tap('등급 필터 열기',1115,186,o,
                     C('equipment',gem_tab=True,filter_menu=True),
                     C('equipment',gem_tab=True,awaken_filter=True),
                     event='filter_open',timeout=3,max_attempts=1)
        action.source = C('equipment',gem_tab=True,awaken_filter=False,filter_menu=False)
        return action
    tab=f.get('awaken_tab',-1)
    if tab not in range(8):
        return Wait('보석 분류 탭 확인 중',protected=True)
    available=[i for i in AWAKEN_TABS if i not in c.get('awaken_done_tabs',[])]
    if not available:
        return Wait('다크나이츠 제외 · 보석 분류 순회 완료',completed=True)
    active=c.get('awaken_active_tab')
    if active not in available:
        active=tab if tab in available else available[0]
        c['awaken_active_tab']=active
        c['gem_target']={}
        reset_awaken_bottom(c)
    if tab!=active:
        return A('보석 분류 이동: '+AWAKEN_NAMES[active],140,AWAKEN_TAB_Y[active],o,
                 C('equipment',gem_tab=True,awaken_tab=active),event='awaken_tab_changed',
                 timeout=4,max_attempts=1)
    # Explicit visual bottom evidence takes priority over historical motion
    # heuristics, including an old cycle flag or scroll budget.
    if active in c.get('awaken_bottom_tabs',[]):
        # The game retains the category's viewport after awakening. Do not
        # send any more scroll commands for a category already scanned.
        c.update(bottom_hits=2,awaken_forward_cycle=False,awaken_cycle_hits=0)
    elif f.get('awaken_bottom_gap',0)>=16 and f.get('gems') and not f.get('filter_menu'):
        mark_awaken_bottom(c,active)
    elif c['bottom_hits']>=2:
        mark_awaken_bottom(c,active)
    if c['bottom_hits']<2 and (c.get('awaken_forward_cycle') or c['scroll_count']>=160):
        return Wait('각성 목록 하단 이동 정체 · 화면 확인 필요',protected=True)
    if c['bottom_hits']<2:
        c['gem_target']={}
        action=awaken_scroll(o,'gem_scroll')
        if c['bottom_hits']==1:
            # A second, different-length downward probe reduces the chance
            # of mistaking repeating rows for a true bottom.
            action.data['end']=[500,370]
        return action
    cards=f.get('gems',[])
    if not cards:
        if f.get('awaken_empty') is True:
            next_awaken_tab(c)
            return Wait('해당 분류 각성 보석 없음 · 다음 분류')
        return Wait('목록 마지막 보석 인식 실패 · 화면 확인 필요',protected=True)
    # Row-major ordering: last row, then rightmost card in that row.
    lowest=max(g['xy'][1] for g in cards)
    visible=max((g for g in cards if lowest-g['xy'][1]<=10),key=lambda g:g['xy'][0])
    c['gem_target']={**visible,'tab':active,'bottom_rule_v819':True}
    if not visible['selected']:
        return A('목록 마지막 보석 선택',*visible['xy'],o,
                 C('equipment',gem_tab=True,awaken_tab=active,selected_gem=visible['xy']),
                 event='gem_selected',timeout=4,max_attempts=1,on_timeout='gem_selection_failed')
    if f.get('myth_action'):
        c.update(material_bottom=False,material_stalls=0,material_scroll_count=0,
                 material_scroll_hits=0,material_scroll_history=[],gem_material_last=None)
        return tap('보석 신화각성 열기',335,688,o,C('gem_awakening'))
    return Wait('마지막 보석 신화각성 버튼 비활성 · 화면 확인 필요',protected=True)


def same_scroll_scope(before,after):
    return all(before.get(k)==after.get(k) for k in
               ('row','column','selected_grid','grouped','gem_tab','equipment_tab','material_count'))


def signature_distance(x,y):
    try:
        a,b=bytes.fromhex(x),bytes.fromhex(y)
        if len(a)!=len(b) or len(a)<960:return None
        return sum(abs(u-v) for u,v in zip(a,b))/len(a)
    except (TypeError,ValueError):
        return None


def same_breakthrough_page(before,after,material=False):
    if not same_scroll_scope(before,after):return False
    key='materials' if material else 'right_cards'
    a,b=before.get(key,[]),after.get(key,[])
    if len(a)!=len(b):return False
    if any(abs(u['xy'][0]-v['xy'][0])>6 or abs(u['xy'][1]-v['xy'][1])>8 or
           u.get('selected')!=v.get('selected') or u.get('red')!=v.get('red') or
           u.get('empty')!=v.get('empty') for u,v in zip(a,b)):return False
    d=signature_distance(before.get('scroll_text_signature',''),after.get('scroll_text_signature',''))
    if d is not None:return d<=3.0
    # Old synthetic observations and checkpoints lack the new signature.
    return bool(before.get('list_token') and before['list_token']==after.get('list_token'))


def scroll_scope(p, action):
    f=action.source.facts
    return [p.mode,action.event, list(action.source.states),f.get('row'),f.get('column'),
            f.get('selected_grid'),f.get('awaken_tab'),f.get('material_count'),
            bool(action.data.get('up'))]


def scroll_sample(f):
    return {k:f[k] for k in ('list_token','scroll_text_signature','gem_page_signature',
            'awaken_page_signature','cells','gems','materials','right_cards',
            'row','column','selected_grid','grouped','gem_tab','equipment_tab',
            'awaken_tab','material_count') if k in f}


def similar_scroll_sample(p,a,b,event):
    if not same_scroll_scope(a,b) or a.get('awaken_tab')!=b.get('awaken_tab'):
        return False
    if p.mode=='gem_awaken':
        if same_awaken_page(awaken_page(a),awaken_page(b)):return True
        keys=('awaken_page_signature',)
    elif p.mode=='gem_register':
        if same_gem_page(a,b):return True
        keys=('scroll_text_signature','gem_page_signature')
    else:
        if same_breakthrough_page(a,b,event=='material_scroll'):return True
        keys=('scroll_text_signature',)
    # This relaxed comparison is ONLY for choosing a different gesture, not
    # for deciding the actual end or marking a list complete.
    for k in keys:
        d=signature_distance(a.get(k,''),b.get(k,''))
        if d is not None and d<=10:return True
    return False


def observe_scroll(p,a,o):
    c=p.ctx
    if a.data.get('gesture')!='swipe':
        c.pop('scroll_guard_v8126',None)
        return
    scope=scroll_scope(p,a)
    old=c.get('scroll_guard_v8126',{})
    if old.get('scope')!=scope:
        old={'scope':scope,'stalls':0,'history':[],'probe_failed':False}
    before,after=scroll_sample(a.source.facts),scroll_sample(o.facts)
    hist=old.get('history',[])
    stalled=any(similar_scroll_sample(p,x,after,a.event) for x in [before]+hist[-4:])
    old['stalls']=old.get('stalls',0)+1 if stalled else 0
    old['probe_failed']=bool(a.data.get('scroll_probe_v8126') and stalled)
    old['history']=(hist+[before])[-4:] if stalled else [before]
    c['scroll_guard_v8126']=old


def prepare_scroll(p,a):
    if not isinstance(a,Action) or a.data.get('gesture')!='swipe':
        return a
    old=p.ctx.get('scroll_guard_v8126',{})
    if old.get('scope')!=scroll_scope(p,a):
        return a
    if old.get('probe_failed'):
        return Wait('스크롤 길이 변경 후에도 이동 정체 · 화면 확인 필요',protected=True)
    if old.get('stalls',0)>=5:
        x,y=a.xy
        end=a.data['end']
        delta=end[1]-y
        # Shorten within the original safe list region, preserving direction.
        if end[0]==x and abs(delta)>=120:
            a.data['end']=[x,y+int(delta*.55)]
            a.data['duration']=max(250,min(600,a.data.get('duration',600)))
            a.data['scroll_probe_v8126']=True
            a.name+=' · 정체 5회, 짧은 드래그 재검증'
    return a


def same_gem_page(before, after):
    if not same_scroll_scope(before,after):return False
    # Compare visible geometry and the whole text area, even on pages with
    # no red empty slots. A changed text page is not a stationary list.
    old = [(c['left'], c['top'], c['red']) for c in before.get('cells', [])]
    new = [(c['left'], c['top'], c['red']) for c in after.get('cells', [])]
    if len(old) != len(new) or any(a[0] != b[0] or abs(a[1]-b[1]) > 8 or a[2] != b[2]
                                  for a,b in zip(old,new)):
        return False
    d=signature_distance(before.get('scroll_text_signature',''),after.get('scroll_text_signature',''))
    if d is not None:return d<=3.0
    if before.get('list_token') and before.get('list_token') == after.get('list_token'):
        return True
    x, y = before.get('gem_page_signature'), after.get('gem_page_signature')
    if not x or not y:
        return False
    try:
        x,y = bytes.fromhex(x), bytes.fromhex(y)
    except (TypeError, ValueError):
        return False
    if len(x) != 960 or len(y) != 960:
        return False
    return sum(abs(a-b) for a,b in zip(x,y))/len(x) <= 4.5


def completed(p,a,o):
    c=p.ctx;init(c);e=a.event
    observe_scroll(p,a,o)
    if e=='reset_page':c.update(page=0,page_seen=[],bottom_hits=0,scroll_count=0,reset_scroll=p.mode!='gem_register')
    if p.mode=='gem_awaken' and e=='awaken_tab_changed':
        reset_awaken_bottom(c)
        c['gem_target']={}
        return
    if p.mode=='gem_awaken' and e=='gem_material_selected':
        if o.state=='gem_awakening':
            c['gem_material_last']=list(a.xy)
        return
    if p.mode=='gem_awaken' and e in ('gem_scroll','gem_reset_scroll','material_scroll'):
        before,after=awaken_page(a.source.facts),awaken_page(o.facts)
        unchanged=same_awaken_page(before,after)
        material=e=='material_scroll'
        history_key='material_scroll_history' if material else 'awaken_scroll_history'
        hits_key='material_scroll_hits' if material else 'bottom_hits'
        count_key='material_scroll_count' if material else 'scroll_count'
        history=c.setdefault(history_key,[])
        # A-B-A oscillation is not confirmed exhaustion. End a rewind or stop a
        # forward scan rather than issue the same gesture indefinitely.
        cycle=not unchanged and any(same_awaken_page(x,after) for x in history[-4:])
        history.append(before)
        del history[:-4]
        c[hits_key]=c.get(hits_key,0)+1 if unchanged else 0
        c[count_key]=c.get(count_key,0)+1
        if material:
            if not unchanged:c['gem_material_last']=None
            if c[hits_key]>=2:c['material_bottom']=True
            elif cycle or c[count_key]>=40:c['scan_error']=True
        elif e=='gem_reset_scroll' and cycle:c['awaken_rewind_cycle']=True
        elif e=='gem_scroll':
            has_text=bool(after.get('text_cards') and all(v[2] for v in after['text_cards']))
            if unchanged:
                c.update(awaken_cycle_hits=0,awaken_forward_cycle=False)
            elif cycle:
                c['awaken_cycle_hits']=c.get('awaken_cycle_hits',0)+1
                # Real text-identified pages may transiently bounce. Allow two
                # extra probes, but retain a hard stop for a persistent cycle.
                guard=c.get('scroll_guard_v8126',{})
                # Live text observations may use the five-stall probe before
                # stopping. Legacy observations retain their old cycle guard.
                c['awaken_forward_cycle']=(not has_text or
                    (c['awaken_cycle_hits']>=3 and
                     (guard.get('probe_failed') or c.get('scroll_count',0)>=160)))
            else:
                c.update(awaken_cycle_hits=0,awaken_forward_cycle=False)
        return
    if p.mode=='breakthrough' and e in ('account_scroll','account_reset_scroll','material_scroll'):
        material=e=='material_scroll'
        if not same_scroll_scope(a.source.facts,o.facts):
            # No progress or exhaustion may be inferred from a different tab.
            c['scan_error']=True
            return
        unchanged=same_breakthrough_page(a.source.facts,o.facts,material)
        hk='breakthrough_material_hits' if material else 'bottom_hits'
        ck='breakthrough_material_scrolls' if material else 'scroll_count'
        c[hk]=c.get(hk,0)+1 if unchanged else 0
        c[ck]=c.get(ck,0)+1
        if material:
            if c[hk]>=2:c['material_bottom']=True
            elif c[ck]>=40:c['scan_error']=True
        else:
            if e=='account_scroll' and not unchanged:c['page']+=1
            if c[ck]>=80 and c[hk]<2:c['scan_error']=True
        return
    if e in ('account_scroll','account_reset_scroll','gem_scroll','gem_reset_scroll','material_scroll'):
        unchanged=a.data.get('before')==o.facts.get('list_token','')
        if p.mode=='gem_register' and e=='account_scroll':
            unchanged=same_gem_page(a.source.facts,o.facts)
        c['bottom_hits']=c['bottom_hits']+1 if unchanged else 0
        c['scroll_count']+=1
        if not unchanged and e=='account_scroll':c['page']+=1
        if e=='material_scroll' and c['bottom_hits']>=2:c['material_bottom']=True
        # A non-converging list is exposed, never treated as successful completion.
        if c['scroll_count']>(40 if p.mode=='gem_register' else 250) and not (p.mode=='gem_register' and c['bottom_hits']>=2):c['scan_error']=True
    elif e=='gem_registered':
        c['registered']+=1;c['gem_cell']=None;c['armed']='';c['bottom_hits']=0
    elif e=='transcend_ready':c['upgrade_stage']='transcend_ready'
    elif e=='transcended':c['upgrade_stage']='after_transcend'
    elif e=='equipment_evolved':c['upgrade_stage']='gold'
    elif e=='arm_gold':c['armed']='gold'
    elif e=='upgrade_done':mark_upgrade(c,o.facts)
    elif e=='gem_awakened':
        t=c.get('gem_target',{}).get('type')
        if t in c['gem_counts']:c['gem_counts'][t]+=1
        c['gem_turn']=(c['gem_turn']+1)%3
    elif e=='gem_awaken_return':
        active=c.get('awaken_active_tab')
        c.update(gem_target={},gem_seek='',gem_material_last=None)
        # Retain the group's initial bottom receipt, while clearing only the
        # transient selection state. A new group has its own initial scan.
        if active in c.get('awaken_bottom_tabs',[]):
            mark_awaken_bottom(c,active)
        else:
            reset_awaken_bottom(c)

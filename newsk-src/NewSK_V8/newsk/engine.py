"""Persistent observation/action supervisor shared by all eight modes."""
import json
import time
from collections import deque
from .runtime_policy import speed_config, input_delay, Repetition
from .return_recovery import can_reconcile, archive_and_replan
from .summon_stats import SummonStats

from .types import Action, Wait, A, C, REPEAT_UI_DELAY, fast_summon_event, SUMMON_PURCHASE_EVENTS
from .transport import TransportUnavailable
from .vision import UNKNOWN_STATES, frame_distance


class Engine:
    def __init__(self, planner, transport, detector, checkpoint, journal, stop,
                 status=lambda *_: None, advisor=None, clock=time.monotonic, wall=time.time, summon_price=200, runtime=None, heartbeat=None):
        self.planner, self.transport, self.detector = planner, transport, detector
        self.checkpoint, self.journal, self.stop = checkpoint, journal, stop
        self.status, self.advisor, self.clock, self.wall = status, advisor, clock, wall
        self.summon_stats = SummonStats(clock, summon_price)
        self.runtime=runtime or {}
        self.heartbeat=heartbeat or (lambda:None)
        self.speed=speed_config(self.runtime.get('mode_speeds'),planner.mode)
        self.repetition=Repetition()
        self.session_errors=0
        self.verified_relaunches=0
        self.game_relaunch_attempts=0
        self.transition_reason=''
        self._repeat_detected=False
        self._screen_since=clock()
        self._screen_reference=None
        self._last_memory_check=-1e9
        self._memory_high=0
        self._last_memu_attempt=-1e9
        self._memu_attempts=0
        self._restart_requested=False
        self._recent_actions=deque(maxlen=8)
        self.pending = None
        self.last_obs = None
        self.last_state = ''
        self.last_progress = clock()
        self.wait_since = clock()
        self.last_status = ''
        self.retry_after = 0
        self.failures = 0
        self.recoveries = 0
        self.saved = ''
        self.finished = False
        self.stable = 0
        self.last_fingerprint = ''
        self._matches = 0
        self._source_frames = 0
        self._gem_return_signature = None
        self._gem_return_frames = 0
        self._ready_obs = None
        self._network_attempts = 0
        self._network_started = None
        self._pause_reason = ''
        self._navigation_key = None
        self._navigation_repeat = 0
        self._navigation_reported = False
        self._entry_previous = None
        self._entry_frames = 0
        self._entry_stable_since = None
        self._game_component_checked=False

    def _action_delay(self, action):
        return input_delay(action,self.speed)

    def _single_accessory_selection(self, action):
        return (self.planner.mode == 'accessory'
                and action.name == '판매 대상 자동 선택'
                and action.xy == (535,443)
                and action.source.facts.get('category') == 1)

    def restore(self):
        saved = self.checkpoint.load()
        if not saved:
            return
        self.planner.ctx = saved['context']
        pending = saved.get('pending')
        if self.planner.mode=='gem_awaken' and not self.planner.ctx.get('bottom_rule_v819'):
            c=self.planner.ctx
            c.update(bottom_rule_v819=True,awaken_active_tab=None,awaken_done_tabs=[],
                     gem_reset=False,bottom_hits=0,scroll_count=0,awaken_scroll_history=[],
                     awaken_forward_cycle=False,awaken_rewind_cycle=False,awaken_partial_scan=False)
            c.pop('scan_error',None)
            # Keep only an unresolved final awakening transaction, including its
            # target for receipt accounting. Old selection/navigation is stale.
            if not pending or pending['action'].get('kind')!='commit':
                c.update(gem_target={},gem_seek='',gem_material_last=None)
                pending=None
                self.journal.event('resume','마지막 보석 방식으로 변경 · 목록 재탐색')
        if (self.planner.mode == 'gem_awaken' and pending
                and pending['action'].get('name') == '각성 재료 보석 선택'
                and pending['action'].get('kind') != 'commit'
                and pending['action'].get('event')!='gem_material_selected'):
            # Old material selection can be re-observed without replaying a tap.
            pending = None
            self.journal.event('resume','이전 재료 선택 명령 폐기 · 경고 무시 상태부터 확인')
        if (self.planner.mode == 'gem_awaken' and pending
                and pending['action'].get('event') == 'filter_open'
                and pending['action'].get('kind') != 'commit'
                and tuple(pending['action'].get('xy', ())) != (1115,154)):
            # Old navigation clicked the sort arrow. Re-observe before opening
            # the filter; do not replay that obsolete coordinate.
            pending = None
            self.journal.event('resume','이전 등급 필터 화살표 명령 폐기 · 현재 화면 재검사')
        if self.planner.mode == 'gem_awaken' and not self.planner.ctx.get('awaken_scroll_v816'):
            c = self.planner.ctx
            c.update(awaken_scroll_v816=True,gem_reset=True,bottom_hits=0,scroll_count=0,
                     awaken_scroll_history=[],awaken_partial_scan=False,
                     awaken_rewind_cycle=False,awaken_forward_cycle=False,
                     material_scroll_history=[],material_scroll_count=0,material_scroll_hits=0)
            c.pop('scan_error',None)
            if pending and pending['action'].get('event') in ('gem_scroll','gem_reset_scroll','material_scroll') and pending['action'].get('kind')!='commit':
                pending=None
                self.journal.event('resume','이전 각성 스크롤 명령 폐기 · 현재 보석 목록 재검사')
        if self.planner.mode=='gem_awaken' and not self.planner.ctx.get('awaken_bounce_v8120'):
            c=self.planner.ctx
            c.update(awaken_bounce_v8120=True,bottom_hits=0,scroll_count=0,
                     awaken_scroll_history=[],awaken_forward_cycle=False,
                     awaken_rewind_cycle=False)
            c.pop('scan_error',None)
            if pending and pending['action'].get('event') in ('gem_scroll','gem_reset_scroll') and pending['action'].get('kind')!='commit':
                pending=None
            self.journal.event('resume','각성 목록 반동 오인 기록 초기화 · 현재 분류에서 하단 재확인')
        if self.planner.mode=='gem_awaken' and not self.planner.ctx.get('awaken_text_v8121'):
            c=self.planner.ctx
            c.update(awaken_text_v8121=True,bottom_hits=0,scroll_count=0,
                     awaken_scroll_history=[],awaken_forward_cycle=False,
                     awaken_cycle_hits=0,awaken_rewind_cycle=False)
            c.pop('scan_error',None)
            if pending and pending['action'].get('event') in ('gem_scroll','gem_reset_scroll') and pending['action'].get('kind')!='commit':
                pending=None
            self.journal.event('resume','각성 아이콘 해시 오인 초기화 · 보석 문구 기준 하단 재확인')
        if self.planner.mode=='gem_awaken' and not self.planner.ctx.get('awaken_gap_v8122'):
            c=self.planner.ctx
            c.update(awaken_gap_v8122=True,bottom_hits=0,scroll_count=0,
                     awaken_scroll_history=[],awaken_forward_cycle=False,
                     awaken_cycle_hits=0,awaken_rewind_cycle=False)
            c.pop('scan_error',None)
            if pending and pending['action'].get('event') in ('gem_scroll','gem_reset_scroll') and pending['action'].get('kind')!='commit':
                pending=None
            self.journal.event('resume','각성 목록 빈 공간 직접 검사 · 기존 스크롤 기록 초기화')
        if self.planner.mode=='gem_awaken' and not self.planner.ctx.get('awaken_once_v8123'):
            c=self.planner.ctx
            c['awaken_once_v8123']=True
            active=c.get('awaken_active_tab')
            target=c.get('gem_target') or {}
            scanned=c.setdefault('awaken_bottom_tabs',[])
            if (active in (2,3,4,5,6,7) and active not in scanned
                    and (c.get('bottom_hits',0)>=2
                         or (target.get('bottom_rule_v819') and target.get('tab')==active))):
                scanned.append(active)
            if active in scanned:
                c.update(bottom_hits=2,awaken_forward_cycle=False,awaken_cycle_hits=0)
                if pending and pending['action'].get('event') in ('gem_scroll','gem_reset_scroll') and pending['action'].get('kind')!='commit':
                    pending=None
            self.journal.event('resume','각성 그룹별 최초 하단 탐색 기록 유지 · 반복 스크롤 방지')
        if self.planner.mode in ('gem_awaken','gem_register','breakthrough') and not self.planner.ctx.get('scroll_probe_upgrade_v8126'):
            c=self.planner.ctx
            c['scroll_probe_upgrade_v8126']=True
            c.pop('scroll_guard_v8126',None)
            if self.planner.mode=='gem_awaken' and c.get('awaken_active_tab') not in c.get('awaken_bottom_tabs',[]):
                c.update(awaken_forward_cycle=False,awaken_cycle_hits=0)
            if pending and pending['action'].get('event') in ('account_scroll','account_reset_scroll','material_scroll','gem_scroll','gem_reset_scroll') and pending['action'].get('kind')!='commit':
                pending=None
            self.journal.event('resume','스크롤 정체 재검증 적용 · 기존 그룹 도달 및 거래 기록 유지')
        if self.planner.mode=='gem_awaken' and not self.planner.ctx.get('awaken_short_gap_v8125'):
            c=self.planner.ctx
            c['awaken_short_gap_v8125']=True
            active=c.get('awaken_active_tab')
            if active not in c.get('awaken_bottom_tabs',[]):
                c.update(bottom_hits=0,scroll_count=0,awaken_scroll_history=[],
                         awaken_forward_cycle=False,awaken_cycle_hits=0)
            if pending and pending['action'].get('event') in ('gem_scroll','gem_reset_scroll') and pending['action'].get('kind')!='commit':
                pending=None
            c.pop('scan_error',None)
            self.journal.event('resume','완전한 마지막 카드 및 짧은 하단 여백 재검사 · 그룹 완료 기록 유지')
        if self.planner.mode in ('gem_register','breakthrough') and not self.planner.ctx.get('scroll_scope_v8124'):
            c=self.planner.ctx
            c.update(scroll_scope_v8124=True,bottom_hits=0,scroll_count=0,
                     breakthrough_material_hits=0,breakthrough_material_scrolls=0)
            c.pop('scan_error',None)
            if pending and pending['action'].get('event') in ('account_scroll','account_reset_scroll','material_scroll') and pending['action'].get('kind')!='commit':
                pending=None
            self.journal.event('resume','목록별 스크롤 판정 갱신 · 기존 완료 및 거래 기록 유지')
        if self.planner.mode == 'gem_register':
            c = self.planner.ctx
            if not c.get('gem_end_v816'):
                c.update(gem_end_v816=True,bottom_hits=0,scroll_count=0)
                c.pop('scan_error',None)
                if pending and pending['action'].get('event') in ('account_scroll','account_reset_scroll') and pending['action'].get('kind')!='commit':
                    pending=None
                    self.journal.event('resume','이전 목록 끝 판정 초기화 · 현재 탭 재검사')
                if pending is None:
                    self._save(force=True)
            if not c.get('gem_list_down_v815'):
                c.update(gem_list_down_v815=True, reset_scroll=False, bottom_hits=0, scroll_count=0)
            if pending and pending['action'].get('name') == '빈 보석 칸 선택' and pending['action'].get('kind') != 'commit' and not c.get('gem_select_v817'):
                pending = None
                self.journal.event('resume','이전 보석 선택 명령 폐기 · 선택 테두리 재검사')
            c['gem_select_v817'] = True
            if pending:
                old = Action.read(pending['action'])
                if old.kind != 'commit' and old.event in ('account_reset_scroll','account_scroll'):
                    # Old direction/rewind navigation is reversible. Do not replay it.
                    if old.event == 'account_reset_scroll' or old.data.get('end',[0,720])[1] >= old.xy[1]:
                        pending = None
                        c.update(reset_scroll=False,bottom_hits=0,scroll_count=0)
                        self.journal.event('resume','이전 보석 스크롤 명령 폐기 · 현재 화면부터 검사')
                        self._save(force=True)
        if self.planner.mode=='hero' and not self.planner.ctx.get('strength_five_v8127'):
            c=self.planner.ctx
            c['strength_five_v8127']=True
            # Do not approve a confirmation opened before the new material guard.
            # Already-sent irreversible strengthening commands stay pending.
            if not pending or pending['action'].get('kind')!='commit':
                if c.get('armed')=='strength':c['armed']=''
                if pending and pending['action'].get('event')=='arm_strength':
                    pending=None
                    self.journal.event('resume','이전 강화 확인 명령 폐기 · 5성 재료 체크 재검사')
        if pending:
            restored=Action.read(pending['action'])
            restored.delay=self._action_delay(restored)
            if self._single_accessory_selection(restored):
                # Upgrade already-sent pre-8.1.11 intents without replaying them.
                restored.max_attempts = 1
                restored.timeout = max(restored.timeout, 5)
            if restored.name == '강화 등급 선택창 열기' and restored.kind != 'commit':
                restored.xy = (567,150)
                pending['attempt'] = 1
            if restored.event == 'repeat_opened':
                restored.max_attempts=1
                if self.planner.mode!='soul_auto':
                    restored.source = C('summon_result')
            pending['action']=restored.dump()
            self.pending = pending
            age = max(0, min(3600, self.wall() - pending.get('sent_wall', self.wall())))
            self.pending['_sent'] = self.clock() - age
            self.journal.event('resume', '이전 진행 단계 복원: ' + pending['action']['name'])
        else:
            self.journal.event('resume', '이전 진행 위치 복원')
            self._save(force=True)

    def _save(self, pending=None, force=False):
        value = {'context': self.planner.ctx, 'pending': self.pending if pending is None else pending}
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=False)
        if force or encoded != self.saved:
            self.checkpoint.save(value['context'], value['pending'])
            self.saved = encoded

    def tell(self, text):
        self.status(text)
        if text != self.last_status:
            self.journal.event('status', text)
            self.last_status = text

    def _send(self, action, obs, attempt=1):
        if self.stop.is_set():
            raise InterruptedError('사용자 정지')
        action.delay = self._action_delay(action)
        if action.data.get('gesture')=='swipe' and self.planner.mode in self.runtime.get('mode_speeds',{}):
            action.data['duration']=self.speed['drag']
        if action.kind == 'commit' and not obs.local:
            raise RuntimeError('AI 단독 판단으로 최종 명령을 보낼 수 없습니다.')
        if self.planner.mode == 'gem_register' and action.data.get('gesture') == 'swipe':
            if action.data['end'][1] >= action.xy[1]:
                raise RuntimeError('보석 목록 역방향 스크롤 차단')
        pending = {'action': action.dump(), 'attempt': attempt,
                   'sent_wall': self.wall(), '_sent': self.clock(),
                   'source_fingerprint': obs.fingerprint}
        if action.event=='repeat_opened':
            # A repeated-button touch is one-shot, including restored actions.
            if attempt!=1:raise RuntimeError('한번 더 중복 터치 차단')
            pending['repeat_result_token']=obs.facts.get('result_token','')
        # A durable intent MUST exist before the first touch. If writing fails,
        # the touch is not sent. No process restart can silently repeat a commit.
        self.checkpoint.save(self.planner.ctx, pending)
        self.pending = pending
        self._matches = self._source_frames = 0
        self._gem_return_signature = None
        self._gem_return_frames = 0
        self.planner.ctx['inputs'] = self.planner.ctx.get('inputs', 0) + 1
        self._recent_actions.append({'action':action.name,'state':obs.state})
        self.journal.event('tap', action.name, xy=list(action.xy), kind_of_action=action.kind,
                           attempt=attempt, state=obs.state)
        self.tell(action.name + (f' · 재시도 {attempt}' if attempt > 1 else ''))
        gesture=action.data.get('gesture')
        if gesture=='burst':
            self.transport.burst(action.xy,action.data['second'])
        elif gesture=='swipe':
            self.journal.event('swipe', action.name, start=list(action.xy), end=action.data['end'], duration=action.data.get('duration',600))
            self.transport.swipe(*action.xy,*action.data['end'],action.data.get('duration',600))
        else:
            self.transport.tap(*action.xy)
        # Measure the configured sleep AFTER the ADB input finishes.
        self.pending['_sent']=self.clock()
        self.pending['sent_wall']=self.wall()
        self._save(force=True)

    def _summon_receipt(self, obs, purchase=False):
        # A skip animation is not a completed draw. Carry one outstanding
        # receipt through the skip flow and checkpoint it with the action.
        c=self.planner.ctx
        if not obs.local:
            return
        if purchase:
            c['summon_result_due_v8129']=True
        if not c.get('summon_result_due_v8129'):
            return
        if obs.state=='summon_result':
            if self.planner.mode=='soul_auto' and obs.facts.get('soul_result') is not True:
                return
            c.pop('summon_result_due_v8129',None)
            self.summon_stats.record()
        elif obs.state in ('hero_overflow','hero_inventory_full','equipment_full','purchase_first','purchase_repeat','home','shop','hero','equipment'):
            c.pop('summon_result_due_v8129',None)

    def _finish(self, action, obs):
        self.journal.event('verified', action.name, destination=obs.state, facts=obs.facts)
        self.planner.completed(action, obs)
        self._repeat_detected=self.repetition.record(action,obs)
        if action.event in SUMMON_PURCHASE_EVENTS:
            self._summon_receipt(obs,purchase=True)
        elif action.event=='summon_skip_clicked':
            self._summon_receipt(obs)
        self.pending = None
        self._matches = self._source_frames = 0
        # A sequence of acknowledged navigation inputs is not necessarily progress.
        # Watch repeated scroll/selection/open actions separately from receipt timers.
        key = ((self.planner.mode, action.name, obs.state)
               if action.kind != 'commit' else None)
        if key is not None and key == self._navigation_key:
            self._navigation_repeat += 1
        else:
            self._navigation_key = key
            self._navigation_repeat = 1 if key is not None else 0
            self._navigation_reported = False
        self.last_progress = self.wait_since = self.clock()
        self.failures = 0
        self._save(force=True)
        self._ready_obs = (obs,self.clock())

    def _observe(self):
        if self._ready_obs is not None:
            obs,at=self._ready_obs; self._ready_obs=None
            if self.clock()-at < .20:return obs
        img = self.transport.capture()
        obs = self.detector.observe(img, self.planner.mode)
        self.journal.remember(obs)
        if obs.state != self.last_state:
            self.journal.event('state', '', state=obs.state, facts=obs.facts)
            self.last_state = obs.state
            self.wait_since = self.clock()
        signature = json.dumps([obs.state, obs.facts], sort_keys=True, ensure_ascii=False)
        if signature == self.last_fingerprint:
            self.stable += 1
        else:
            self.stable = 1
            self.last_fingerprint = signature
        self.last_obs = obs
        return obs

    def _reconcile_top_level_return(self,obs):
        if not self.pending:return False
        action=Action.read(self.pending['action'])
        elapsed=self.clock()-self.pending['_sent']
        if not can_reconcile(self.planner.mode,action,obs,self.stable,elapsed):
            return False
        if not archive_and_replan(self.planner,action,obs,self.pending.get('sent_wall')):
            return False
        self.pending=None
        self._matches=self._source_frames=0
        self._gem_return_signature=None
        self._gem_return_frames=0
        self._ready_obs=None
        self._navigation_key=None
        self._navigation_repeat=0
        self._navigation_reported=False
        self.repetition.items.clear()
        self._repeat_detected=False
        self.last_progress=self.wait_since=self.clock()
        self.recoveries+=1
        self._save(force=True)
        self.journal.event('recovery','이전 최종 명령 결과 미확인 · 안전한 상위 화면 복귀 확인 · 현재 작업 재탐색',
                           action=action.name,destination=obs.state,verified_success=False)
        self.tell('이전 명령 미확인 기록 보존 · 실제 화면에서 작업 복귀')
        return True

    def _recover(self, reason, obs, protected=False):
        self.tell(('결과 확인 대기: ' if protected else '자동 복구 대기: ') + reason)
        if self.clock() - self.last_progress >= 15:
            try:
                self.journal.snapshot(reason, obs, self.planner.ctx, self.pending)
            except OSError:
                pass
        # AI recovery must not clear or repeat an outstanding one-shot bulk selection.
        if (self.advisor and self.clock() - self.wait_since >= 10
                and not (self.pending and self._single_accessory_selection(Action.read(self.pending['action'])))):
            self._ai(obs)
        return .5 if protected else .25

    def _reconcile_gem_return(self, action, obs):
        # A returned collection view is NOT proof of success when scrolling or
        # switching tabs changed the selected slot. Record uncertainty instead
        # of counting a success or resending the final action.
        f = obs.facts
        if (not obs.local or obs.state != 'account' or not f.get('gem_tab')
                or f.get('grouped') is not False or f.get('row', -1) < 0
                or f.get('column', -1) < 0):
            self._gem_return_signature = None
            self._gem_return_frames = 0
            return False
        # The page hash changes with sparkle even when the visible cells are fixed.
        # Geometry and selection state provide a stable return receipt, not proof
        # of a successful registration.
        cells = tuple(sorted((tuple(k.get('xy', [])), bool(k.get('red')), bool(k.get('selected')))
                             for k in f.get('cells', [])))
        signature = (f['row'], f['column'], tuple(f.get('selected_flat', [])),
                     f.get('occupied_action'), f.get('register_action'), cells)
        self._gem_return_frames = self._gem_return_frames + 1 if signature == self._gem_return_signature else 1
        self._gem_return_signature = signature
        if self._gem_return_frames < 2:
            return False
        c = self.planner.ctx
        target = c.get('gem_cell') or {}
        if not target.get('id'):
            return False  # No identifiable original target: preserve intent.
        skipped = c.setdefault('gem_unverified', {})
        key = f"{c['row']}:{c['column']}"
        if target['id'] not in skipped.setdefault(key, []):
            skipped[key].append(target['id'])
        c.update(gem_cell=None, armed='', page=0, page_seen=[], bottom_hits=0,
                 scroll_count=0, reset_scroll=False)
        self.journal.event('recovery', '보석 등록 결과 불명: 성공 집계 없이 해당 칸 보류, 원래 탭 재검사',
                           target=target, tab=key)
        self.pending = None
        self._matches = self._source_frames = 0
        self._gem_return_signature = None
        self._gem_return_frames = 0
        self.last_progress = self.wait_since = self.clock()
        self.recoveries += 1
        self._save(force=True)
        return True

    def _pause(self, reason, obs):
        self._pause_reason = reason
        self._save(force=True)
        self.journal.event('paused', reason, state=obs.state)
        self.tell(reason)
        self.stop.set()
        return .5

    def _network(self, obs):
        # Interrupt the observer without discarding an uncertain transaction intent.
        c=self.planner.ctx; now=self.wall()
        if self._network_started is None:self._network_started=self.clock()
        if self._network_attempts >= 3:
            return self._pause('서버 재연결 3회 실패 · 연결 확인 후 F6 (기존 결과 기록 보존)', obs)
        last=c.get('network_retry_at',-1e9)
        gap=(3,10,20)[self._network_attempts]
        if 0 <= now-last < gap:return .25
        self._network_attempts+=1
        c['network_retry_at']=now
        self._save(force=True)
        self.journal.event('recovery','서버 연결 실패 → 예 (기존 작업 보존)')
        self.tell('서버 재연결 후 현재 단계 재개')
        self.transport.tap(760,562)
        self.recoveries+=1
        return .7

    def _ai(self, obs):
        advice = self.advisor.poll()
        if advice:
            decision, source_image = advice
            self.journal.event('ai', 'AI 판단: ' + decision.reason, action=getattr(decision,'action','wait'))
            fresh=self.stable>=2 and frame_distance(source_image,obs.image)<2.0
            pending_commit=bool(self.pending and self.pending['action'].get('kind','commit')=='commit')
            choice=(self.advisor.recovery_choice(decision,pending_commit)
                    if hasattr(self.advisor,'recovery_choice') else 'wait')
            if fresh and choice=='resume_workflow' and not pending_commit and obs.state not in UNKNOWN_STATES:
                self.pending=None
                if self.planner.mode in ('hero','exclusive','accessory','gear','gem'):
                    self.planner.ctx.update(phase='auto',armed='')
                self._save(force=True)
                self.journal.event('ai_recovery','현재 화면에서 다음 단계 재판단')
                self.recoveries+=1
            elif fresh and choice in ('back','home','close_popup','retry_connection'):
                if pending_commit:
                    # The original durable commit remains intact during network recovery.
                    if choice=='retry_connection':
                        self._save(force=True)
                        self.transport.tap(decision.x,decision.y)
                        self.retry_after=self.clock()+.7
                        self.recoveries+=1
                else:
                    known=('home','hero','equipment','account','shop','summon_result','purchase_first',
                           'purchase_repeat','strength','fusion','multi','sale','gem_awakening',
                           'transcend','equipment_enhance','gem_awaken_result')
                    action=A('AI 복구: '+choice,decision.x,decision.y,obs,C(*known),
                             max_attempts=1,timeout=5,delay=.15,event='ai_recovered',data={'server_response':choice=='retry_connection'})
                    self.pending=None
                    self._send(action,obs)
                    self.recoveries+=1
            elif (fresh and self.pending is None and obs.state in UNKNOWN_STATES
                  and self.advisor.allow_retry(decision)):
                action=A('AI 연결 오류 재시도',decision.x,decision.y,obs,
                         C('home','shop','summon_result','purchase_repeat'),max_attempts=1,timeout=5,data={'server_response':True})
                self._send(action,obs)
                self.recoveries+=1
        if self.runtime.get('ai_recent_context') and hasattr(self.advisor,'set_history'):
            self.advisor.set_history(list(self._recent_actions),list(getattr(self.journal,'frames',[])))
        # Known but stalled phases also need AI; restricting this to unknown made it useless.
        self.advisor.request(obs,self.planner.mode,self.planner.ctx.get('phase',''),
                             bool(self.pending and self.pending['action'].get('kind','commit')=='commit'))

    def _remember_soul_game(self,obs):
        if self._game_component_checked or self.planner.mode!='soul_auto' or not obs.local:
            return
        if obs.state not in ('home','shop','summon_result','purchase_repeat','purchase_first'):return
        if obs.state=='summon_result' and not obs.facts.get('soul_result'):return
        if obs.state.startswith('purchase') and not obs.facts.get('soul_purchase'):return
        remember=getattr(self.transport,'remember_game_component',None)
        if not remember:return
        self._game_component_checked=True
        try:component=remember()
        except TransportUnavailable:return
        if component:
            self.planner.ctx['soul_game_component']=component
            self._save(force=True)
            self.journal.event('recovery','영혼 조각: 정상 게임 화면에서 실행 정보 확인')

    def _health_check(self,obs):
        # Enable game restart only for the dedicated mode with verified
        # recovery-to-shop semantics. Other workflows keep their transaction guard.
        if self.planner.mode!='soul_auto' or not obs.local or obs.image is None:return False
        threshold=int(self.runtime.get('freeze_seconds',0))
        limit=int(self.runtime.get('memory_limit_mb',0))
        component=self.planner.ctx.get('soul_game_component')
        if not component or not (threshold or limit):return False
        now=self.clock()
        if self._screen_reference is None or frame_distance(self._screen_reference,obs.image)>2.0:
            self._screen_reference=obs.image.copy();self._screen_since=now
        frozen=(threshold>=60 and now-self._screen_since>=threshold and now-self.last_progress>=threshold)
        # PSS monitoring is not a proof of a leak; restart only after three
        # high readings and at a verified result screen with no pending purchase.
        if now-self._last_memory_check>=120 and hasattr(self.transport,'game_pss_mb'):
            self._last_memory_check=now
            try:
                pss=self.transport.game_pss_mb(component)
                self._memory_high=self._memory_high+1 if pss is not None and limit>0 and pss>=limit else 0
                if pss is not None:self.journal.event('health','게임 PSS %.0f MB'%pss)
            except TransportUnavailable:self._memory_high=0
        safe=(self.pending is None and obs.state=='summon_result' and obs.facts.get('soul_result') is True)
        memory=(limit>0 and self._memory_high>=3 and safe)
        if not (frozen or memory):return False
        if obs.state in ('game_title','app_launcher','app_launcher_blank','network_error','network_connecting'):return False
        if self._restart_requested or self.wall()-self.planner.ctx.get('health_restart_at',-1e9)<300:return False
        restart=getattr(self.transport,'restart_verified_game',None)
        if restart is None:return False
        self.planner.ctx.update(health_restart_at=self.wall(),soul_relaunch_pending=True,
                                launcher_entry_pending=True,launcher_last_wall=self.wall())
        self._save(force=True)
        self._restart_requested=True
        self._memory_high=0
        self.game_relaunch_attempts+=1
        self.recoveries+=1
        self.journal.event('recovery','게임 정지 재실행' if frozen else '게임 메모리 임계치 재실행')
        try:restart(component)
        except TransportUnavailable:self.journal.event('recovery','재실행 결과 미확인 · 화면 재검사')
        return True

    def _launcher_panel(self,obs):
        c=self.planner.ctx
        if not obs.local:return .5
        # This is a positively identified launcher panel, not an arbitrary
        # unknown screen. Persist one close intent per exit/recovery episode.
        if not c.get('launcher_panel_closed_v8135'):
            c.update(launcher_panel_closed_v8135=True,launcher_panel_closed_at=self.wall(),
                     soul_relaunch_pending=True,launcher_entry_pending=True)
            c.setdefault('launcher_last_wall',self.wall()-30)
            self._save(force=True)
            self.tell('미뮤 하단 패널 닫기 1회 · 게임 재실행 준비')
            self.journal.event('recovery','미뮤 하단 X 1회 터치',xy=[1214,637])
            self.transport.tap(1214,637)
            return .5
        if self.wall()-c.get('launcher_panel_closed_at',self.wall())<2:return .5
        # If the panel is slow to disappear, do not click X again. Use the
        # same verified launch path with the existing bounded attempt count.
        return self._blank_launcher(obs)

    def _blank_launcher(self,obs):
        c=self.planner.ctx
        if not obs.local:return .5
        # Preserve the exit evidence even if a launcher panel appears before
        # a second identical frame can be captured.
        if not c.get('soul_relaunch_pending'):
            c['soul_relaunch_pending']=True
            self._save(force=True)
        if self.stable<2:return .5
        if c.get('launcher_attempts',0)>=2:
            return self._pause('미뮤 빈 홈에서 게임 재실행 2회 실패 · 직접 확인 후 F6',obs)
        if self.wall()-c.get('launcher_last_wall',-1e9)<30:return .5
        component=c.get('soul_game_component')
        launch=getattr(self.transport,'open_verified_game',None)
        home=getattr(self.transport,'home_key',None)
        if not (component and launch) and not home:
            return self._pause('미뮤 빈 홈 · 실행 정보 없음 · 게임 직접 실행 후 F6',obs)
        c.update(launcher_attempts=c.get('launcher_attempts',0)+1,
                 launcher_last_wall=self.wall(),launcher_entry_pending=True,
                 launcher_entry_tapped=False,soul_relaunch_pending=True)
        c.pop('title_taps_v813',None)
        c.pop('title_last_wall',None)
        self._network_started=None
        self._network_attempts=0
        self._save(force=True)
        if component and launch:
            self.game_relaunch_attempts+=1
            self.tell('미뮤 빈 홈 감지 · 확인된 게임 직접 재실행')
            self.journal.event('relaunch','빈 미뮤 홈 → 확인된 실행 정보로 NewSK 재실행')
            try:launch(component)
            except TransportUnavailable:
                # An uncertain launch is not repeated immediately. Observe first.
                self.journal.event('recovery','직접 실행 결과 미확인 · 화면 재검사')
        else:
            self.tell('미뮤 빈 홈 감지 · HOME 키로 아이콘 복원 시도')
            self.journal.event('recovery','빈 미뮤 홈 → HOME 키 1회')
            home()
        self.recoveries+=1
        return .5

    def _launcher(self, obs):
        # Relaunch is independent of the pending game transaction. Never replace
        # or mark that transaction successful merely because the game exited.
        c = self.planner.ctx
        attempts = c.get('launcher_attempts', 0)
        if not obs.local or self.stable < 2:
            self.tell('게임 종료 감지 · 미뮤 홈 화면 재확인')
            return .5
        if attempts >= 2:
            self.tell('게임 재실행 2회 후에도 미뮤 홈입니다. 게임을 직접 실행해 주세요.')
            return 1
        if self.wall() - c.get('launcher_last_wall', 0) < 30:
            self.tell('게임 재실행 대기 · 기존 작업 기록 보존')
            return .5
        xy = obs.facts.get('launch_xy')
        if not xy or len(xy) != 2:
            return .5
        c.update(launcher_attempts=attempts+1,launcher_last_wall=self.wall(),
                 launcher_entry_pending=True,launcher_entry_tapped=False)
        if self.planner.mode=='soul_auto':
            c['soul_relaunch_pending']=True
        c.pop('title_taps_v813',None)
        c.pop('title_last_wall',None)
        self._entry_previous = None
        self._entry_frames = 0
        self._entry_stable_since = None
        self._network_started = None
        self._network_attempts = 0
        self._save(force=True)  # Persist retry bound before touching the launcher.
        self.journal.event('relaunch','게임 종료 감지 → 확인된 NewSK 아이콘 실행',attempt=attempts+1)
        self.tell('NewSK 재실행 · 구매/등록 결과 미확인 기록은 유지')
        self.game_relaunch_attempts+=1
        self.transport.tap(*xy)
        self.recoveries += 1
        return .5

    def _launcher_entry(self, obs):
        # Unknown screens are never touched merely because an app was restarted.
        c = self.planner.ctx
        age = max(0, self.wall() - c.get('launcher_last_wall', self.wall()))
        if age >= 90:
            return self._pause('재실행 후 메인 진입 미확인 · 직접 화면 확인 후 F6', obs)
        self.tell('재실행 후 타이틀/메인 화면 인식 대기')
        return .5

    def _title_entry(self, obs):
        c = self.planner.ctx
        if not obs.local:
            return .5
        count = c.get('title_taps_v813',0)
        if count >= 3:
            self.tell('타이틀 3회 터치 완료 · 메인 진입 확인 중')
            if self.wall() - c.get('title_last_wall',self.wall()) >= 90:
                return self._pause('타이틀 3회 터치 후 진입 미확인 · 수동 확인',obs)
            return .5
        if self.stable < 2 or self.wall() - c.get('title_last_wall',-1e9) < .5:
            return .5
        c['title_taps_v813'] = count+1
        c['title_last_wall'] = self.wall()
        self._save(force=True)
        self.journal.event('relaunch_entry',f'타이틀 화면 터치 {count+1}/3',xy=[640,360])
        self.tell(f'타이틀 화면 터치 {count+1}/3')
        self.transport.tap(640,360)
        self.recoveries += 1
        return .5

    def step(self):
        if self.stop.is_set():
            raise InterruptedError('사용자 정지')
        now = self.clock()
        if now < self.retry_after:
            return min(.25, self.retry_after - now)
        if self.pending:
            action = Action.read(self.pending['action'])
            remaining = action.delay - (now - self.pending['_sent'])
            if remaining > 0:
                return min(.20, remaining)
        obs = self._observe()
        if obs.state=='app_launcher_panel' and self.planner.mode=='soul_auto':
            return self._launcher_panel(obs)
        if obs.state=='app_launcher_blank' and self.planner.mode=='soul_auto':
            return self._blank_launcher(obs)
        self._remember_soul_game(obs)
        if obs.state == 'app_launcher':
            return self._launcher(obs)
        if obs.state == 'game_title':
            if self.planner.mode=='soul_auto' and obs.local:
                self.planner.ctx['soul_relaunch_pending']=True
                self._save()
            return self._title_entry(obs)
        if self.planner.mode=='soul_auto' and obs.local:
            c=self.planner.ctx
            # Some clients reopen the shop directly after a crash/relaunch.
            # Shop recovery requires the durable relaunch marker and verified
            # soul offer; a normal pending purchase never expires just by age.
            home=obs.state=='home'
            shop=(obs.state=='shop' and obs.facts.get('tab')==0 and
                  obs.facts.get('offer_soul_auto') is True and bool(c.get('soul_relaunch_pending')))
            recovery=(home and (c.get('soul_relaunch_pending') or self.pending is not None or
                                c.get('summon_result_due_v8129'))) or shop
            if recovery:
                if self.stable<2:return .1
                uncertain=(bool(c.pop('summon_result_due_v8129',False)) or
                           bool(self.pending and self.pending['action'].get('kind')=='commit'))
                if uncertain:
                    c['soul_unverified']=c.get('soul_unverified',0)+1
                self.pending=None
                self._matches=self._source_frames=0
                relaunched=c.pop('soul_relaunch_pending',None)
                self._restart_requested=False
                self._screen_reference=None
                if relaunched and self.verified_relaunches<self.game_relaunch_attempts:
                    self.verified_relaunches+=1
                for key in ('launcher_attempts','launcher_last_wall','launcher_entry_pending',
                            'launcher_entry_tapped','title_taps_v813','title_last_wall',
                            'launcher_panel_closed_v8135','launcher_panel_closed_at'):
                    c.pop(key,None)
                self._entry_previous=None
                self._entry_frames=0
                self._entry_stable_since=None
                self._network_started=None
                self._network_attempts=0
                self.last_progress=self.wait_since=self.clock()
                c.update(phase='summon',summon_next='repeat')
                self._save(force=True)
                self.journal.event('recovery',
                                   '영혼 조각: 소환상점 직접 복귀 확인 · 새 소환 진입' if shop else
                                   '영혼 조각: 메인 복귀 확인 · 새 소환상점 진입',
                                   previous_purchase_unverified=uncertain)
        if (self.planner.mode=='soul_auto' and obs.local and self.stable>=2 and
            (obs.state=='summon_result' and obs.facts.get('soul_result') is True or
             obs.state in ('purchase_first','purchase_repeat') and obs.facts.get('soul_purchase') is True)):
            c=self.planner.ctx
            if c.pop('launcher_panel_closed_v8135',None):
                c.pop('launcher_panel_closed_at',None)
                self._save(force=True)
        if self._reconcile_top_level_return(obs):return .05
        if self._health_check(obs):return .5
        if obs.local and obs.state not in UNKNOWN_STATES and obs.state not in ('network_error','network_connecting') and self.stable >= 2:
            if self.planner.ctx.pop('title_taps_v813',None) is not None:
                self.planner.ctx.pop('title_last_wall',None)
                self._save(force=True)
        if obs.local and obs.state not in UNKNOWN_STATES and obs.state != 'network_error' and self.stable >= 2:
            if obs.state != 'network_connecting' and self.planner.ctx.pop('launcher_attempts', None) is not None:
                self.planner.ctx.pop('launcher_last_wall', None)
                self.planner.ctx.pop('launcher_entry_pending', None)
                self.planner.ctx.pop('launcher_entry_tapped', None)
                self._entry_previous = None
                self._entry_frames = 0
                self._entry_stable_since = None
                self._save(force=True)
        if obs.state == 'network_error':
            return self._network(obs)
        if obs.state == 'network_connecting' or (self._network_started is not None and obs.state in UNKNOWN_STATES):
            if self._network_started is None:self._network_started=self.clock()
            if self.clock()-self._network_started >= 90:
                return self._pause('서버 접속 90초 초과 · 연결 확인 후 F6 (기존 결과 기록 보존)', obs)
            self.tell('서버 접속 시도 중 · 클릭 보류')
            return .5
        if self.planner.ctx.get('launcher_entry_pending') and obs.state in UNKNOWN_STATES:
            return self._launcher_entry(obs)
        if obs.local and obs.state not in UNKNOWN_STATES and self.stable >= 2:
            self._network_attempts=0
            self._network_started=None
        if obs.state == 'strength_high_grade_warning' and obs.local and self.planner.mode == 'hero':
            if self.pending and self.pending['action'].get('kind') != 'commit':
                self.pending=None
                self.planner.ctx['armed']=''
            return self._pause('고등급 영웅 재료 경고 · 재료 확인 후 직접 취소 또는 승인하고 F6', obs)
        if self.pending:
            action = Action.read(self.pending['action'])
            if (obs.state=='hero_inventory_full' and self.planner.mode=='hero'
                    and action.event in ('first_summon','summon_bought','repeat_opened')):
                self.journal.event('rejected','영웅 공간 부족: 소환 거부 확인, 구매 재전송 없이 정리로 이동')
                self._finish(action,obs)
                return .02
            elapsed = self.clock() - self.pending['_sent']
            matched = obs.local and any(c.matches(obs) for c in action.expected)
            if action.event=='gem_material_selected' and obs.state=='gem_awakening':
                matched=(matched and obs.facts.get('material_selection_consistent') is not False
                         and list(action.xy) in [m['xy'] for m in obs.facts.get('materials',[]) if m['selected']])
            if action.data.get('require_transition'):
                receipt_token=action.data.get('result_token')
                changed=(obs.facts.get('result_token')!=receipt_token if receipt_token and obs.state=='summon_result'
                         else obs.state in ('summon_skip','hero_overflow','equipment_full') if receipt_token
                         else obs.fingerprint != self.pending.get('source_fingerprint'))
                if changed:self.pending['transition_seen'] = True
                matched = matched and bool(self.pending.get('transition_seen'))
            receipt=action.data.get('receipt_changed')
            if receipt:
                matched=matched and bool(obs.facts.get(receipt)) and obs.facts.get(receipt)!=action.data.get('before')
            self._matches = self._matches + 1 if matched else 0
            if self._matches >= action.confirmations:
                self._finish(action, obs)
                # Reuse the positively recognized local screen immediately;
                # purchase commits are still never resent while unresolved.
                if fast_summon_event(action.event,action.data):
                    return 0
                return 0 if self.planner.mode == 'soul' else .02
            # Old saved V8.1.2 repeat actions also ignore volatile result hashes.
            source = obs.local and (obs.state == 'summon_result' if action.event == 'repeat_opened' and self.planner.mode!='soul_auto' else action.source.matches(obs))
            if (self.planner.mode == 'gem_register' and action.name == '빈 보석 칸 선택'
                    and obs.local and obs.state == 'account'):
                f = obs.facts
                c = self.planner.ctx
                target = c.get('gem_cell') or {}
                # Volatile page signatures must not block retry of a reversible
                # selection. Only retry the same visible red empty card/tab.
                source = (f.get('row') == c['row'] and f.get('column') == c['column']
                          and f.get('gem_tab') is True and f.get('grouped') is False
                          and any(k['id'] == target.get('id') and k['xy'] == list(action.xy)
                                  and k['red'] for k in f.get('cells', [])))
                if elapsed >= action.timeout and not source:
                    self.journal.event('redirect', '보석 선택 대상 변경 · 현재 화면 재검사')
                    c.update(gem_cell=None, armed='')
                    self.pending = None
                    self._save(force=True)
                    return .02
            self._source_frames = self._source_frames + 1 if source else 0
            # A stable account return can be reconciled early, without waiting 30s.
            # Unknown/modal states still keep the original durable commit pending.
            if action.event == 'gem_registered':
                if not matched and elapsed >= 2.0:
                    if self._reconcile_gem_return(action, obs):
                        return .02
                else:
                    self._gem_return_signature = None
                    self._gem_return_frames = 0
            if (self.planner.mode == 'sweep' and action.event == 'sweep_committed'
                    and obs.local and obs.state == 'sweep_start' and self.stable >= 2
                    and elapsed >= action.timeout):
                c=self.planner.ctx
                c['sweeps_unverified']=c.get('sweeps_unverified',0)+1
                c['armed']=''
                self.journal.event('recovery','소탕 결과 미확인 · 시작 화면 복귀 확인, 성공 집계 없이 새 소탕 단계로 이동')
                self.pending=None
                self._matches=self._source_frames=0
                self.last_progress=self.wait_since=self.clock()
                self.recoveries+=1
                self._save(force=True)
                return .02
            if (action.event=='repeat_opened' and obs.local and obs.state=='summon_result'
                    and obs.facts.get('slot_state')=='low'):
                # Old checkpoint may have tapped repeat despite insufficient room.
                # Do not authorize a purchase even if the modal appears later.
                self.planner.ctx.pop('slot_clearance_v8138',None)
                self.pending=None
                self._matches=self._source_frames=0
                self._save(force=True)
                return .05
            if elapsed < action.timeout:
                if fast_summon_event(action.event,action.data):
                    return REPEAT_UI_DELAY
                return .08 if self.planner.mode == 'gem_register' else .12
            if action.event=='repeat_opened' and obs.local and obs.state in ('home','shop','hero','equipment','account'):
                # A verified redirect can replace a navigation intent without
                # replaying the repeat button. Await a second local observation.
                if self.stable<2:return .05
                self.planner.ctx.pop('slot_clearance_v8138',None)
            elif action.event in ('repeat_opened','slot_dialog_cancel'):
                # A delayed dialog may still open. Preserve the intent and
                # pause instead of clicking twice or allowing AI to replay it.
                return self._pause('소환 버튼 1회 입력 후 화면 전환 미확인 · 중복 클릭 금지 · 화면 확인 후 F6',obs)
            if action.event=='strength_five_off':
                return self._pause('5성 재료 체크 해제 미확인 · 중복 클릭 금지 · 화면 확인 후 F6',obs)
            if action.event=='gem_material_selected':
                # Selection is a toggle. Never resend an uncertain toggle.
                return self._pause('재료 선택 결과 미확인 · 동일 보석 재클릭 금지 · 슬롯 확인 후 F6',obs)
            if action.kind == 'commit':
                # Observing, reconnecting and receiving late results continue.
                # The final command itself is NEVER replayed by a timeout/restart.
                return self._recover(action.name + '의 처리 결과를 기다립니다. 최종 명령 재전송 안 함.', obs, True)
            if source and self._source_frames >= 2:
                if self.pending['attempt'] < action.max_attempts and not self._single_accessory_selection(action):
                    self.recoveries += 1
                    self._send(action, obs, self.pending['attempt'] + 1)
                    return action.delay if self.planner.mode == 'soul' else max(.02, action.delay)
                self.journal.event('recovery', '선택/이동 재시도 후 현재 화면에서 단계 재판단', action=action.name)
                self.planner.timed_out(action, obs)
                self.pending = None
                self._save(force=True)
                self.retry_after = self.clock() + (0 if action.on_timeout else 2)
                return .20
            if not source and obs.local and obs.state not in UNKNOWN_STATES and self.stable >= 2:
                # A verified redirect replaces only reversible navigation intents.
                self.journal.event('redirect', '화면 이탈 감지 → 현재 단계에서 재개',
                                   action=action.name, destination=obs.state)
                self.planner.redirected(action, obs)
                self.pending = None
                self.recoveries += 1
                self._save(force=True)
                return .05
            return self._recover(action.name, obs)
        if self.planner.ctx.get('summon_result_due_v8129') and obs.local:
            self._summon_receipt(obs)
            self._save()
        if self.planner.mode in ('soul','soul_auto') and obs.local and obs.state in ('hero_inventory_full','hero_overflow','equipment_full'):
            from .runtime_policy import next_mode
            if self.pending is None and next_mode(self.runtime,self.planner.mode):
                self.transition_reason='inventory_full'
                self.finished=True
                self._save(force=True)
                self.tell('인벤토리 부족 확인 · 다음 작업 준비')
                return .1
            return self._pause('단순 소환 반복: 인벤토리 부족 · 정리 후 F6',obs)
        # Do not wait for the normal inactivity timer when navigation keeps
        # completing the same step. This is advisory, and never overrides a commit.
        if (self._navigation_repeat >= 8 and self.advisor and obs.local
                and obs.image is not None and obs.state not in UNKNOWN_STATES):
            if not self._navigation_reported:
                self.journal.event('ai_watchdog','동일 탐색 명령 8회 반복 · AI 복구 진단 요청',
                                   action=self._navigation_key[1])
                self._navigation_reported = True
            self._ai(obs)
            if self.pending is not None:
                return .5
        if self._repeat_detected and self.runtime and obs.local and self.pending is None:
            self._repeat_detected=False
            self.journal.event('watchdog','동일 명령 또는 A-B-A 반복 감지 · 화면 재검증')
            if self.advisor and obs.image is not None:self._ai(obs)
            if self.pending is not None:return .5
        result = self.planner.plan(obs)
        if isinstance(result, Wait):
            self._save()
            if result.reason.startswith('잔여 슬롯 판독 대기'):
                self.tell(result.reason)
                if self.clock()-self.last_progress>=5:
                    return self._pause('잔여 슬롯 판독 실패 · 숫자 확인 후 F6 · 구매 안 함',obs)
                return .05
            if result.completed:
                self.finished = True
                self.transition_reason='completed'
                self.tell(result.reason)
                return .1
            if obs.state in UNKNOWN_STATES or result.protected or self.clock()-self.last_progress>=10:
                return self._recover(result.reason, obs, result.protected)
            self.tell(result.reason)
            return .10
        self._send(result, obs)
        return result.delay if self.planner.mode == 'soul' else max(.02, result.delay)

    def run(self):
        while not self.stop.is_set() and not self.finished:
            try:
                self.heartbeat()
                delay = self.step()
            except InterruptedError:
                break
            except TransportUnavailable as e:
                self.session_errors+=1
                self.failures += 1
                delay = min(10.0, .5 * 2 ** min(self.failures, 5))
                self.tell('미뮤 재연결 대기: ' + str(e))
                self.journal.event('transport', str(e), pending=bool(self.pending))
                try:
                    self.transport.reconnect()
                except InterruptedError:
                    break
                except (TransportUnavailable, OSError):
                    index=self.runtime.get('memu_index',-1)
                    if (self.failures>=3 and isinstance(index,int) and index>=0 and
                        self._memu_attempts<2 and self.clock()-self._last_memu_attempt>=60 and hasattr(self.transport,'recover_memu')):
                        self._last_memu_attempt=self.clock();self._memu_attempts+=1
                        try:
                            if self.transport.recover_memu(index):
                                self.recoveries+=1
                                self.journal.event('recovery','지정 미뮤 인스턴스 재실행')
                        except (TransportUnavailable,OSError):pass
            except Exception as e:
                self.session_errors+=1
                # Keep the observer alive; a programming/configuration problem is
                # visible in diagnostics and never converted into a blind click.
                delay = 2
                self.tell('상태 재확인 대기: ' + type(e).__name__ + ': ' + str(e))
                self.journal.event('error', str(e), error_type=type(e).__name__)
                try:
                    self.journal.snapshot(str(e), self.last_obs, self.planner.ctx, self.pending)
                except Exception:
                    pass
            self.stop.wait(min(10, max(0 if self.planner.mode == 'soul' else .01, delay)))
        self.summon_stats.stop()
        held=sum(len(ids) for ids in self.planner.ctx.get('gem_unverified',{}).values())
        done='보석 아래 방향 순회 종료' if self.planner.mode=='gem_register' else '검사 완료'
        self.tell(self._pause_reason or ((f'{done} · 결과 미확인 {held}칸 (수동 확인 필요)' if held else done) if self.finished else '정지 · 다음 시작 때 진행 상태 복원'))

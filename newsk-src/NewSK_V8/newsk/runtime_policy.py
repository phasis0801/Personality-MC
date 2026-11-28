"""Bounded runtime options, repeat detection, and session reporting."""
from collections import deque
from datetime import datetime
from pathlib import Path
import uuid

from .storage import atomic_json
from .types import MODES, fast_summon_event

DEFAULT_SPEED={'general':.5,'server':.7,'drag':350,'adaptive':False}

def speed_config(raw,mode):
    value=dict(DEFAULT_SPEED)
    if mode=='gem_register':value['general']=.25
    if isinstance(raw,dict) and isinstance(raw.get(mode),dict):
        value.update({k:raw[mode][k] for k in value if k in raw[mode]})
    general=float(value['general']);server=float(value['server']);drag=int(value['drag'])
    if not .05<=general<=5 or not .05<=server<=10 or not 100<=drag<=1000:
        raise ValueError('입력 간격 범위를 확인하세요 (일반 0.05~5초, 서버 0.05~10초, 드래그 100~1000ms)')
    return dict(general=general,server=server,drag=drag,adaptive=bool(value['adaptive']))

def input_delay(action,config):
    if fast_summon_event(action.event,action.data):return .05
    if action.data.get('gesture')=='burst':return config['server']
    server=action.kind=='commit' or action.data.get('server_response')
    # Only explicit state transitions may use adaptive timing; same-screen
    # selection/scroll still needs its configured settling interval.
    explicit=bool(action.expected and action.source.states and all(
        c.states and not set(c.states).intersection(action.source.states)
        for c in action.expected))
    if config['adaptive'] and explicit:return .05
    return config['server'] if server else config['general']

class Repetition:
    def __init__(self):
        self.items=deque(maxlen=12)

    def record(self,action,obs):
        if action.kind=='commit':
            self.items.clear();return False
        k=(action.name,tuple(action.xy),obs.state)
        self.items.append(k)
        a=list(self.items)
        return (len(a)>=8 and len(set(a[-8:]))==1) or (
            len(a)>=10 and a[-10:]==a[-2:]*5 and a[-1]!=a[-2])

def report(engine,root):
    stat=engine.summon_stats.snapshot()
    data={'mode':engine.planner.mode,'seconds':round(max(0,engine.clock()-engine.summon_stats.started),1),
          'summons':stat['total'],'ruby_estimate':stat['spent'],
          'errors':engine.session_errors,'recovery_attempts':engine.recoveries,
          'verified_relaunches':engine.verified_relaunches,
          'game_relaunch_attempts':engine.game_relaunch_attempts,
          'verified_game_relaunch_rate':(engine.verified_relaunches/engine.game_relaunch_attempts
               if engine.game_relaunch_attempts else None),
          'completed':bool(engine.finished),'pending':bool(engine.pending),
          'unverified_top_level_returns':engine.planner.ctx.get('unverified_return_count',0)}
    name=datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:6]+'.json'
    path=Path(root)/'reports'/name
    atomic_json(path,data)
    return path,data

def next_mode(settings,current):
    chain=settings.get('next_modes',{})
    if not isinstance(chain,dict):return ''
    value=chain.get(current,'')
    return value if value in MODES and value!=current else ''


def return_to_home(engine):
    """Transition only from confirmed safe UI, with no unresolved transaction."""
    from .vision_core import seen,POS,T
    if engine.pending or engine.stop.is_set():return False
    c=engine.planner.ctx
    if c.get('summon_result_due_v8129') or any(c.get('gem_unverified',{}).values()) or c.get('sweeps_unverified'):
        return False
    detector=engine.detector
    def observe():
        engine.heartbeat()
        return detector.observe(engine.transport.capture(),engine.planner.mode)
    obs=observe()
    if not obs.local:return False
    if obs.state=='home':
        check=observe()
        return check.local and check.state=='home'
    if engine.transition_reason=='inventory_full':
        pos={'hero_inventory_full':(640,533),'equipment_full':(640,533),'hero_overflow':(520,562)}
        if obs.state in pos:
            engine.transport.tap(*pos[obs.state])
            if engine.stop.wait(.7):return False
            obs=observe()
    # Use the existing fixed visual template, not a blind home coordinate.
    if not obs.local or obs.state not in ('hero','equipment','account','shop','summon_result','sale') or obs.image is None:
        return False
    if not seen(obs.image,'home_icon'):return False
    x,y=POS['home_icon'];h,w=T['home_icon'].shape[:2]
    engine.transport.tap(x+w//2,y-32+h//2)
    deadline=engine.clock()+12
    consecutive=0
    while engine.clock()<deadline and not engine.stop.is_set():
        if engine.stop.wait(.25):return False
        obs=observe()
        consecutive=consecutive+1 if obs.local and obs.state=='home' else 0
        if consecutive>=2:return True
    return False

from dataclasses import dataclass, field, asdict
from typing import Any

MODES = {
    'hero': '1. 영웅 소환 / 강화 / 합성', 'soul': '2. 단순 소환 반복',
    'exclusive': '3. 전용장비 소환 / 판매', 'accessory': '4. 장신구 소환 / 판매',
    'gear': '5. 장비 소환 / 판매', 'gem': '6. 보석 소환 / 판매',
    'register': '7. 장비 등록작', 'sweep': '8. 소탕 반복',
    'gem_register': '9. 보석 등록작', 'gem_awaken': '10. 보석 균등 신화각성',
    'breakthrough': '11. 장비 돌파 / 진화 / 골드 강화',
}


def canonical_device(serial):
    serial = serial.strip()
    host, separator, port = serial.rpartition(':')
    if separator and host.lower() in ('localhost', '127.0.0.1') and port.isdigit():
        return '127.0.0.1:' + str(int(port))
    return serial


@dataclass
class Observation:
    state: str
    facts: dict = field(default_factory=dict)
    fingerprint: str = ''
    image: Any = field(default=None, repr=False)
    scores: dict = field(default_factory=dict)
    local: bool = True


@dataclass
class Condition:
    states: tuple = ()
    facts: dict = field(default_factory=dict)

    def matches(self, obs):
        return ((not self.states or obs.state in self.states)
                and all(obs.facts.get(k) == v for k, v in self.facts.items()))

    @classmethod
    def read(cls, data):
        return cls(tuple(data.get('states', ())), data.get('facts', {}))


@dataclass
class Action:
    name: str
    xy: tuple
    source: Condition
    expected: tuple = ()
    kind: str = 'navigation'  # navigation / commit / coordinate
    delay: float = .10
    timeout: float = 3.0
    max_attempts: int = 5
    event: str = ''
    on_timeout: str = ''
    confirmations: int = 1
    data: dict = field(default_factory=dict)

    def dump(self):
        return asdict(self)

    @classmethod
    def read(cls, data):
        data = dict(data)
        data['xy'] = tuple(data['xy'])
        data['source'] = Condition.read(data['source'])
        data['expected'] = tuple(Condition.read(x) for x in data['expected'])
        return cls(**data)


@dataclass
class Wait:
    reason: str
    completed: bool = False
    protected: bool = False


def C(*states, **facts):
    return Condition(tuple(states), facts)


REPEAT_UI_DELAY = .05


def A(name, x, y, obs, *expected, **kwargs):
    # The repeat button opens a local dialog; only a purchase needs server pacing.
    kwargs['delay'] = (.7 if kwargs.get('kind') == 'commit' or kwargs.get('data',{}).get('server_response')
                       else REPEAT_UI_DELAY if kwargs.get('event') == 'repeat_opened' else .5)
    # All V8 action positions are Android coordinates, without the emulator header.
    return Action(name, (x, y), C(obs.state, **dict(obs.facts)), tuple(expected), **kwargs)

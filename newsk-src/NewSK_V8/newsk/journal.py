from collections import deque
from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
import time
import zipfile

import cv2
from . import __version__


class Journal:
    def __init__(self, root, mode, emit=lambda *_: None, secrets=()):
        self.root, self.mode, self.emit = Path(root), mode, emit
        self.secrets = tuple(s for s in secrets if s)
        self.events = deque(maxlen=240)
        self.actions = deque(maxlen=60)
        self.frames = deque(maxlen=5)
        self.last_sample = -10.0
        self.last_snapshot = -100.0
        self.started = time.monotonic()
        (self.root / 'logs').mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger(f'newsk8.{id(self)}')
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False
        self.handler = RotatingFileHandler(self.root / 'logs' / f'{mode}.log',
                                          maxBytes=2_000_000, backupCount=2, encoding='utf-8')
        self.logger.addHandler(self.handler)

    def clean(self, value):
        text = str(value)
        for secret in self.secrets:
            text = text.replace(secret, '[API KEY REDACTED]')
        return re.sub(r'\bsk-[A-Za-z0-9_-]{16,}', '[API KEY REDACTED]', text)

    def event(self, kind, message='', **data):
        entry = {'at': datetime.now(timezone.utc).isoformat(), 'kind': kind,
                 'message': self.clean(message), **data}
        # Sanitize recursively through the serialized representation before writing.
        entry = json.loads(self.clean(json.dumps(entry, ensure_ascii=False)))
        self.events.append(entry)
        if kind == 'tap':
            self.actions.append(entry)
        self.logger.info(json.dumps(entry, ensure_ascii=False))
        if message:
            self.emit(entry['message'])

    def remember(self, obs):
        now = time.monotonic()
        if obs.image is not None and now - self.last_sample >= 1:
            self.frames.append((obs.state, obs.image.copy()))
            self.last_sample = now

    def snapshot(self, reason, obs=None, context=None, pending=None):
        now = time.monotonic()
        if now - self.last_snapshot < 30:
            return None
        self.last_snapshot = now
        folder = self.root / 'debug'
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        path = folder / f'newsk8_{self.mode}_{stamp}.zip'
        report = {'version': __version__, 'mode': self.mode, 'reason': reason,
                  'observation': {'state': obs.state, 'facts': obs.facts, 'matches': obs.scores} if obs else None,
                  'context': context, 'pending': pending,
                  'actions': list(self.actions), 'events': list(self.events)}
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('report.json', self.clean(json.dumps(report, ensure_ascii=False, indent=2)))
            for i, (state, img) in enumerate(self.frames, 1):
                ok, buf = cv2.imencode('.png', img)
                if ok:
                    z.writestr(f'recent_{i:02d}_{state}.png', buf.tobytes())
            if obs is not None and obs.image is not None:
                ok, buf = cv2.imencode('.png', obs.image)
                if ok:
                    z.writestr('last_screen.png', buf.tobytes())
        # Retain only app-owned diagnostics; no unbounded overnight disk growth.
        for old in sorted(folder.glob('newsk8_*.zip'))[:-12]:
            old.unlink(missing_ok=True)
        self.event('snapshot', '진단 ZIP 저장: ' + str(path))
        return path

    def close(self):
        self.handler.close()
        self.logger.removeHandler(self.handler)

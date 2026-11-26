from collections import deque
from contextlib import contextmanager
import os
import uuid
import numpy as np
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


MAX_DEBUG = 30
MAX_CONSECUTIVE = 5


def debug_folder(root):
    return Path(root).resolve() / 'debug'


@contextmanager
def folder_lock(folder):
    # Serialize retention and duplicate checks across emulator instances.
    with (folder / '.diagnostic.lock').open('a+b') as lock:
        lock.seek(0, os.SEEK_END)
        if lock.tell() == 0:
            lock.write(b'0')
            lock.flush()
        lock.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)


def issue_key(mode, reason, observation, context, pending):
    f = (observation or {}).get('facts') or {}
    c = context or {}
    action = (pending or {}).get('action') or {}
    # Ignore volatile list hashes, sparkle, timestamps, and retry/input counts.
    return [mode, (observation or {}).get('state'), action.get('name') or reason,
            [f.get(k) for k in ('row','column','category','filter','selection',
                                'selected_flat','register_action','occupied_action')],
            [c.get(k) for k in ('registered','sweeps','sale_batches')]]


def thumbnail(image):
    if image is None:
        return ''
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (48,27), interpolation=cv2.INTER_AREA).tobytes().hex()


def same_issue(a,b):
    if a['key'] != b['key']:
        return False
    if not a['screen'] or not b['screen']:
        return a['screen'] == b['screen']
    x = np.frombuffer(bytes.fromhex(a['screen']), dtype=np.uint8).astype(np.int16)
    y = np.frombuffer(bytes.fromhex(b['screen']), dtype=np.uint8).astype(np.int16)
    return x.shape == y.shape and float(np.abs(x-y).mean()) <= 5.0


def archive_record(path):
    try:
        with zipfile.ZipFile(path) as z:
            r = json.loads(z.read('report.json'))
            manual = r.get('manual', r.get('reason') == '사용자 요청')
            signature = r.get('diagnostic_signature')
            if signature is None:
                image = (cv2.imdecode(np.frombuffer(z.read('last_screen.png'),np.uint8),cv2.IMREAD_COLOR)
                         if 'last_screen.png' in z.namelist() else None)
                signature = {'key': issue_key(r.get('mode'),r.get('reason'),r.get('observation'),
                                              r.get('context'),r.get('pending')), 'screen': thumbnail(image)}
            return manual,signature
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, zipfile.BadZipFile):
        return False,None


class Journal:
    def __init__(self, root, mode, emit=lambda *_: None, secrets=()):
        self.root, self.mode, self.emit = Path(root), mode, emit
        self.secrets = tuple(s for s in secrets if s)
        self.events = deque(maxlen=240)
        self.actions = deque(maxlen=60)
        self.frames = deque(maxlen=5)
        self.last_sample = -10.0
        self.last_snapshot = float('-inf')
        self._suppressed_issue = None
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

    def snapshot(self, reason, obs=None, context=None, pending=None, manual=False):
        manual = bool(manual or reason == '사용자 요청')
        now = time.monotonic()
        if not manual and now - self.last_snapshot < 30:
            return None
        self.last_snapshot = now
        folder = debug_folder(self.root)
        path = None
        temp = None
        try:
            folder.mkdir(parents=True, exist_ok=True)
            observation = {'state': obs.state, 'facts': obs.facts, 'matches': obs.scores} if obs else None
            signature = {'key': issue_key(self.mode, reason, observation, context, pending),
                         'screen': thumbnail(obs.image if obs is not None else None)}
            with folder_lock(folder):
                archives = sorted(folder.glob('newsk8_*.zip'), key=lambda p: (p.stat().st_mtime_ns,p.name))
                records = [(p,*archive_record(p)) for p in archives]
                # Keep the first five captures of the current consecutive issue.
                # Manual exports and other modes do not break its sequence.
                if not manual:
                    count = 0
                    for _, is_manual, old in reversed(records):
                        if is_manual:
                            continue
                        if old is None:
                            break
                        if old['key'][0] != self.mode:
                            continue
                        if not same_issue(signature,old):
                            break
                        count += 1
                        if count >= MAX_CONSECUTIVE:
                            break
                    if count >= MAX_CONSECUTIVE:
                        if self._suppressed_issue is None or not same_issue(signature,self._suppressed_issue):
                            self.event('snapshot_limited','동일 화면 연속 진단 5개 도달 · 추가 자동 저장 생략')
                            self._suppressed_issue = signature
                        return None
                self._suppressed_issue = None
                stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
                path = folder / f'newsk8_{self.mode}_{stamp}_{uuid.uuid4().hex[:8]}.zip'
                temp = path.with_suffix('.zip.tmp')
                report = {'version': __version__, 'mode': self.mode, 'reason': reason,
                          'manual': manual, 'diagnostic_signature': signature, 'observation': observation,
                          'context': context, 'pending': pending,
                          'actions': list(self.actions), 'events': list(self.events)}
                with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as z:
                    z.writestr('report.json', self.clean(json.dumps(report, ensure_ascii=False, indent=2)))
                    for i, (state, img) in enumerate(self.frames, 1):
                        ok, buf = cv2.imencode('.png', img)
                        if not ok:
                            raise OSError('최근 화면 PNG 인코딩 실패')
                        z.writestr(f'recent_{i:02d}_{state}.png', buf.tobytes())
                    if obs is not None and obs.image is not None:
                        ok, buf = cv2.imencode('.png', obs.image)
                        if not ok:
                            raise OSError('마지막 화면 PNG 인코딩 실패')
                        z.writestr('last_screen.png', buf.tobytes())
                with temp.open('r+b') as raw:
                    os.fsync(raw.fileno())
                with zipfile.ZipFile(temp) as check:
                    bad = check.testzip()
                    if bad or 'report.json' not in check.namelist():
                        raise OSError('진단 ZIP 무결성 검사 실패: ' + str(bad))
                os.replace(temp,path)
                if not path.is_file() or path.stat().st_size <= 0:
                    raise OSError('저장 후 파일 확인 실패')
                # Total cap includes manual exports; prefer deleting old auto files.
                # Keep the just-written file even when all previous files were manual.
                excess = max(0,len(records)+1-MAX_DEBUG)
                victims = sorted(records,key=lambda r: r[1])[:excess]
                for old,_,_ in victims:
                    try:
                        old.unlink(missing_ok=True)
                    except OSError as exc:
                        self.event('snapshot_cleanup_error','진단 정리 실패: ' + str(old) + ' · ' + str(exc))
                count = len(list(folder.glob('newsk8_*.zip')))
                if not path.is_file():
                    raise OSError('보관 정리 후 저장 파일 확인 실패')
                self.event('snapshot',f'진단 ZIP 저장: {path} ({path.stat().st_size:,} bytes · {count}/{MAX_DEBUG}개)')
                return path
        except Exception as exc:
            self.event('snapshot_error', f'진단 저장 실패: {path or folder} · {type(exc).__name__}: {exc}')
            return None
        finally:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass

    def close(self):
        self.handler.close()
        self.logger.removeHandler(self.handler)

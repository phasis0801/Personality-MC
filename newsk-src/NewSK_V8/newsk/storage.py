"""Atomic checkpoints and settings, plus one worker per Android device."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from .types import canonical_device


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    with temp.open('w', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


class Checkpoint:
    def __init__(self, root, device, mode):
        device = canonical_device(device)
        self.device, self.mode = device, mode
        key = hashlib.sha256(device.encode()).hexdigest()[:12]
        self.path = Path(root) / 'sessions' / f'{key}_{mode}.json'

    def load(self):
        if not self.path.exists():
            return None
        value = json.loads(self.path.read_text(encoding='utf-8'))
        if value.get('schema') != 1 or value.get('device') != self.device or value.get('mode') != self.mode:
            raise ValueError('저장된 진행 상태가 현재 기기/모드와 맞지 않습니다.')
        return value

    def save(self, context, pending):
        atomic_json(self.path, {'schema': 1, 'device': self.device,
                               'mode': self.mode, 'context': context, 'pending': pending})


class DeviceLock:
    def __init__(self, device):
        device = canonical_device(device)
        self.name = hashlib.sha256(device.encode()).hexdigest()[:24]
        self.handle = None

    def __enter__(self):
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            api = ctypes.WinDLL('kernel32', use_last_error=True)
            api.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
            api.CreateMutexW.restype = wintypes.HANDLE
            api.CloseHandle.argtypes = (wintypes.HANDLE,)
            handle = api.CreateMutexW(None, False, 'Local\\NewSK8_' + self.name)
            if not handle:
                raise OSError('기기 실행 잠금을 만들 수 없습니다.')
            if ctypes.get_last_error() == 183:
                api.CloseHandle(handle)
                raise RuntimeError('같은 미뮤에 이미 Ver.8이 실행 중입니다.')
            self.handle, self.api = handle, api
        else:
            import fcntl
            self.handle = (Path(tempfile.gettempdir()) / ('newsk8_' + self.name + '.lock')).open('a')
            try:
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                self.handle.close()
                self.handle = None
                raise RuntimeError('같은 기기에 이미 Ver.8이 실행 중입니다.')
        return self

    def __exit__(self, *_):
        if self.handle is not None:
            if os.name == 'nt':
                self.api.CloseHandle(self.handle)
            else:
                self.handle.close()
            self.handle = None


DEFAULT_SETTINGS = {
    'mode': 'hero', 'adb_path': '', 'device': '', 'gear_limit': 6, 'gem_limit': 5,
    'ai_enabled': False, 'ai_provider': 'gemini', 'ai_model': 'gemini-4-hydrogen',
    'ai_max_per_hour': 12, 'ai_auto_retry_notice': False,
    'ai_sub_provider': '', 'ai_sub_model': '',
    'ai_recovery': True, 'fast_summon': False, 'summon_price': 200,
    'watchdog_enabled': True, 'freeze_seconds': 180, 'memory_limit_mb': 0,
    'memu_index': -1, 'ai_recent_context': True, 'mode_speeds': {}, 'next_modes': {},
}


def load_settings(root):
    path = Path(root) / 'settings.json'
    try:
        user = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        user = {}
    return {k: user.get(k, v) for k, v in DEFAULT_SETTINGS.items()}


def save_settings(root, settings):
    # Only allowlisted non-secret fields are persisted/exportable.
    atomic_json(Path(root) / 'settings.json', {k: settings.get(k, v) for k, v in DEFAULT_SETTINGS.items()})

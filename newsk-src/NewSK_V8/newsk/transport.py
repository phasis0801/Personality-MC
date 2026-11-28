"""Interruptible ADB transport. Read retries never repeat a touch command."""
import os
import re
from pathlib import Path
import shutil
import subprocess
import time

import cv2
import numpy as np
from .types import canonical_device


class TransportUnavailable(RuntimeError):
    pass


class Adb:
    def __init__(self, stop, log=lambda *_: None, path='', device=''):
        self.stop, self.log = stop, log
        self.path = path or os.environ.get('RANIA_ADB', '').strip('"')
        self.device = canonical_device(device or os.environ.get('RANIA_DEVICE', ''))
        self.size = (1280, 720)

    def check(self):
        if self.stop.is_set():
            raise InterruptedError('사용자 정지')

    def _process(self, args, timeout=8):
        self.check()
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        deadline = time.monotonic() + timeout
        try:
            while True:
                self.check()
                if time.monotonic() >= deadline:
                    raise TransportUnavailable('ADB 응답 시간 초과')
                try:
                    out, err = proc.communicate(timeout=.10)
                    break
                except subprocess.TimeoutExpired:
                    continue
            if proc.returncode:
                # ADB output contains no API credential; length stays bounded.
                raise TransportUnavailable(err.decode('utf-8', 'replace').strip()[:240] or 'ADB 명령 실패')
            return out
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()

    def command(self, *args, timeout=8):
        if not self.path:
            raise TransportUnavailable('ADB 경로가 설정되지 않았습니다.')
        try:
            return self._process([str(self.path), *args], timeout)
        except OSError as e:
            raise TransportUnavailable(f'ADB 실행 실패: {type(e).__name__}') from e

    def discover(self):
        if self.path and Path(self.path).is_file():
            return self.path

        def nearby(base):
            if not base:
                return None
            base = Path(base)
            for folder in (base, base.parent, base / 'MEmu', base / 'Microvirt' / 'MEmu', base / 'MEmuHyperv'):
                for name in ('adb.exe', 'MEmuADB.exe'):
                    p = folder / name
                    if p.is_file():
                        return str(p)

        if os.name != 'nt':
            self.path = shutil.which('adb') or ''
            if not self.path:
                raise TransportUnavailable('실행은 Windows/MEmu에서 하세요. ADB가 없습니다.')
            return self.path
        self.log('실행 중인 미뮤에서 ADB 위치 확인')
        try:
            script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Process | Where-Object {$_.ProcessName -like '*memu*' -or $_.ProcessName -like '*microvirt*'} | ForEach-Object {$_.Path}"
            raw = self._process(['powershell.exe', '-NoProfile', '-Command', script], 15)
            for line in raw.decode('utf-8', 'replace').splitlines():
                found = nearby(Path(line.strip()).parent) if line.strip() else None
                if found:
                    self.path = found
                    return found
        except (OSError, TransportUnavailable):
            pass
        import winreg
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for key in (r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
                        r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall',
                        r'SOFTWARE\Microvirt', r'SOFTWARE\WOW6432Node\Microvirt'):
                try:
                    with winreg.OpenKey(hive, key) as parent:
                        for i in range(winreg.QueryInfoKey(parent)[0]):
                            self.check()
                            try:
                                with winreg.OpenKey(parent, winreg.EnumKey(parent, i)) as sub:
                                    vals = {str(n).lower(): v for n, v, _ in
                                            (winreg.EnumValue(sub, j) for j in range(winreg.QueryInfoKey(sub)[1]))}
                                if 'microvirt' in key.lower() or any(s in str(vals.get('displayname', '')).lower() for s in ('memu', 'microvirt')):
                                    for field in ('installlocation', 'installpath', 'path', 'installdir', 'displayicon'):
                                        value = vals.get(field)
                                        if isinstance(value, str) and value:
                                            value = os.path.expandvars(value.strip('"'))
                                            if field == 'displayicon':
                                                value = str(Path(value.split(',')[0].strip('"')).parent)
                                            found = nearby(value)
                                            if found:
                                                self.path = found
                                                return found
                            except OSError:
                                continue
                except OSError:
                    continue
        for base in (os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)'), os.environ.get('LOCALAPPDATA')):
            found = nearby(base)
            if found:
                self.path = found
                return found
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if not mask & (1 << i):
                continue
            drive = chr(65 + i) + ':/'
            if ctypes.windll.kernel32.GetDriveTypeW(drive) != 3:
                continue
            self.log(f'미뮤 설치 위치 검색: {drive} (F7로 중단 가능)')
            for folder, dirs, files in os.walk(drive, followlinks=False):
                self.check()
                dirs[:] = [d for d in dirs if d.lower() not in ('$recycle.bin', 'system volume information', 'winsxs')
                           and not getattr(os.path, 'isjunction', lambda _: False)(os.path.join(folder, d))]
                if 'memu' not in folder.lower() and 'microvirt' not in folder.lower():
                    continue
                for name in files:
                    if name.lower() in ('adb.exe', 'memuadb.exe'):
                        self.path = str(Path(folder) / name)
                        return self.path
        raise TransportUnavailable('미뮤 ADB를 찾지 못했습니다. 설정에서 adb.exe를 지정하세요.')

    def devices(self):
        lines = self.command('devices').decode('utf-8', 'replace').splitlines()
        return [p[0] for line in lines if len(p := line.split()) >= 2 and p[1] == 'device']

    @staticmethod
    def memu_serial(serial):
        host, sep, port = serial.rpartition(':')
        return bool(sep and host in ('127.0.0.1', 'localhost') and port.isdigit()
                    and 21503 <= int(port) <= 22503 and (int(port) - 21503) % 10 == 0)

    def connect(self):
        self.discover()
        if self.device:
            self.reconnect()
            return self.device
        devices = sorted({canonical_device(s) for s in self.devices() if self.memu_serial(s)})
        if not devices:
            for port in range(21503, 21604, 10):
                self.check()
                try:
                    self.command('connect', f'127.0.0.1:{port}', timeout=2)
                except TransportUnavailable:
                    pass
            devices = sorted({canonical_device(s) for s in self.devices() if self.memu_serial(s)})
        if len(devices) != 1:
            raise TransportUnavailable('실행할 미뮤 주소를 설정하세요. 감지: ' + ', '.join(devices))
        self.device = devices[0]
        self.reconnect()
        return self.device

    def reconnect(self):
        # Never choose a different device or kill a shared ADB server.
        if not self.device:
            raise TransportUnavailable('기기가 선택되지 않았습니다.')
        if ':' in self.device:
            self.command('connect', self.device, timeout=3)
        if self.device not in self.devices():
            raise TransportUnavailable('선택한 미뮤 연결 대기: ' + self.device)

    def capture(self):
        last = None
        for attempt in range(3):
            self.check()
            try:
                raw = self.command('-s', self.device, 'exec-out', 'screencap', '-p', timeout=8)
                if len(raw) > 24 * 1024 * 1024:
                    raise TransportUnavailable('캡처 크기가 비정상입니다.')
                try:
                    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
                except cv2.error as e:
                    raise TransportUnavailable('화면 캡처가 비어 있거나 손상되었습니다.') from e
                if img is None:
                    raise TransportUnavailable('화면 캡처가 손상되었습니다.')
                h, w = img.shape[:2]
                if h == 0 or abs(w / h - 16 / 9) > .025:
                    raise TransportUnavailable(f'가로 16:9 화면이 필요합니다: {w}×{h}')
                self.size = w, h
                return cv2.resize(img, (1280, 720))
            except TransportUnavailable as e:
                last = e
                if attempt < 2:
                    if self.stop.wait(.3 * (attempt + 1)):
                        self.check()
                    try:
                        self.reconnect()
                    except TransportUnavailable:
                        pass
        raise last

    @staticmethod
    def valid_component(value):
        return bool(isinstance(value,str) and re.fullmatch(
            r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+/[.A-Za-z_][.A-Za-z0-9_$]*',value))

    def foreground_component(self):
        raw=self.command('-s',self.device,'shell','dumpsys','activity','activities',timeout=4)
        for line in raw.decode('utf8','replace').splitlines():
            if 'mResumedActivity' in line or 'topResumedActivity' in line:
                for part in line.split():
                    if self.valid_component(part):return part
        return ''

    def launcher_component(self,package):
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+',package):return ''
        raw=self.command('-s',self.device,'shell','cmd','package','resolve-activity','--brief',
                         '-a','android.intent.action.MAIN','-c','android.intent.category.LAUNCHER',
                         '-p',package,timeout=4)
        for line in reversed(raw.decode('utf8','replace').splitlines()):
            comp=line.strip()
            if self.valid_component(comp) and comp.split('/')[0]==package:return comp
        return ''

    def remember_game_component(self):
        component=self.foreground_component()
        if not component:return ''
        return self.launcher_component(component.split('/')[0])

    def open_verified_game(self,component):
        if not self.valid_component(component):raise ValueError('게임 실행 정보 형식 오류')
        package=component.split('/')[0]
        # Re-resolve in the selected emulator, never execute arbitrary shell text.
        if self.launcher_component(package)!=component:
            raise TransportUnavailable('기존 게임 실행 정보 확인 실패')
        self.command('-s',self.device,'shell','am','start','-n',component,timeout=8)

    def restart_verified_game(self,component):
        if not self.valid_component(component):raise ValueError('게임 실행 정보 형식 오류')
        package=component.split('/')[0]
        if self.launcher_component(package)!=component:
            raise TransportUnavailable('게임 재실행 대상 확인 실패')
        if self.foreground_component().split('/')[0]!=package:
            raise TransportUnavailable('현재 실행 중인 게임 확인 실패')
        self.command('-s',self.device,'shell','am','force-stop',package,timeout=8)
        self.open_verified_game(component)

    def game_pss_mb(self,component):
        if not self.valid_component(component):return None
        package=component.split('/')[0]
        raw=self.command('-s',self.device,'shell','dumpsys','meminfo',package,timeout=8).decode('utf8','replace')
        m=re.search(r'\bTOTAL PSS:\s*([0-9,]+)',raw) or re.search(r'^\s*TOTAL\s+([0-9,]+)',raw,re.M)
        return int(m.group(1).replace(',',''))/1024 if m else None

    def recover_memu(self,index):
        # Explicitly configured instance only, never stop/restart all VMs.
        if os.name!='nt' or not isinstance(index,int) or not 0<=index<=999:return False
        if not self.path or not self.device:return False
        exe=Path(self.path).resolve().parent/'memuc.exe'
        if not exe.is_file():return False
        status=self._process([str(exe),'isvmrunning','-i',str(index)],10).decode('utf8','replace').strip().lower()
        if status!='not running':return False
        self._process([str(exe),'start','-i',str(index),'-t'],15)
        return True

    def home_key(self):
        self.command('-s',self.device,'shell','input','keyevent','KEYCODE_HOME',timeout=5)

    def tap(self, x, y):
        self.check()
        if not (0 <= x < 1280 and 0 <= y < 720):
            raise ValueError('화면 밖 터치 좌표')
        w, h = self.size
        # Exactly one invocation. A timeout is an uncertain touch, not permission to retry.
        self.command('-s', self.device, 'shell', 'input', 'tap',
                     str(round(x * w / 1280)), str(round(y * h / 720)), timeout=5)

    def swipe(self, x, y, ex, ey, duration=600):
        self.check()
        if not all(0 <= xx < 1280 and 0 <= yy < 720 for xx,yy in [(x,y),(ex,ey)]):
            raise ValueError('화면 밖 스크롤')
        w,h=self.size
        self.command('-s',self.device,'shell','input','swipe',
                     str(round(x*w/1280)),str(round(y*h/720)),
                     str(round(ex*w/1280)),str(round(ey*h/720)),str(max(100,min(1000,int(duration)))),timeout=5)

    def burst(self, first, second):
        self.check()
        if not all(0 <= x < 1280 and 0 <= y < 720 for x,y in (first,second)):
            raise ValueError('화면 밖 연속 입력')
        w,h=self.size
        # Only bounded integer coordinates enter the Android shell, never model text.
        commands=['input tap %d %d' % (round(x*w/1280),round(y*h/720)) for x,y in (first,second)]
        self.command('-s',self.device,'shell','; '.join(commands),timeout=5)

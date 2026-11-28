"""Parent process supervisor; only an explicitly active worker may be restarted."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

ENV='NEWSK_WATCH_LEASE'
RESUME='NEWSK_WATCH_RESUME'

class Lease:
    def __init__(self,path=None,clock=time.monotonic):
        path=path or os.environ.get(ENV)
        self.path=Path(path) if path else None
        self.clock=clock
        self.lock=threading.Lock()
        self.active=False
        self.last=-1e9
        self.last_attempt=-1e9

    @property
    def stop_path(self):
        return self.path.with_suffix('.stop') if self.path else None

    def _write(self,attempts=1):
        if not self.path:return True
        # Append complete records; no Windows rename/replace while the
        # parent has the file open. Leading newline isolates partial writes.
        self.last_attempt=self.clock()
        data=('\n'+json.dumps({'active':self.active,'time':self.clock()})+'\n').encode('ascii')
        for i in range(attempts):
            try:
                with self.path.open('ab') as f:f.write(data)
                self.last=self.clock()
                return True
            except OSError:
                if i+1<attempts:time.sleep(.02)
        return False

    def arm(self,enabled):
        with self.lock:
            self.active=bool(enabled)
            if not self.active:return self._disarm()
            if not self._write(3):
                self._disarm()
                return False
            if self.stop_path:
                try:self.stop_path.unlink(missing_ok=True)
                except OSError:
                    self._disarm()
                    return False
            return True

    def beat(self):
        with self.lock:
            if self.active and self.clock()-self.last_attempt>=2:
                # Heartbeat is advisory; a temporary Windows sharing or
                # permission failure must never interrupt a game action.
                return self._write()
            return True

    def _disarm(self):
        self.active=False
        marker=False
        if self.stop_path:
            try:self.stop_path.touch(exist_ok=True);marker=True
            except OSError:pass
        return self._write(3) or marker

    def disarm(self):
        with self.lock:return self._disarm()

def read_lease(path):
    try:
        if path.with_suffix('.stop').exists():return False,0
        with path.open('rb') as f:
            f.seek(0,os.SEEK_END)
            f.seek(max(0,f.tell()-4096))
            tail=f.read()
        # Ignore an incomplete last record while the worker is appending.
        for line in reversed(tail.split(b'\n')[:-1]):
            try:
                data=json.loads(line)
                if isinstance(data.get('active'),bool):
                    return data['active'],float(data['time'])
            except (ValueError,TypeError,KeyError,AttributeError):pass
        return None,0
    except FileNotFoundError:return False,0
    except OSError:return None,0

def decision(active,last,exited,now,restarts,timeout=180):
    if active is not True:return 'exit' if exited else 'wait'
    if exited or now-last>=timeout:
        return 'restart' if restarts<2 else 'stop'
    return 'wait'

def supervise(root):
    # The child owns the existing install and device locks. Wait for it to
    # exit before starting another one. Never kill other processes/instances.
    with tempfile.TemporaryDirectory(prefix='newsk-watch-') as tmp:
        path=Path(tmp)/'lease.json'
        env=dict(os.environ,**{ENV:str(path)})
        restarts=0
        while True:
            env[RESUME]='1' if restarts else '0'
            child=subprocess.Popen([sys.executable,str(Path(root)/'NewSK.py')],cwd=str(root),env=env)
            try:
                while True:
                    active,last=read_lease(path)
                    code=child.poll()
                    # A normal child exit is never a watchdog restart, even
                    # if the final inactive heartbeat could not be written.
                    action='exit' if code==0 else decision(active,last,code is not None,time.monotonic(),restarts)
                    if action=='wait':
                        time.sleep(2);continue
                    if action=='exit':return code or 0
                    if code is None:
                        child.terminate()
                        try:child.wait(timeout=15)
                        except subprocess.TimeoutExpired:child.kill();child.wait()
                    if action=='stop':
                        print('[NewSK] watchdog restart limit reached; manual check required.',flush=True)
                        return 1
                    restarts+=1
                    print('[NewSK] watchdog restarting active worker '+str(restarts)+'/2',flush=True)
                    # Old armed lease must not trigger an immediate stale restart.
                    path.unlink(missing_ok=True)
                    path.with_suffix('.stop').unlink(missing_ok=True)
                    time.sleep(5)
                    break
            except KeyboardInterrupt:
                if child.poll() is None:child.terminate();child.wait()
                return 130

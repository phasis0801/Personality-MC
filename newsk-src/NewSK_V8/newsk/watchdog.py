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

    def _write(self):
        if not self.path:return
        tmp=self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps({'active':self.active,'time':self.clock()}),encoding='utf8')
        os.replace(tmp,self.path)
        self.last=self.clock()

    def arm(self,enabled):
        with self.lock:
            self.active=bool(enabled)
            self._write()

    def beat(self):
        with self.lock:
            if self.active and self.clock()-self.last>=2:self._write()

    def disarm(self):
        with self.lock:
            self.active=False
            self._write()

def read_lease(path):
    try:
        data=json.loads(path.read_text(encoding='utf8'))
        if not isinstance(data.get('active'),bool):return False,0
        return data['active'],float(data['time'])
    except (OSError,ValueError,TypeError,KeyError):return False,0

def decision(active,last,exited,now,restarts,timeout=180):
    if not active:return 'exit' if exited else 'wait'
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
                    action=decision(active,last,code is not None,time.monotonic(),restarts)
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
                    time.sleep(5)
                    break
            except KeyboardInterrupt:
                if child.poll() is None:child.terminate();child.wait()
                return 130

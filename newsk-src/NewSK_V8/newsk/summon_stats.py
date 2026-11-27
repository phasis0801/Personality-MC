"""Session-local, thread-safe statistics for confirmed summon transactions."""
from collections import deque
from threading import Lock


class SummonStats:
    def __init__(self,clock,price=200):
        self.clock=clock
        self.price=int(price)
        self.started=clock()
        self.ended=None
        self.total=0
        self.recent=deque()
        self.lock=Lock()

    def _trim(self,now):
        while self.recent and now-self.recent[0]>=60:
            self.recent.popleft()

    def record(self):
        with self.lock:
            now=self.clock()
            self._trim(now)
            self.recent.append(now)
            self.total+=1

    def stop(self):
        with self.lock:
            self.ended=self.clock()

    def snapshot(self):
        with self.lock:
            now=self.ended if self.ended is not None else self.clock()
            self._trim(now)
            # Short windows are too noisy; label the first ten seconds as measuring.
            elapsed=min(60,max(0,now-self.started))
            rate=len(self.recent)*60/elapsed if elapsed>=10 else None
            return dict(total=self.total,rate=rate,price=self.price,
                        hourly=None if rate is None else round(rate*60*self.price),
                        spent=self.total*self.price)

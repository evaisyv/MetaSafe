"""Minimal bounded, thread-safe in-process cache for one-worker local prototype.

A multi-worker deployment still needs SQLite/Redis and distributed job state.
"""
from collections import OrderedDict
from threading import RLock
from time import time

class CacheBorne(OrderedDict):
    def __init__(self, max_entries=96, ttl_seconds=21600):
        super().__init__()
        self.max_entries=max(1,int(max_entries))
        self.ttl_seconds=max(1,float(ttl_seconds))
        self._lock=RLock()

    def get(self, key, default=None):
        with self._lock:
            item=super().get(key)
            if item is None:
                return default
            if not isinstance(item, tuple) or len(item)!=2 or time()-item[0]>self.ttl_seconds:
                super().pop(key,None)
                return default
            self.move_to_end(key)
            return item

    def __setitem__(self,key,value):
        with self._lock:
            super().__setitem__(key,value)
            self.move_to_end(key)
            while len(self)>self.max_entries:
                self.popitem(last=False)

    def clear(self):
        with self._lock:
            super().clear()

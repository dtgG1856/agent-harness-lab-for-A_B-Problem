import json
import os
import time

from datetime import datetime


class Trace:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self._f = open(path, "a", encoding="utf-8")

    def write(self, event: dict):
        now = datetime.now().astimezone()
        event = {**event,
                 "ts": now.timestamp(),
                 "ts_iso": now.isoformat(timespec="milliseconds")}
        self._f.write(json.dumps(event, ensure_ascii=False) + "\n")
        self._f.flush()

    def close(self):
        self._f.close()
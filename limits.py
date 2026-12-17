"""Durable issue admission and independent, short in-process HTTP windows."""
from collections import deque
from datetime import datetime
from hashlib import sha256
import math
import re
from threading import Lock
import time

from storage import file_lock, read_json, records, root, save_json, valid_id

WINDOW = 24 * 3600
WARN = 80
LIMIT = 100
_ledger_lock = Lock()


class TooMany(Exception):
    def __init__(self, seconds):
        self.retry = max(1, math.ceil(seconds))
        super().__init__(f"이용 한도에 도달했습니다. {self.retry}초 뒤 다시 시도하세요.")


class Burst:
    """Keys are fixed route names or authenticated IDs, never IP headers."""
    def __init__(self):
        self.lock = Lock()
        self.events = {}
        self.cleaned = 0

    def take(self, key, limit):
        with self.lock:
            now = time.monotonic()
            if now >= self.cleaned:
                self.events = {k: v for k, v in self.events.items() if v and v[-1] > now - 60}
                self.cleaned = now + 60
            queue = self.events.setdefault(key, deque())
            while queue and queue[0] <= now - 60:
                queue.popleft()
            if len(queue) >= limit:
                raise TooMany(queue[0] + 60 - now)
            queue.append(now)


def _prior_jobs(kind, now):
    field = "finished" if kind == "prepare" else "submitted_at"
    times = []
    for row in records():
        if row.get(field):
            when = datetime.fromisoformat(row[field])
            if when.tzinfo is None:
                raise ValueError("기존 기록의 시간대를 확인하세요.")
            if when.timestamp() > now - WINDOW:
                times.append(when.timestamp())
    return [[t, None] for t in sorted(times)[-LIMIT:]]


def usage(kind, uid="", *, issue=None, reserve=False, require_room=False):
    """An accepted batch attempt counts once. Review is distinct by draft ID."""
    if kind == "review":
        if not re.fullmatch(r"[1-9][0-9]{0,19}", uid):
            raise ValueError("중앙 사용자 ID가 필요합니다.")
        if reserve:
            valid_id(issue)
        name = "review-" + sha256(uid.encode("ascii")).hexdigest()
    elif kind in {"prepare", "publish"} and not uid and issue is None:
        name = kind
    else:
        raise ValueError("잘못된 한도 구분입니다.")
    data = root() / "usage"
    ledger = data / (name + ".json")
    # Lock a different file from the atomically replaced ledger. POSIX record
    # locks apply to processes, so serialize local threads as well.
    with _ledger_lock:
        data.mkdir(mode=0o700, exist_ok=True)
        with file_lock(data / (name + ".lock")):
            now = time.time()
            first = False
            try:
                rows = read_json(ledger)
            except FileNotFoundError:
                first = kind != "review"
                rows = _prior_jobs(kind, now) if first else []
            if not isinstance(rows, list) or len(rows) > LIMIT:
                raise ValueError("한도 기록을 확인하세요.")
            active = []
            for when, key in rows:
                if not math.isfinite(when) or when < 0:
                    raise ValueError("한도 시각을 확인하세요.")
                if kind == "review":
                    valid_id(key)
                elif key is not None:
                    raise ValueError("한도 항목을 확인하세요.")
                if when > now - WINDOW:
                    active.append([when, key])
            changed = first or len(active) != len(rows)
            new = reserve and (issue is None or not any(k == issue for _, k in active))
            if (require_room or new) and len(active) >= LIMIT:
                if changed:
                    save_json(ledger, active)
                raise TooMany(min(t for t, _ in active) + WINDOW - now)
            if new:
                active.append([now, issue])
                changed = True
            if changed:
                save_json(ledger, active)
            return len(active)


def label(n):
    state = " · 한도 도달" if n >= LIMIT else " · 한도 경고" if n >= WARN else ""
    return f"최근 24시간 {n}/{LIMIT}건{state}"


def admit_job(kind):
    title = {"prepare": "관보 준비", "publish": "위키 게시"}[kind]
    print(title, label(usage(kind, reserve=True)))

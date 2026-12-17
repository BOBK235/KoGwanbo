"""Shared, bounded web queue. Only the authenticated subject owns a job.
The snapshot contains no credentials or document text. One rename commits both
admission and accounting. Use the same NFS mount in web and collector.
"""
from contextlib import contextmanager
from datetime import date, datetime, timezone, timedelta
import re
import secrets
from threading import Lock
import time

from limits import LIMIT, WINDOW, TooMany
from storage import file_lock, read_json, root, save_json, valid_id

KST = timezone(timedelta(hours=9))
MIB = 1024 * 1024
MAX_PDF = 50 * MIB
MAX_FOLDER = 68 * MIB
MAX_USER = 256 * MIB
MAX_TOTAL = 1024 * MIB
MAX_PAGES = 500
MAX_JOBS = 2000
ACTIVE = {"waiting", "collecting", "sending"}
READY = {"ready", "published", "partial"}
_lock = Lock()


class Invalid(Exception):
    pass


class Conflict(Invalid):
    pass


def data():
    return root() / "web-v1"


def directory(key):
    return data() / "documents" / valid_id(key)


def folder(row):
    base = directory(row["id"]).resolve()
    found = (base / row["folder"]).resolve()
    if not found.is_relative_to(base) or found.name != "draft-" + row["id"]:
        raise Invalid("작업 경로를 확인하세요.")
    return found


def snapshot():
    try:
        state = read_json(data() / "queue.json")
    except FileNotFoundError:
        return {"jobs": {}, "posts": []}
    if not isinstance(state.get("jobs"), dict) or not isinstance(state.get("posts"), list):
        raise RuntimeError("queue damaged")
    return state


@contextmanager
def transaction():
    base = data()
    base.mkdir(mode=0o700, exist_ok=True)
    with _lock, file_lock(base / "queue.lock", blocking=True):
        state = snapshot()
        yield state
        save_json(base / "queue.json", state)


def counts(state, uid, now=None):
    now = time.time() if now is None else now
    return ([r["created"] for r in state["jobs"].values()
             if r["owner"] == uid and r["created"] > now - WINDOW],
            [t for user, t in state["posts"] if user == uid and t > now - WINDOW])


def check(times, now):
    if len(times) >= LIMIT:
        raise TooMany(min(times) + WINDOW - now)


def owned(uid, key, state=None):
    state = snapshot() if state is None else state
    row = state["jobs"].get(valid_id(key))
    if not row or row["owner"] != uid:
        raise FileNotFoundError
    return row


def online():
    try:
        beat = read_json(data() / "worker.json")
        return 0 <= time.time() - beat["at"] < 100 and beat["protocol"] == 1
    except (OSError, ValueError, KeyError):
        return False


def heartbeat():
    save_json(data() / "worker.json", {"at": time.time(), "protocol": 1})


def enqueue(uid, day, volume, ocr):
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        raise Invalid("발행일을 확인하세요.") from None
    if not date(2001, 1, 1) <= parsed <= datetime.now(KST).date() or day != parsed.isoformat():
        raise Invalid("2001년 1월 1일부터 한국 시간 오늘까지 선택하세요.")
    if not re.fullmatch(r"[가-힣0-9-]{1,24}", volume) or ocr not in {"auto", "off", "always"}:
        raise Invalid("권명과 OCR 설정을 확인하세요.")
    with transaction() as state:
        rows = list(state["jobs"].values())
        mine = [r for r in rows if r["owner"] == uid]
        now = time.time()
        for r in mine:
            reusable = r["state"] in ACTIVE or (r["state"] in READY and r["until"] > now)
            if reusable and (r["date"], r["volume"], r["ocr"]) == (day, volume, ocr):
                return r["id"]
        check(counts(state, uid, now)[0], now)
        if not online():
            raise Conflict("수집 작업자가 연결되지 않았습니다. 관리자가 kgworker를 실행한 뒤 다시 시도하세요.")
        if sum(r["state"] in ACTIVE for r in mine) >= 3 or sum(r["state"] in ACTIVE for r in rows) >= 100:
            raise TooMany(60)
        if len(rows) >= MAX_JOBS or sum(r["state"] in READY for r in mine) >= 20:
            raise TooMany(300)
        if sum(r["size"] for r in mine) + MAX_FOLDER > MAX_USER or sum(r["size"] for r in rows) + MAX_FOLDER > MAX_TOTAL:
            raise TooMany(300)
        key = secrets.token_hex(8)
        if key in state["jobs"] or directory(key).exists():
            raise Conflict("작업 번호 충돌입니다. 다시 시도하세요.")
        state["jobs"][key] = dict(id=key, owner=uid, date=day, volume=volume, ocr=ocr,
                                 created=now, state="waiting", size=MAX_FOLDER, message="수집 대기")
        return key


def claim():
    with transaction() as state:
        for r in state["jobs"].values():
            if r["state"] == "waiting":
                r.update(state="collecting", message="원본 다운로드 및 전사 중")
                return r.copy()
    return None


def collected(key, details=None, message=""):
    with transaction() as state:
        r = state["jobs"][key]
        if r["state"] != "collecting":
            raise Conflict("이미 종료된 수집 작업입니다.")
        if details is None:
            r.update(state="failed", size=0, message=message or "수집하지 못했습니다.")
        else:
            r.update(details)
            r.update(state="ready", until=time.time() + WINDOW, message="원본과 초안을 확인하세요.")


def start_post(uid, key, digest):
    with transaction() as state:
        r = owned(uid, key, state)
        now = time.time()
        if r["state"] not in READY or r["until"] < now + 60:
            raise Conflict("현재 게시할 수 없는 작업입니다. 상태 또는 보관 기한을 확인하세요.")
        if digest in r.get("completed", []):
            raise Conflict("같은 내용과 범위로 이미 게시했습니다.")
        if sum(x["state"] in ACTIVE for x in state["jobs"].values() if x["owner"] == uid) >= 3:
            raise TooMany(60)
        state["posts"] = [[u, t] for u, t in state["posts"] if t > now - WINDOW]
        check(counts(state, uid, now)[1], now)
        if len(state["posts"]) >= 10000:
            raise TooMany(300)
        state["posts"].append([uid, now])
        ticket = secrets.token_hex(16)
        r.update(state="sending", ticket=ticket, touch=now, message="위키 권한과 중복 파일 확인 중")
        return ticket


def progress(uid, key, ticket, message, status=None, digest=None, links=None):
    with transaction() as state:
        r = owned(uid, key, state)
        if r.get("ticket") != ticket or r["state"] != "sending":
            raise Conflict("종료된 게시 요청입니다.")
        r.update(touch=time.time(), message=message)
        if status:
            r.pop("ticket")
            r.update(state=status)
            if status == "published":
                r.setdefault("completed", []).append(digest)
                r["links"] = links


def tidy(recover=False):
    """Only called by the singleton collector. Remove files outside the queue lock."""
    import shutil
    now = time.time()
    expired = []
    with transaction() as state:
        state["posts"] = [[u,t] for u,t in state["posts"] if t > now - WINDOW]
        for key, r in list(state["jobs"].items()):
            if r["state"] == "sending" and now - r["touch"] > 240:
                r.pop("ticket", None)
                r.update(state="partial", message="게시 연결이 끊겼습니다. 이미 공개된 파일과 문서를 확인하세요.")
            if (recover and r["state"] == "collecting") or (r["state"] == "waiting" and now - r["created"] > 1800):
                r.update(state="failed", message="수집 작업이 중단되었거나 대기 시간이 초과되었습니다.")
            if r["state"] in READY and r["until"] <= now:
                r.update(state="expired", message="24시간이 지나 원본과 초안 보관이 종료되었습니다.")
            if r["state"] in {"expired", "failed"}:
                if r["size"]:
                    expired.append(key)
                elif now - r["created"] > 7 * WINDOW:
                    del state["jobs"][key]
    for key in expired:
        path = directory(key)
        if path.exists():
            shutil.rmtree(path)
        with transaction() as state:
            state["jobs"][key]["size"] = 0

"""Toolforge NFS에 보관하는 권별 작업 기록. API 키나 원문은 목록에 쓰지 않는다."""
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path


def root():
    if os.environ.get("TOOL_DATA_DIR"):
        data = Path(os.environ["TOOL_DATA_DIR"])
        if not data.is_absolute() or not data.is_dir():
            raise RuntimeError("TOOL_DATA_DIR 경로가 없습니다. --mount=all을 확인하세요.")
        return data / "kogwanbo-data"
    if os.environ.get("KOGWANBO_HOME") and not os.environ.get("TOOL_TOOLFORGE_API_URL"):
        return Path(os.environ["KOGWANBO_HOME"]).resolve()
    raise RuntimeError("Toolforge 공유 저장소가 없습니다. 로컬에서는 KOGWANBO_HOME을 지정하세요.")


def initialize():
    os.umask(0o077)
    data = root()
    for name in ("", "records", "work", "inbox", "browser"):
        (data / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        data.chmod(0o700)
    return data


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def valid_id(value):
    if not re.fullmatch("[0-9a-f]{16}", value):
        raise ValueError("작업 ID는 소문자 16자리 16진수입니다.")
    return value


def find_record(code):
    record = read_json(root() / "records" / (valid_id(code) + ".json"))
    if record["id"] != code:
        raise ValueError("작업 기록이 일치하지 않습니다.")
    return record


def folder_of(record):
    base = (root() / "work").resolve()
    out = (base / record["folder"]).resolve()
    if not out.is_relative_to(base) or out.name != "draft-" + valid_id(record["id"]):
        raise ValueError("작업 경로를 확인하세요.")
    return out


def records():
    rows = [read_json(p) for p in (root() / "records").glob("*.json")]
    return sorted(rows, key=lambda r: (r["date"], r["finished"]), reverse=True)


@contextmanager
def exclusive():
    """POSIX record lock은 작업 프로세스가 종료되면 자동 해제된다."""
    with (root() / "worker.lock").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.lockf(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("다른 작업 실행 중이거나 파일 잠금을 사용할 수 없습니다.") from exc
        yield

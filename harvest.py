"""Single Toolforge collection worker. Never performs Wikimedia writes."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from datetime import date

import jobs
from storage import initialize, file_lock, read_json, save_json


def size(path):
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def child(key):
    from collect import fetch, NoIssue
    from gwanbo import DAILY, prepare
    from tf import configure
    from storage import root
    configure(root())
    row = jobs.snapshot()["jobs"][key]
    if row["state"] != "collecting":
        return 10
    work = jobs.directory(key)
    args = SimpleNamespace(date=date.fromisoformat(row["date"]), volume=row["volume"],
                           headed=False, restricted=True, run_id=key, ocr=row["ocr"],
                           lang="kor+eng", psm=3, limit=None, out=work, max_pages=jobs.MAX_PAGES)
    try:
        files = fetch(DAILY, args, Path(tempfile.gettempdir()))
    except NoIssue:
        return 11
    except ValueError:
        return 12
    if len(files) != 1:
        return 12
    pdf, meta = files[0]
    if meta["date"] != row["date"] or meta["volume"] != row["volume"]:
        return 12
    if not 0 < pdf.stat().st_size <= jobs.MAX_PDF:
        return 13
    try:
        dest = prepare(pdf, meta, args)
    except ValueError:
        return 14
    m = read_json(dest / "manifest.json")
    if not m["total"] == m["processed"] or m["trial"]:
        return 14
    from posting import file_hash, sha
    import json
    hashes = [file_hash(dest / "pages" / f"{i:04d}.json") for i in range(1, m["total"] + 1)]
    save_json(dest / "fingerprints.json", hashes)
    save_json(work / "result.json", {
        "folder": dest.relative_to(work).as_posix(), "number": m["number"], "total": m["total"],
        "seal": sha(json.dumps(hashes).encode()), "bytes": pdf.stat().st_size,
        "processed": m["total"], "sha256": m["sha256"], "source": m["source"], "commons": m["commons"],
        "flagged": len(m["flagged_pages"]), "sensitive": m["flags"].get("개인정보 검토", 0),
        "held": m["flags"].get("OCR 보류", 0),
    })
    return 0


ERRORS = {
    11: "해당 날짜는 휴간일이거나 미발행일입니다.",
    12: "권명 또는 목차를 확인할 수 없습니다. 전자관보에서 날짜와 정확한 권명을 확인하세요.",
    13: "PDF 50 MiB 또는 작업 공간 한도를 초과했습니다.",
    14: "PDF를 처리할 수 없습니다. 최대 500쪽, 전사 결과 12 MiB까지 지원합니다.",
    15: "수집·전사 제한 시간 30분을 초과했습니다.",
}


def run_one(row):
    work = jobs.directory(row["id"])
    work.mkdir(mode=0o700, parents=True)
    with tempfile.TemporaryDirectory(prefix="kg-fetch-") as temp:
        env = {k: v for k, v in os.environ.items()
               if k in {"PATH", "LANG", "HOME", "LC_ALL", "LD_LIBRARY_PATH", "TOOL_DATA_DIR",
                        "KOGWANBO_HOME", "TESSDATA_PREFIX", "PYTHONPATH", "SSL_CERT_FILE",
                        "FONTCONFIG_PATH", "FONTCONFIG_FILE", "XDG_DATA_DIRS", "SYSTEMROOT"}}
        env.update(TMPDIR=temp, TEMP=temp, TMP=temp, OMP_THREAD_LIMIT="1")
        p = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), row["id"]],
                             env=env, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 1800
        next_beat = 0
        next_tidy = time.monotonic() + 60
        try:
            while p.poll() is None:
                if time.monotonic() >= deadline:
                    return 15
                if time.monotonic() >= next_beat:
                    jobs.heartbeat()
                    next_beat = time.monotonic() + 15
                if time.monotonic() >= next_tidy:
                    jobs.tidy()
                    next_tidy = time.monotonic() + 60
                try:
                    if size(Path(temp)) > 180 * jobs.MIB or size(work) > jobs.MAX_FOLDER:
                        return 13
                except FileNotFoundError:
                    pass
                time.sleep(3)
            return p.returncode
        finally:
            if p.poll() is None:
                if os.name == "posix":
                    os.killpg(p.pid, signal.SIGKILL)
                else:
                    p.kill()
                p.wait()


def finish(row, code):
    key = row["id"]
    work = jobs.directory(key)
    if not code:
        result = read_json(work / "result.json")
        result["size"] = size(work)
        if result["size"] <= jobs.MAX_FOLDER:
            jobs.collected(key, result)
            return
        code = 13
    if work.exists():
        shutil.rmtree(work)
    jobs.collected(key, message=ERRORS.get(code, "전자관보 수집 또는 PDF 처리 실패. 잠시 뒤 다시 시도하세요."))


def worker():
    initialize()
    base = jobs.data()
    base.mkdir(mode=0o700, exist_ok=True)
    with file_lock(base / "collector.lock"):
        jobs.tidy(recover=True)
        print("KoGwanbo 0.3.0 · 수집 작업자 시작", flush=True)
        next_tidy = 0
        next_beat = 0
        while True:
            if time.monotonic() >= next_beat:
                jobs.heartbeat()
                next_beat = time.monotonic() + 15
            if time.monotonic() >= next_tidy:
                jobs.tidy()
                next_tidy = time.monotonic() + 60
            if not any(r["state"] == "waiting" for r in jobs.snapshot()["jobs"].values()):
                time.sleep(5)
                continue
            row = jobs.claim()
            if not row:
                continue
            try:
                code = run_one(row)
            except Exception as exc:
                print("수집 중단", type(exc).__name__, flush=True)
                code = 10
            finish(row, code)
            print("수집 결과", code, flush=True)
            time.sleep(3)


if __name__ == "__main__":
    for key in list(os.environ):
        if key.startswith(("KG_", "MW_OAUTH_", "MW_BOT_")):
            os.environ.pop(key)
    if len(sys.argv) == 2:
        raise SystemExit(child(sys.argv[1]))
    worker()

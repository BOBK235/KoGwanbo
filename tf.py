"""Toolforge에서 kg 뒤에 명령을 붙여 실행한다. 일반 문서 자동 게시 기능은 없다."""
import argparse
from contextlib import contextmanager
from datetime import date, datetime, timedelta
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from gwanbo import DAILY, KST, digest, prepare
from limits import TooMany, admit_job, label, usage
from storage import (initialize, root, exclusive, records, find_record, folder_of,
                     read_json, valid_id, snapshot, save_json)

VERSION = "0.2.1"
PIPELINE_VERSION = "0.2.0"  # Web-only revisions must not invalidate existing drafts.


def configure(data):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(data / "browser")
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    # heroku/deb-packages는 /usr 외부에 프로그램과 언어 데이터를 설치한다.
    layer = Path("/layers/heroku_deb-packages/packages")
    if (layer / "usr/bin").is_dir():
        os.environ["PATH"] = str(layer / "usr/bin") + os.pathsep + os.environ.get("PATH", "")
    if "TESSDATA_PREFIX" not in os.environ:
        for base in [layer, Path("/"), Path("/app/.apt")]:
            model = next((base / "usr/share/tesseract-ocr").glob("*/tessdata/kor.traineddata"), None)
            if model:
                os.environ["TESSDATA_PREFIX"] = str(model.parent)
                break


def check_environment(install=False):
    from playwright.sync_api import sync_playwright
    import pdfplumber
    print(f"KoGwanbo {VERSION} / Python {sys.version.split()[0]} / pdfplumber {pdfplumber.__version__}")
    print("저장 경로", root())
    if install:
        subprocess.run([sys.executable, "-m", "playwright", "install", "--only-shell", "chromium"],
                       check=True, timeout=600)
    if not shutil.which("tesseract"):
        raise RuntimeError("Tesseract가 없습니다. project.toml의 빌드 결과를 확인하세요.")
    langs = subprocess.check_output(["tesseract", "--list-langs"], text=True, timeout=20)
    missing = {"eng", "kor", "chi_tra", "kor_vert", "chi_tra_vert"} - set(langs.splitlines())
    if missing:
        raise RuntimeError(f"TESSDATA_PREFIX 또는 언어 팩 확인 필요 {sorted(missing)}")
    from PIL import Image, ImageDraw
    with tempfile.TemporaryDirectory() as temp:
        image = Image.new("L", (480, 80), "white")
        ImageDraw.Draw(image).text((15, 15), "Gwanbo 2026", fill="black", font_size=32)
        sample = Path(temp) / "test.png"
        image.save(sample)
        result = subprocess.run(["tesseract", str(sample), "stdout", "-l", "kor+eng", "--psm", "7"],
                                capture_output=True, timeout=30, check=True)
        if not result.stdout.strip():
            raise RuntimeError("OCR 시험 이미지의 결과가 비었습니다.")
    print("Tesseract 언어 팩 및 OCR 실행 확인")
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        try:
            p = b.new_page(locale="ko-KR", timezone_id="Asia/Seoul")
            p.set_content("<h1>관보</h1>")
            if p.locator("h1").inner_text() != "관보":
                raise RuntimeError("브라우저 실행 확인 실패")
            print("Chromium", b.version)
        finally:
            b.close()
    print("READY · 전자관보와 위키 접속은 별도로 확인하세요.")


def settings(args):
    return {"version": PIPELINE_VERSION, "ocr": args.ocr, "lang": args.lang,
            "psm": args.psm, "limit": args.limit, "edition": args.edition}


def stamp(meta, args):
    basis = [meta, settings(args)]
    return hashlib.sha256(json.dumps(basis, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def process(pdf, meta, args):
    key = stamp(meta, args)
    sha = digest(pdf, "sha256")
    args.run_id = hashlib.sha256((key + sha).encode()).hexdigest()[:16]
    path = root() / "records" / (args.run_id + ".json")
    if path.exists():
        old = find_record(args.run_id)
        directory = folder_of(old)
        if (directory / "manifest.json").is_file() and digest(directory.parent / "original.pdf", "sha256") == sha:
            print("기존 초안 보존", old["id"], directory)
            return
        raise RuntimeError("기존 기록의 파일이 누락되었거나 다릅니다. 별도 edition으로 재처리하세요.")
    if args.cmd == "local":
        admit_job("prepare")
    args.out = root() / "work"
    out = prepare(pdf, meta.copy(), args)
    m = read_json(out / "manifest.json")
    if sha != m["sha256"]:
        raise RuntimeError("처리 중 PDF가 변경되었습니다.")
    record = {
        "id": args.run_id, "folder": out.relative_to(args.out).as_posix(), "sha256": sha,
        "date": m["date"], "number": m["number"], "volume": m["volume"],
        "content_id": m.get("content_id"), "settings": settings(args),
        "total": m["total"], "processed": m["processed"], "toc": m["toc_candidates"],
        "flagged": len(m["flagged_pages"]), "held": m["flags"].get("OCR 보류", 0),
        "finished": datetime.now(KST).isoformat(timespec="seconds"),
        "state": "trial" if args.limit is not None else "draft",
    }
    save_json(path, record)
    snapshot()
    print("작업 ID", record["id"], "공개 편집 없음")


def collect(args):
    usage("prepare", require_room=True)
    from collect import NoIssue, fetch
    cache = records()
    def skip(meta):
        if args.refresh:
            return False
        for row in cache:
            if (meta["content_id"] == row["content_id"] and row["settings"] == settings(args)
                and all(meta[k] == row[k] for k in ("date", "number", "volume"))):
                folder = folder_of(row)
                if (folder / "manifest.json").is_file() and (folder.parent / "original.pdf").is_file():
                    previous = read_json(folder / "source.json")
                    if previous.get("web_toc") == meta["web_toc"]:
                        print("같은 권과 목차가 이미 있습니다.", row["id"])
                        return True
        return False

    blocked = None

    def skip_or_reserve(meta):
        nonlocal blocked
        if blocked or skip(meta):
            return True
        try:
            admit_job("prepare")
        except TooMany as exc:
            blocked = exc
            return True
        return False

    args.skip_known = skip_or_reserve
    args.headed = False
    if args.cmd == "scheduled":
        args.date = datetime.now(KST).date() - timedelta(days=1)
    if not 2001 <= args.date.year or args.date > datetime.now(KST).date():
        raise ValueError("일자별 수집은 2001년부터 한국 시간 오늘까지 가능합니다.")
    print("수집일", args.date)
    # 브라우저 프로세스에는 도구의 인증 변수를 전달하지 않는다.
    with tempfile.TemporaryDirectory() as tmp:
        try:
            files = fetch(DAILY, args, Path(tmp))
        except NoIssue:
            print("NO_ISSUE", args.date)
            return
        for pdf, meta in files:
            process(pdf, meta, args)
        if blocked:
            raise blocked


@contextmanager
def wiki_session():
    # Pywikibot의 설정과 쿠키는 해당 컨테이너에서만 사용한다.
    with tempfile.TemporaryDirectory(prefix="kg-pwb-") as temp:
        user, suffix, password = (os.environ.pop("KG_BOT_" + key, "").strip()
                                  for key in ("USER", "SUFFIX", "PASSWORD"))
        if not all([user, suffix, password]) or "@" in user or "@" in suffix:
            raise ValueError("KG_BOT_USER, KG_BOT_SUFFIX, KG_BOT_PASSWORD 설정을 확인하세요.")
        os.environ["PYWIKIBOT_DIR"] = temp
        base = Path(temp)
        (base / "user-config.py").write_text(
            "family='wikisource'\nmylang='ko'\n"
            + f"usernames['wikisource']['ko'] = {user!r}\nusernames['commons']['commons'] = {user!r}\n"
            + "password_file = 'kg-password.cfg'\nmaxlag = 5\nput_throttle = 10\n", encoding="utf8")
        secret = base / "kg-password.cfg"
        secret.write_text(f"({user!r}, BotPassword({suffix!r}, {password!r}))\n", encoding="utf8")
        secret.chmod(0o600)
        yield


def review(args):
    from publish import plan, publish
    record = find_record(args.id)
    if record["state"] == "trial":
        raise ValueError("연습용 초안은 게시할 수 없습니다. --limit을 빼고 수집하세요.")
    folder = folder_of(record)
    job = plan(folder, args.pages or "")
    if job[0]["sha256"] != record["sha256"]:
        raise ValueError("원본과 작업 기록의 해시가 다릅니다.")
    print(job[0]["commons"], "· 선택한 쪽", len(job[4]))
    print("원본 PDF 전체가 공개 대상입니다. 일반 이름공간은 변경하지 않습니다.")
    if args.cmd == "plan":
        print("오프라인 확인값", job[5])
        return
    sending = args.cmd == "publish"
    if sending and not hmac.compare_digest(args.confirm, job[5]):
        raise ValueError("검토한 내용이나 선택 범위가 달라졌습니다. check를 다시 실행하세요.")
    if sending and record.get("last_confirm") == job[5]:
        print("직전에 같은 내용과 범위로 게시 완료했습니다. 중복 요청 생략")
        return
    with wiki_session():
        if sending:
            admit_job("publish")
        publish(job, sending)
    if sending:
        print("위키 처리 완료. 기존 문서는 유지했습니다.")
        record["state"] = "submitted"
        record["submitted_at"] = datetime.now(KST).isoformat(timespec="seconds")
        record["last_selection"] = args.pages or "index"
        record["last_confirm"] = job[5]
        save_json(root() / "records" / (args.id + ".json"), record)
        snapshot()
    else:
        print("온라인 점검 확인값", job[5])


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(required=True, dest="cmd")
    for name in ("setup", "doctor", "list", "snapshot", "quota"):
        sub.add_parser(name)
    for name in ("fetch", "scheduled", "local"):
        m = sub.add_parser(name)
        if name != "scheduled":
            m.add_argument("date", type=date.fromisoformat)
        if name == "local":
            m.add_argument("file", help="inbox 내부의 PDF 파일명")
            m.add_argument("--number", required=True)
            m.add_argument("--source", default="")
        else:
            m.add_argument("--refresh", action="store_true")
        m.add_argument("--volume", default="정호" if name == "local" else None)
        m.add_argument("--ocr", choices=["auto", "off", "always"], default="auto")
        m.add_argument("--lang", default="kor+eng")
        m.add_argument("--psm", type=int, choices=range(3,14), default=3)
        m.add_argument("--limit", type=int)
        m.add_argument("--edition", type=int, default=1, help="같은 원본을 다시 전사할 경우 올리는 작업 차수")
    for name in ("check", "plan", "publish"):
        m = sub.add_parser(name)
        m.add_argument("id", type=valid_id)
        choice = m.add_mutually_exclusive_group(required=True)
        choice.add_argument("--pages", help="PDF 쪽 번호. 예시 4,6-9")
        choice.add_argument("--index-only", action="store_true", help="원본 전체와 색인, 페이지 제외")
        if name == "publish":
            m.add_argument("--confirm", required=True)
    return p


def main():
    for key in list(os.environ):
        if key.startswith("MW_OAUTH_") or key in ("KG_ADMIN_USER_IDS", "KG_REVIEW_SHA256"):
            os.environ.pop(key)
    args = parser().parse_args()
    if args.cmd not in ("publish", "check"):
        for secret in list(os.environ):
            if secret.startswith("KG_BOT_"):
                os.environ.pop(secret)
    data = initialize()
    configure(data)
    if args.cmd == "list":
        for r in records():
            print(r["id"], r["date"], r["number"], r["volume"], r["state"],
                  f'{r["processed"]}/{r["total"]}', folder_of(r))
        return
    with exclusive():
        if args.cmd == "quota":
            print("관보 준비", label(usage("prepare")))
            print("위키 게시", label(usage("publish")))
            return
        if args.cmd in ("snapshot", "setup"):
            snapshot()
            print("공개 현황 요약 갱신")
            if args.cmd == "snapshot":
                return
        if args.cmd in ("setup", "doctor"):
            check_environment(args.cmd == "setup")
        elif args.cmd in ("publish", "plan", "check"):
            review(args)
        else:
            if (args.limit is not None and args.limit < 1) or args.edition < 1:
                raise ValueError("limit과 edition은 양수여야 합니다.")
            if not re.fullmatch(r"[a-zA-Z0-9_+]+", args.lang):
                raise ValueError("언어 팩 이름을 확인하세요.")
            if args.cmd == "local":
                inbox = (data / "inbox").resolve()
                file = (inbox / args.file).resolve()
                if file.parent != inbox or file.suffix.lower() != ".pdf" or not file.is_file():
                    raise ValueError("inbox 안의 PDF를 지정하세요.")
                process(file, {"date":args.date.isoformat(), "number":args.number, "volume":args.volume,
                               "source":args.source}, args)
            else:
                collect(args)


if __name__ == "__main__":
    try:
        main()
    except TooMany as exc:
        raise SystemExit(str(exc)) from None

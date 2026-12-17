"""Single-use, session-bound publication previews and a bounded web publisher."""
import hashlib
import hmac
import json
import os
import re
import secrets
from threading import Lock, Thread
import time

import jobs
from limits import TooMany
from oauth_login import InvalidLogin
from storage import read_json
import wiki_api

SLOT = Lock()
LIVE = os.getenv("KG_LIVE_EDITS", "1") == "1"
MODES = {"file": "공용 PDF만", "index": "공용 PDF와 위키문헌 색인",
         "pages": "공용 PDF, 색인 및 선택한 페이지"}
PLACEHOLDER = "<!-- 한국 및 미국 저작권 검토 후 근거 기입 -->"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path, algorithm="sha256"):
    with path.open("rb") as f:
        return hashlib.file_digest(f, algorithm).hexdigest()


def selection(text, total):
    if len(text) > 2000 or not text:
        raise jobs.Invalid("게시할 PDF 쪽을 지정하세요.")
    selected = set()
    for part in text.split(","):
        m = re.fullmatch(r"([1-9][0-9]{0,2})(?:-([1-9][0-9]{0,2}))?", part.strip())
        if not m:
            raise jobs.Invalid("쪽 번호는 1,3-5 형식으로 입력하세요.")
        a, b = int(m[1]), int(m[2] or m[1])
        if not 1 <= a <= b <= total <= jobs.MAX_PAGES:
            raise jobs.Invalid("PDF 쪽 범위를 확인하세요.")
        selected.update(range(a, b+1))
    return sorted(selected)


def plan(row, mode, text, licenses, full=False):
    if row["state"] not in jobs.READY | {"sending"} or row["until"] <= time.time():
        raise jobs.Conflict("현재 게시할 수 없는 작업입니다.")
    if mode not in MODES or (mode != "pages" and text):
        raise jobs.Invalid("게시 범위를 선택하고 필요한 경우에만 쪽을 지정하세요.")
    tags = [s.strip() for s in licenses.split(",")] if licenses else []
    if len(tags) > 3 or any(not re.fullmatch(
            r"(?:PD-[a-z0-9 -]+|CC-[a-z0-9. -]+|CC0|KOGL(?:-[a-z0-9 -]+)?)", t, re.I | re.ASCII)
            or len(t) > 90 for t in tags):
        raise jobs.Invalid("라이선스 틀 이름만 최대 3개까지 입력하세요. 매개변수가 필요한 자료는 수동 검토하세요.")
    folder = jobs.folder(row)
    m = read_json(folder / "manifest.json")
    name = m["commons"]
    if (m["trial"] or m["processed"] != m["total"] or m["total"] != row["total"]
            or m["sha256"] != row["sha256"] or name != row["commons"]
            or not re.fullmatch(r"대한민국 관보 제[0-9-]+호 [가-힣0-9-]+ \([0-9-]{10}\)\.pdf", name)
            or m["index"] != "색인:" + name or m["source"] != row["source"]
            or not re.fullmatch(r"https://gwanbo\.go\.kr/ezpdf/customLayout\.jsp\?contentId=I[0-9]+", m["source"])):
        raise jobs.Invalid("원본과 작업 기록이 일치하지 않습니다.")
    seqs = selection(text, m["total"]) if mode == "pages" else []
    description = (folder / "commons.wiki").read_text("utf8")
    index = (folder / "index.wiki").read_text("utf8")
    if (PLACEHOLDER not in description or m["source"] not in description
            or not index.startswith("{{:MediaWiki:Proofreadpage_index_template\n")
            or "|쪽별 색인=" not in index):
        raise jobs.Invalid("공용 설명 또는 색인 서식을 확인하세요.")
    description = description.replace(PLACEHOLDER, "\n".join("{{"+t+"}}" for t in tags))
    fingerprints = read_json(folder / "fingerprints.json")
    if sha(json.dumps(fingerprints).encode()) != row["seal"]:
        raise jobs.Conflict("전사본이 변경되었습니다.")
    digest = sha(json.dumps([row["id"], m, mode, seqs, description, index, row["seal"]],
                            sort_keys=True, ensure_ascii=False).encode())
    pdf = folder.parent / "original.pdf"
    rows = []
    if full:
        if (pdf.stat().st_size > jobs.MAX_PDF or file_hash(pdf) != m["sha256"]
                or file_hash(pdf, "sha1") != m["sha1"]):
            raise jobs.Invalid("PDF 원본이 변경되었습니다. 다시 수집하세요.")
        for i in seqs:
            raw = (folder / "pages" / f"{i:04d}.json").read_bytes()
            if sha(raw) != fingerprints[i-1]:
                raise jobs.Invalid("검토한 페이지가 변경되었습니다.")
            page = json.loads(raw)
            if page["seq"] != i or page["quality"] != 1 or not page["body"].strip():
                raise jobs.Invalid(f"{i}쪽의 전사문을 확인한 후 해당 쪽을 제외하거나 다시 준비하세요.")
            rows.append(page)
    return dict(manifest=m, rows=rows, pdf=pdf, seqs=seqs, tags=tags, description=description,
                index=index, digest=digest, mode=mode)


def preview(auth, user, row, fields):
    spec = tuple(fields.get(k, "").strip() for k in ("mode", "pages", "licenses"))
    details = plan(row, *spec)
    nonce = secrets.token_urlsafe(32)
    with auth.lock:
        user.approval = (nonce, time.monotonic()+600, row["id"], spec, details["digest"])
    return details, nonce


def submit(auth, user, row, fields):
    if not LIVE:
        raise jobs.Conflict("현재 위키 게시가 일시 중지되었습니다.")
    if any(fields.get(key) != "yes" for key in ("rights", "privacy", "confirm")):
        raise jobs.Invalid("전체 원본의 권리와 개인정보, 공개 범위를 확인해야 합니다.")
    if not SLOT.acquire(blocking=False):
        raise TooMany(15)
    try:
        with auth.lock:
            approved = user.approval
            nonce = fields.get("nonce", "")
            if (not approved or not nonce.isascii() or not hmac.compare_digest(approved[0], nonce)
                    or approved[1] <= time.monotonic() or row["id"] != approved[2]):
                raise jobs.Conflict("미리보기가 만료됐거나 이미 처리됐습니다. 다시 확인하세요.")
            user.approval = None
        auth.access_for(user)
        ticket = jobs.start_post(user.uid, row["id"], approved[4])
        Thread(target=run, args=(auth, user, row["id"], ticket, approved[3], approved[4]),
               name="kg-publisher", daemon=True).start()
    except BaseException:
        SLOT.release()
        raise


def run(auth, user, key, ticket, spec, digest):
    started = time.monotonic()
    last = 0

    def report(message):
        jobs.progress(user.uid, key, ticket, message)

    def credential():
        nonlocal last
        now = time.monotonic()
        auth.access_for(user)
        if now - started > 1800:
            raise jobs.Invalid("게시 시간이 30분을 넘었습니다. 게시된 범위를 확인하세요.")
        if now - last > 30:
            report("위키 게시 작업 진행 중")
            last = now
        return auth.access_for(user)

    status = "partial"
    message = "처리 중 오류가 발생했습니다. 이미 공개된 결과를 확인한 뒤 다시 시도하세요."
    links = None
    try:
        details = plan(jobs.owned(user.uid, key), *spec, full=True)
        if details["digest"] != digest:
            raise jobs.Invalid("미리보기 이후 내용이 변경되었습니다. 다시 확인하세요.")
        agent = f"KoGwanbo/0.3.0 (https://{auth.host}/)"
        links, message = wiki_api.send(details, user.username, credential, agent, report)
        status = "published"
    except InvalidLogin:
        message = "세션이 만료되었거나 로그아웃했습니다. 이미 공개된 결과를 확인하고 다시 로그인하세요."
    except (jobs.Invalid, wiki_api.WikiError) as error:
        message = str(error)
    except Exception:
        pass  # Never expose request headers, tokens, or provider error payloads.
    finally:
        try:
            jobs.progress(user.uid, key, ticket, message, status, digest, links)
        finally:
            SLOT.release()

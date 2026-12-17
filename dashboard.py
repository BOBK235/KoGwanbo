"""Public CLI snapshot, private user workspace and separate operator review."""
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path
from threading import Lock
import json
import os
import re
import sys
import time

import jobs
import portal
from limits import Burst, TooMany, label, usage, WARN
from oauth_login import (ReviewAuth, InvalidLogin, ProviderError, cookie,
                         SESSION, SESSION_TTL, PENDING)
from storage import read_json, records, root, find_record, folder_of, valid_id

for key in list(os.environ):
    if key.startswith("KG_BOT_") or key == "KG_REVIEW_SHA256":
        os.environ.pop(key)

AUTH = ReviewAuth()
BURST = Burst()
IMAGE_LOCK = Lock()
EXCHANGE_LOCK = Lock()
PRIVATE_LOCK = Lock()
SUMMARY_LOCK = Lock()
HEALTH_LOCK = Lock()
summary_cache = None
private_cache = None
health_cache = None
STATES = {"draft": "검토 대기", "trial": "시험 수집", "submitted": "게시 명령 완료"}
CSS = Path(__file__).with_name("dashboard.css").read_bytes()
NOT_FOUND = ("404 Not Found", "text/plain", "찾을 수 없습니다.", [])


def shell(title, content, user=None):
    link = '<a class="button" href="/my">내 작업함 · 로그인</a>' if AUTH.enabled else ""
    if user:
        link = f"""<a class="button" href="/my">내 작업함</a><form class="account" method="post" action="/logout">
        <span>{escape(user.username)}</span><input type="hidden" name="csrf" value="{user.csrf}">
        <button>로그아웃</button></form>"""
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · KoGwanbo</title><link href="/style.css" rel="stylesheet"></head>
<body><header><nav><a class="brand" href="/">KoGwanbo</a><span>한국어 위키문헌</span>{link}</nav></header>
<main>{content}</main><footer>KoGwanbo 0.3.0 · 한국 표준시 기준</footer></body></html>"""


def meter(n):
    attr = ' class="warning" role="alert"' if n >= WARN else ""
    return f"<p{attr}>내가 열어 본 관보 · {label(n)} · 같은 작업의 다른 쪽은 추가로 세지 않습니다.</p>"


def overview(data, user=None, page=1):
    private = user is not None
    status = pager = ""
    if private:
        count = len(data)
        pages = sum(r["processed"] for r in data)
        held = sum(r["held"] for r in data)
        rows = data[50*(page-1):50*page]
        if page > 1:
            pager += f'<a href="/review?page={page-1}">← 이전 목록</a> '
        if count > page * 50:
            pager += f'<a href="/review?page={page+1}">다음 목록 →</a>'
        status = meter(usage("review", user.uid))
    else:
        count, pages, held, rows = (data[k] for k in ("count", "processed", "held", "rows"))
        if count > len(rows):
            status = "<p>아래 표에는 최근 100건만 표시합니다.</p>"
    title = "전사문 검토" if private else "대한민국 관보 수집 현황"
    desc = ("관보를 선택하면 원본과 전사 초안을 나란히 볼 수 있습니다." if private else
            "운영자가 수집한 관보의 집계입니다. 개인 작업은 본인의 작업함에서만 볼 수 있습니다.")
    metrics = "".join(f"<div><span>{k}</span><strong>{v:,}</strong></div>" for k,v in
                      (("작업 수",count),("처리한 쪽",pages),("OCR 보류 쪽",held)))
    body = []
    for r in rows:
        title_cell = f"제{escape(r['number'])}호 · {escape(r['volume'])}"
        if private:
            job = valid_id(r["id"])
            title_cell = f'<a href="/review/{job}/1">{title_cell}</a> <small>{job}</small>'
        body.append(f"""<tr><td>{escape(r["date"])}</td><td>{title_cell}</td>
<td>{r["processed"]:,} / {r["total"]:,}</td><td>{r["toc"]:,}</td>
<td>{r["held"]:,}</td><td><span class="state">{STATES[r["state"]]}</span></td></tr>""")
    entries = "".join(body) or '<tr><td colspan="6">처리된 관보가 없습니다. 첫 수집 작업을 실행하세요.</td></tr>'
    intro = ""
    if not private and AUTH.enabled:
        intro = """<section class="panel hero"><div><h2>대한민국 관보를 위키문헌으로</h2>
        <p>위키미디어 계정으로 로그인해 원본을 받고 전사문을 검토하세요. 공개할 범위는 직접 정합니다.</p></div>
        <a class="login" href="/my">내 작업함 열기 →</a></section>"""
    return shell(title, f"""{intro}<h1>{title}</h1><p>{desc}</p>{status}<section class="metrics">{metrics}</section>
<div class="list"><table><thead><tr><th>발행일</th><th>관보</th><th>처리 / 전체 쪽</th>
<th>목차 후보</th><th>OCR 보류</th><th>상태</th></tr></thead><tbody>{entries}</tbody></table></div>{pager}""", user)


def render_page(folder, seq):
    import pypdfium2 as pdfium
    with pdfium.PdfDocument(folder.parent / "original.pdf") as doc:
        page = doc[seq-1]
        scale = min(2.0, 1850 / max(page.get_size()))
        bitmap = page.render(scale=scale)
        try:
            output = BytesIO()
            bitmap.to_pil().convert("RGB").save(output, format="JPEG", quality=87)
            return output.getvalue()
        finally:
            bitmap.close()
            page.close()


def detail(r, folder, seq, user, used):
    job = r["id"]
    prefix = f"/my/{job}/" if used is None else f"/review/{job}/"
    back = f'<a href="/my/{job}">← 관보 상세 · 게시 범위 선택</a>' if used is None else '<a href="/review">← 검토 목록</a>'
    display = "" if used is None else meter(used)
    row = read_json(folder / "pages" / f"{seq:04d}.json")
    m = read_json(folder / "manifest.json")
    title = f"제{r['number']}호 · {r['volume']} · {seq}쪽"
    prev = f'<a href="{prefix}{seq-1}">← 이전 쪽</a>' if seq > 1 else ""
    nxt = f'<a href="{prefix}{seq+1}">다음 쪽 →</a>' if seq < r["processed"] else ""
    links = " ".join(f'<a href="{prefix}{n}">{n}</a>' for n in m["flagged_pages"] if type(n) is int and 1 <= n <= r["processed"])
    options = "".join(f'<option value="{n}"{" selected" if n == seq else ""}>{n}쪽</option>'
                      for n in range(1, r["processed"]+1))
    flags = " · ".join(row["flags"]) or "자동 표시 없음"
    return shell(title, f"""{back}
<h1>{escape(title)}</h1>{display}<div class="pager">{prev}
<form action="{prefix}go" method="get"><select aria-label="PDF 쪽 번호" name="p">{options}</select>
<button>이동</button></form>{nxt}</div>
<p>{escape(r['date'])} · {job} · {escape(row['method'].upper())} · {escape(flags)}</p>
<details><summary>검토 표시가 있는 쪽 ({r["flagged"]})</summary><div class="numbers">{links}</div></details>
<div class="spread"><section><h2>원본 PDF</h2><a href="{prefix}{seq}.jpg" target="_blank" rel="noreferrer">
<img src="{prefix}{seq}.jpg" alt="원본 {seq}쪽 확대"></a></section>
<section><h2>교정 전 초안</h2><small>{escape(row['header'])}</small><pre>{escape(row['body'])}</pre>
<small>{escape(row['footer'])}</small>
<details><summary>PDF 추출문</summary><pre>{escape(row['pdf_text'])}</pre></details>
<details><summary>OCR 결과</summary><pre>{escape(row['ocr_text'] or '결과 없음')}</pre></details>
</section></div>""", user)


def public(env):
    global summary_cache
    with SUMMARY_LOCK:
        now = time.monotonic()
        if not summary_cache or summary_cache[0] <= now:
            path = root() / "overview.json"
            try:
                with path.open("rb") as stream:
                    raw = stream.read(262145)
            except FileNotFoundError:
                return "503 Service Unavailable", "text/plain", "공개 현황을 준비하고 있습니다.", []
            if len(raw) > 262144:
                raise ValueError
            data = json.loads(raw)
            if len(data["rows"]) > 100:
                raise ValueError
            html = overview(data).encode("utf-8")
            summary_cache = now + 60, html, '"' + sha256(html).hexdigest() + '"'
        _, html, etag = summary_cache
    headers = [("ETag", etag), ("Cache-Control", "public, max-age=30")]
    if env.get("HTTP_IF_NONE_MATCH") == etag:
        return "304 Not Modified", "text/html", b"", headers
    return "200 OK", "text/html", html, headers


def review(env, user):
    global private_cache
    path = env["PATH_INFO"]
    query = env.get("QUERY_STRING", "")
    head = env["REQUEST_METHOD"] == "HEAD"
    BURST.take(("review", user.uid), 120)
    if path == "/review":
        m = re.fullmatch(r"page=([1-9][0-9]{0,5})", query)
        if query and not m:
            return NOT_FOUND
        if head:
            return "200 OK", "text/html", None, []
        with PRIVATE_LOCK:
            now = time.monotonic()
            if not private_cache or private_cache[0] <= now:
                private_cache = now + 60, records()
            rows = private_cache[1]
        return "200 OK", "text/html", overview(rows, user, int(m[1]) if m else 1), []
    match = re.fullmatch(r"/review/([0-9a-f]{16})/(?:go|([1-9][0-9]{0,5})(\.jpg)?)", path)
    if not match:
        return NOT_FOUND
    r = find_record(match[1])
    if not match[2]:
        go = re.fullmatch(r"p=([1-9][0-9]{0,5})", query)
        if go and int(go[1]) <= r["processed"]:
            return "303 See Other", "text/plain", "", [("Location", f"/review/{match[1]}/{go[1]}")]
        return NOT_FOUND
    seq = int(match[2])
    if seq > r["processed"]:
        return NOT_FOUND
    folder = folder_of(r)
    image = bool(match[3])
    source = folder.parent / "original.pdf" if image else folder / "pages" / f"{seq:04d}.json"
    if not source.is_file():
        return NOT_FOUND
    if head:
        return "200 OK", "image/jpeg" if image else "text/html", None, []
    if image:
        BURST.take(("image", user.uid), 30)
        if not IMAGE_LOCK.acquire(blocking=False):
            raise TooMany(2)
        try:
            usage("review", user.uid, issue=r["id"], reserve=True)
            return "200 OK", "image/jpeg", render_page(folder, seq), []
        finally:
            IMAGE_LOCK.release()
    used = usage("review", user.uid, issue=r["id"], reserve=True)
    return "200 OK", "text/html", detail(r, folder, seq, user, used), []


def callback(env):
    if not EXCHANGE_LOCK.acquire(blocking=False):
        raise TooMany(2)
    try:
        uid, sid = AUTH.finish(env)
    except InvalidLogin:
        return "400 Bad Request", "text/html", shell("로그인 실패",
            '<h1>로그인을 완료하지 못했습니다.</h1><a href="/oauth/login">다시 로그인</a>'), [cookie(PENDING)]
    except ProviderError:
        return "502 Bad Gateway", "text/html", shell("로그인 실패",
            '<h1>위키미디어 계정을 확인할 수 없습니다.</h1><a href="/my">다시 시도</a>'), [cookie(PENDING)]
    finally:
        EXCHANGE_LOCK.release()
    return "303 See Other", "text/plain", "", [
        ("Location", "/my"), cookie(PENDING), cookie(SESSION, sid, SESSION_TTL)]


def health():
    # Health probes must not compete for a shared 429 allowance.
    global health_cache
    with HEALTH_LOCK:
        now = time.monotonic()
        if not health_cache or health_cache[0] <= now:
            try:
                ready = (root() / "records").is_dir()
            except (OSError, RuntimeError):
                ready = False
            health_cache = now + 10, ready
        if not health_cache[1]:
            return "503 Service Unavailable", "text/plain", "storage unavailable", []
        return "200 OK", "text/plain", "ok", []


def route(env):
    path, method = env.get("PATH_INFO", ""), env["REQUEST_METHOD"]
    AUTH.expire()
    methods = ("GET", "HEAD", "POST") if path == "/my" or path.startswith("/my/") else (
        ("POST",) if path == "/logout" else (
        ("GET",) if path in ("/oauth/login", "/oauth/callback") else ("GET", "HEAD")))
    if method not in methods:
        return "405 Method Not Allowed", "text/plain", "지원하지 않는 요청입니다.", [("Allow", ", ".join(methods))]
    if path == "/style.css":
        return "200 OK", "text/css", CSS, [("Cache-Control", "public, max-age=300")]
    if path == "/healthz":
        return health()
    if path == "/":
        BURST.take("public", 240)
        return public(env)
    if not AUTH.accepts(env):
        return NOT_FOUND
    if path == "/oauth/login":
        BURST.take("login", 20)
        return "302 Found", "text/plain", "", AUTH.begin(env)
    if path == "/oauth/callback":
        BURST.take("callback", 30)
        return callback(env)
    if path == "/logout":
        try:
            return "303 See Other", "text/plain", "", AUTH.logout(env)
        except InvalidLogin:
            return "403 Forbidden", "text/plain", "로그아웃 요청을 확인하세요.", []
    if path in ("/my", "/review") or path.startswith(("/review/", "/my/")):
        user = AUTH.current(env)
        if not user:
            BURST.take("anonymous", 60)
            return "401 Unauthorized", "text/html", shell("로그인 필요", """<h1>내 관보 작업함</h1>
            <p>위키미디어 계정으로 누구나 관보를 수집하고 검토할 수 있습니다. 게시에는 본인의 위키 권한이 필요합니다.</p>
            <a class="login" href="/oauth/login">위키미디어로 로그인</a>"""), []
        if path == "/my" or path.startswith("/my/"):
            return portal.route(env, AUTH, user, shell, detail, render_page, IMAGE_LOCK)
        if user.uid not in AUTH.admins:
            if path == "/review":
                return "303 See Other", "text/plain", "", [("Location", "/my")]
            return NOT_FOUND
        return review(env, user)
    return NOT_FOUND


def application(environ, start_response):
    try:
        status, mime, content, extra = route(environ)
    except InvalidLogin:
        status, mime, content, extra = "403 Forbidden", "text/plain", "로그인과 요청의 유효성을 확인하세요.", []
    except jobs.Invalid as exc:
        status = "409 Conflict" if isinstance(exc, jobs.Conflict) else "400 Bad Request"
        mime, content, extra = "text/html", shell("작업 확인", f'<h1>작업을 확인하세요</h1><p>{escape(str(exc))}</p><a href="/my">내 작업함</a>'), []
    except TooMany as exc:
        status, mime, content, extra = ("429 Too Many Requests", "text/plain", str(exc),
                                       [("Retry-After", str(exc.retry))])
    except FileNotFoundError:
        status, mime, content, extra = NOT_FOUND
    except Exception as exc:
        print("dashboard", type(exc).__name__, file=sys.stderr)
        status, mime, content, extra = "503 Service Unavailable", "text/plain", "저장소와 설정을 확인하세요.", []
    file = isinstance(content, portal.Download)
    raw = content.encode("utf8") if isinstance(content, str) else (content or b"")
    # Same-origin POSTs carry the browser's Origin. Never forward the callback URL.
    referrer = "same-origin" if environ.get("PATH_INFO", "").startswith(("/my","/review")) else "no-referrer"
    headers = [("Content-Type", mime + ("; charset=utf-8" if mime.startswith("text/") else "")),
               ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", referrer),
               ("X-Robots-Tag","noindex, nofollow"),
               ("Content-Security-Policy", "default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")]
    if content is not None and not status.startswith("304"):
        headers.append(("Content-Length", str(content.length if file else len(raw))))
    if not any(k == "Cache-Control" for k, _ in extra):
        headers.append(("Cache-Control", "private, no-store"))
    start_response(status, headers + extra)
    if environ.get("REQUEST_METHOD") == "HEAD":
        return [b""]
    return content if file else [raw]

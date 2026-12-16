"""읽기 전용 WSGI. 원문 및 쪽 목록은 관리자 인증 뒤에만 제공한다."""
from base64 import b64decode
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path
from threading import Lock
import binascii
import hmac
import os
import re
import sys

from storage import read_json, records, root, find_record, folder_of

for key in list(os.environ):
    if key.startswith("KG_BOT_"):
        os.environ.pop(key)

IMAGE_LOCK = Lock()  # 같은 프로세스 안에서 PDFium 호출을 직렬화한다.
STATES = {"draft": "검토 대기", "trial": "시험 수집", "submitted": "게시 명령 완료"}
SECRET = os.environ.get("KG_REVIEW_SHA256", "").strip().lower()
PROTECTED = bool(re.fullmatch("[a-f0-9]{64}", SECRET))
CSS = Path(__file__).with_name("dashboard.css").read_bytes()


def authenticated(env):
    try:
        scheme, value = env.get("HTTP_AUTHORIZATION", "").split(" ", 1)
        if scheme.lower() != "basic" or len(value) > 1024 or not PROTECTED:
            return False
        user, pwd = b64decode(value, validate=True).split(b":", 1)
        return user == b"review" and len(pwd) >= 24 and hmac.compare_digest(sha256(pwd).hexdigest(), SECRET)
    except (ValueError, binascii.Error):
        return False


def shell(title, content):
    link = '<a class="button" href="/review">관리자 검토</a>' if PROTECTED else ""
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · KoGwanbo</title><link href="/style.css" rel="stylesheet"></head>
<body><header><nav><a class="brand" href="/">KoGwanbo</a><span>한국어 위키문헌</span>{link}</nav></header>
<main>{content}</main><footer>KoGwanbo 0.2.0 · 이 화면은 읽기 전용입니다. 한국 표준시 기준</footer></body></html>"""


def overview(private):
    rows = records()
    count = len(rows)
    pages = sum(r["processed"] for r in rows)
    held = sum(r["held"] for r in rows)
    title = "전사문 검토" if private else "대한민국 관보 수집 현황"
    desc = ("관보를 선택하면 원본과 전사 초안을 나란히 볼 수 있습니다." if private else
            "시험 수집과 재처리 기록을 포함한 누적 작업량입니다. 위키 게시 여부는 각 문서에서 확인하세요.")
    metrics = "".join(f"<div><span>{k}</span><strong>{v:,}</strong></div>" for k,v in
                      (("작업 수",count),("처리한 쪽",pages),("OCR 보류 쪽",held)))
    body = []
    for r in rows:
        title_cell = f"제{escape(r['number'])}호 · {escape(r['volume'])}"
        if private:
            title_cell = f'<a href="/review/{r["id"]}/1">{title_cell}</a> <small>{r["id"]}</small>'
        body.append(f"""<tr><td>{escape(r["date"])}</td><td>{title_cell}</td>
<td>{r["processed"]:,} / {r["total"]:,}</td><td>{r["toc"]:,}</td>
<td>{r["held"]:,}</td><td><span class="state">{STATES[r["state"]]}</span></td></tr>""")
    entries = "".join(body) or '<tr><td colspan="6">처리된 관보가 없습니다. 첫 수집 작업을 실행하세요.</td></tr>'
    return shell(title, f"""<h1>{title}</h1><p>{desc}</p><section class="metrics">{metrics}</section>
<div class="list"><table><thead><tr><th>발행일</th><th>관보</th><th>처리 / 전체 쪽</th>
<th>목차 후보</th><th>OCR 보류</th><th>상태</th></tr></thead><tbody>{entries}</tbody></table></div>""")


def render_page(folder, seq):
    import pypdfium2 as pdfium
    with IMAGE_LOCK, pdfium.PdfDocument(folder.parent / "original.pdf") as doc:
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


def detail(r, folder, seq):
    job = r["id"]
    prefix = f"/review/{job}/"
    row = read_json(folder / "pages" / f"{seq:04d}.json")
    m = read_json(folder / "manifest.json")
    title = f"제{r['number']}호 · {r['volume']} · {seq}쪽"
    prev = f'<a href="{prefix}{seq-1}">← 이전 쪽</a>' if seq > 1 else ""
    nxt = f'<a href="{prefix}{seq+1}">다음 쪽 →</a>' if seq < r["processed"] else ""
    links = " ".join(f'<a href="{prefix}{n}">{n}</a>' for n in m["flagged_pages"])
    options = "".join(f'<option value="{n}"{" selected" if n == seq else ""}>{n}쪽</option>'
                      for n in range(1, r["processed"]+1))
    flags = " · ".join(row["flags"]) or "자동 표시 없음"
    return shell(title, f"""<a href="/review">← 검토 목록</a>
<h1>{escape(title)}</h1><div class="pager">{prev}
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
</section></div>""")


def route(env):
    path = env.get("PATH_INFO", "")
    if env["REQUEST_METHOD"] not in {"GET", "HEAD"}:
        return "405 Method Not Allowed", "text/plain", "GET only", [("Allow", "GET, HEAD")]
    if path == "/style.css":
        return "200 OK", "text/css", CSS, []
    if path == "/healthz":
        if not (root() / "records").is_dir():
            return "503 Service Unavailable", "text/plain", "storage unavailable", []
        return "200 OK", "text/plain", "ok", []
    if path == "/":
        return "200 OK", "text/html", overview(False), []
    if PROTECTED and (path == "/review" or path.startswith("/review/")):
        if not authenticated(env):
            return "401 Unauthorized", "text/plain", "관리자 인증이 필요합니다.", [
                ("WWW-Authenticate", 'Basic realm="KoGwanbo review"')]
        if path == "/review":
            return "200 OK", "text/html", overview(True), []
        match = re.fullmatch(r"/review/([0-9a-f]{16})/([1-9]\d{0,5}|go)(\.jpg)?", path)
        if match:
            r = find_record(match[1])
            if match[2] == "go":
                query = re.fullmatch(r"p=([1-9]\d{0,5})", env.get("QUERY_STRING", ""))
                if query and int(query[1]) <= r["processed"]:
                    return "303 See Other", "text/plain", "", [("Location", f"/review/{match[1]}/{query[1]}")]
            elif int(match[2]) <= r["processed"]:
                folder, seq = folder_of(r), int(match[2])
                if match[3]:
                    return "200 OK", "image/jpeg", render_page(folder, seq), []
                return "200 OK", "text/html", detail(r, folder, seq), []
    return "404 Not Found", "text/plain", "찾을 수 없습니다.", []


def application(environ, start_response):
    try:
        status, mime, content, extra = route(environ)
    except FileNotFoundError:
        status, mime, content, extra = "404 Not Found", "text/plain", "파일을 찾을 수 없습니다.", []
    except Exception as exc:
        print("dashboard", type(exc).__name__, file=sys.stderr)
        status, mime, content, extra = "503 Service Unavailable", "text/plain", "저장소와 설정을 확인하세요.", []
    raw = content.encode("utf8") if isinstance(content, str) else content
    headers = [("Content-Type", mime + ("; charset=utf-8" if mime.startswith("text/") else "")),
               ("Content-Length", str(len(raw))), ("Cache-Control", "private, no-store"),
               ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
               ("X-Robots-Tag","noindex, nofollow"),
               ("Content-Security-Policy", "default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")]
    start_response(status, headers + extra)
    return [b"" if environ.get("REQUEST_METHOD") == "HEAD" else raw]

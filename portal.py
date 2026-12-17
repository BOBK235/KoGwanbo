"""Authenticated, owner-scoped pages. All write operations are explicit POSTs."""
from datetime import datetime
from html import escape as e
import hmac
import re
import time
from urllib.parse import parse_qsl, quote

import jobs
from limits import Burst, TooMany, WARN, LIMIT
from oauth_login import InvalidLogin
import posting
from storage import read_json
from wiki_api import COMMONS, SOURCE

RATES = Burst()
TITLES = {"waiting": "수집 대기", "collecting": "수집·전사 중", "failed": "수집 실패",
          "ready": "검토 가능", "sending": "게시 중", "partial": "게시 확인 필요",
          "published": "게시 완료", "expired": "보관 만료"}
OCRM = {"auto": "필요한 쪽만 OCR", "off": "PDF 텍스트만", "always": "전체 OCR"}
ROUTE = re.compile(r"/my(?:/([a-f0-9]{16})(?:/(pdf|preview|publish|go|[1-9][0-9]{0,2}(?:\.jpg)?))?)?")
HEAD = ("200 OK", "text/html", None, [])


def csrf(user):
    return f'<input type="hidden" name="csrf" value="{user.csrf}">'


def stamp(epoch):
    return datetime.fromtimestamp(epoch, jobs.KST).strftime("%m월 %d일 %H:%M")


def post_fields(env, auth, user):
    if (env.get("HTTP_ORIGIN", "https://" + auth.host) not in {"https://" + auth.host, "https://" + auth.host + ":443"}
            or env.get("HTTP_SEC_FETCH_SITE", "same-origin") not in ("same-origin", "none")):
        raise InvalidLogin
    length = env.get("CONTENT_LENGTH", "")
    if (env.get("CONTENT_TYPE", "").split(";")[0] != "application/x-www-form-urlencoded"
            or not re.fullmatch(r"[0-9]{1,5}", length) or not 1 <= int(length) <= 8192):
        raise jobs.Invalid("요청 형식 또는 크기가 잘못되었습니다.")
    try:
        raw = env["wsgi.input"].read(int(length))
        if len(raw) != int(length):
            raise ValueError
        pairs = parse_qsl(raw.decode("ascii"), keep_blank_values=True, strict_parsing=True,
                          errors="strict", max_num_fields=10)
        params = dict(pairs)
        if len(pairs) != len(params):
            raise ValueError
    except ValueError:
        raise jobs.Invalid("입력값을 확인하세요.") from None
    token = params.pop("csrf", "")
    if not token.isascii() or not hmac.compare_digest(user.csrf, token):
        raise InvalidLogin
    return params


def home(user, admin):
    state = jobs.snapshot()
    totals = jobs.counts(state, user.uid)
    boxes = []
    for title, events in zip(("수집·전사", "위키 게시"), totals):
        count = len(events)
        alert = "한도 도달" if count >= LIMIT else "한도 경고" if count >= WARN else ""
        boxes.append(f'<div><span>{title} · 최근 24시간</span><strong>{count} / {LIMIT}</strong>'
                     f'<small>{alert or "남은 신청 " + str(LIMIT-count) + "건"}</small></div>')
    mine = [r for r in state["jobs"].values() if r["owner"] == user.uid]
    mine.sort(key=lambda r: r["created"], reverse=True)
    items = []
    for row in mine:
        tag = f'제{e(row["number"])}호 · ' if "number" in row else ""
        items.append(f"""<tr><td><a href="/my/{row['id']}">{row['date']} · {tag}{e(row['volume'])}</a>
        <small>{stamp(row['created'])} 신청</small></td><td>{OCRM[row['ocr']]}</td>
        <td><span class="state">{TITLES[row['state']]}</span></td>
        <td><a href="/my/{row['id']}">열기 →</a></td></tr>""")
    listing = "".join(items) or '<tr><td colspan="4">아직 신청한 관보가 없습니다.</td></tr>'
    today = datetime.now(jobs.KST).date().isoformat()
    legacy = '<a href="/review">운영자 자료 검토</a>' if admin else ""
    worker = jobs.online()
    ready = "수집 신청" if worker else "수집 작업자 연결 대기"
    note = "" if posting.LIVE else '<p class="warning">현재 공개 게시는 중지되었습니다. 원본 다운로드와 미리보기는 가능합니다.</p>'
    return f"""<h1>내 관보 작업함</h1>
    <p>{e(user.username)} 님 · 중앙 사용자 ID {user.uid}　{legacy}</p>
    <section class="metrics personal">{"".join(boxes)}</section>
    <section class="panel"><h2>전자관보에서 가져오기</h2>
    <p>발행일과 권명을 고르면 원본 PDF와 전사 초안을 준비합니다. 준비가 끝난 뒤 24시간 동안 내려받고 검토할 수 있습니다.</p>
    <form action="/my" method="post" class="controls">{csrf(user)}
    <label>발행일<input name="date" type="date" min="2001-01-01" max="{today}" value="{today}" required></label>
    <label>권명<input name="volume" value="정호" maxlength="24" placeholder="별권1권" required></label>
    <label>전사 방식<select name="ocr">{"".join(f'<option value="{k}">{v}</option>' for k,v in OCRM.items())}</select></label>
    <button {"disabled" if not worker else ""}>{ready}</button></form>
    <small>권명은 <a href="https://gwanbo.go.kr/user/search/searchDaily.do" target="_blank" rel="noreferrer">전자관보</a>의 표기와 같게 입력하세요. 예시 권명은 정호, 별권1권입니다.</small>
    </section>{note}<div class="heading"><h2>내 신청 내역 · {len(mine)}건</h2><a href="/my">상태 새로고침</a></div>
    <div class="list"><table><thead><tr><th>관보</th><th>전사 방식</th><th>상태</th><th>상세</th></tr></thead>
    <tbody>{listing}</tbody></table></div><p>신청 이력은 7일 동안 보관합니다. 같은 설정으로 진행 중이거나 준비된 작업은 다시 사용합니다.</p>"""


def links(row):
    return "　".join(f'<a target="_blank" rel="noreferrer" href="{COMMONS if k=="file" else SOURCE}/wiki/{quote(t.replace(" ", "_"))}">{label}</a>'
                     for k,label in (("file","공용 원본"),("index","위키문헌 색인"),("last","마지막 페이지"))
                     if (t := row.get("links",{}).get(k)))


def show(row, user):
    key = row["id"]
    prefix = f"/my/{key}"
    state = row["state"]
    first = f"""<a href="/my">← 내 작업함</a><h1>{row['date']} · {e(row['volume'])}</h1>
    <div class="heading"><span class="state">{TITLES[state]}</span><a href="{prefix}">상태 새로고침</a></div>
    <p>{e(row['message'])}</p><p>{links(row)}</p>"""
    if state == "sending":
        return first + "<p>로그인한 계정으로 게시하고 있습니다. 로그아웃하면 이후 요청은 중단됩니다. 이미 전송한 요청은 취소되지 않습니다.</p>"
    if state in jobs.READY and row["until"] <= time.time():
        return first + "<p>원본과 초안 보관 기한이 지났습니다. 작업함에서 다시 수집하세요.</p>"
    if state not in jobs.READY:
        hint = "잠시 후 새로고침해 주세요." if state in jobs.ACTIVE else "작업함에서 다시 수집할 수 있습니다."
        return first + f"<p>{hint}</p>"
    return first + f"""<section class="panel"><h2>{e(row["commons"])}</h2>
    <p>전체 {row["total"]}쪽 · {row['bytes']/jobs.MIB:.1f} MiB · {stamp(row["until"])}까지 보관</p>
    <div class="actions"><a class="login" href="{prefix}/pdf">원본 PDF 다운로드</a>
    <a class="secondary" href="{prefix}/1">원본과 전사문 대조</a>
    <a href="{e(row["source"])}" rel="noreferrer" target="_blank">전자관보에서 확인 ↗</a></div>
    <p>검토 표시 {row["flagged"]}쪽 · 개인정보 관련 표시 {row["sensitive"]}쪽 · OCR 보류 {row["held"]}쪽</p>
    <small>자동 표시가 없는 쪽도 공개 전에 확인하세요. OCR 오류는 위키문헌에 미교정 상태로 남을 수 있습니다.</small></section>
    <section class="panel"><h2>공개 범위 선택</h2>
    <p>공용에 원본을 새로 올리면 선택한 쪽과 관계없이 <b>PDF 전체가 공개됩니다.</b> 같은 이름과 내용의 파일이 있으면 재사용합니다.</p>
    <form method="post" action="{prefix}/preview" class="settings">{csrf(user)}
    <label>게시 대상<select name="mode" required><option value="">선택하세요</option>
    {"".join(f'<option value="{k}">{v}</option>' for k,v in posting.MODES.items())}</select></label>
    <label>전사할 PDF 쪽 번호<input name="pages" maxlength="2000" placeholder="페이지를 선택한 경우에만 입력 · 예시 1,3-5"></label>
    <label>공용 라이선스 틀 이름<input name="licenses" maxlength="280" placeholder="한국과 미국에서의 공개 근거를 검토한 뒤 입력"></label>
    <small>중괄호 없이 틀 이름만 쉼표로 구분해 최대 3개 입력하세요. 비워 두면 공용의 기존 파일만 사용합니다.
    <a href="https://commons.wikimedia.org/wiki/Commons:Licensing" target="_blank" rel="noreferrer">공용 라이선스 정책</a></small>
    <button>게시 내용 미리보기</button></form></section>"""


def confirmation(row, user, details, nonce):
    key = row["id"]
    sample = ", ".join(map(str,details["seqs"])) or "페이지 생성 없음"
    description = e(details["description"]) if details["tags"] else "공용의 기존 동일 파일만 사용합니다."
    idx = "" if details["mode"] == "file" else f'<details><summary>색인 초안</summary><pre>{e(details["index"])}</pre></details>'
    return f"""<a href="/my/{key}">← 범위 다시 선택</a><h1>공개 전 최종 확인</h1>
    <p>게시 계정 <b>{e(user.username)}</b> · {posting.MODES[details["mode"]]}</p>
    <section class="panel"><h2>{e(row["commons"])}</h2>
    <p class="warning">원본 PDF 전체 {row['total']}쪽 · 개인정보 관련 표시 {row['sensitive']}쪽 · OCR 보류 {row['held']}쪽</p>
    <p>미교정 전사 대상 {len(details['seqs'])}쪽<br>{sample}</p>
    <p><a href="/my/{key}/1" target="_blank" rel="noreferrer">원본 및 전사문 검토 ↗</a></p>
    <h2>공용 파일 설명</h2><pre>{description}</pre>{idx}
    <small>기존 파일과 문서는 덮어쓰지 않습니다. 중간에 실패하면 먼저 공개된 항목은 남습니다.</small></section>
    <form class="panel settings" action="/my/{key}/publish" method="post">{csrf(user)}
    <input type="hidden" name="nonce" value="{nonce}">
    <label><input required type="checkbox" name="rights" value="yes">한국과 미국의 저작권 및 제3자 자료를 확인하고 공개 근거를 검토했습니다.</label>
    <label><input required type="checkbox" name="privacy" value="yes">PDF 전체와 게시 대상 전사문의 개인정보 및 공개 제한을 확인했습니다.</label>
    <label><input required type="checkbox" name="confirm" value="yes">위 범위의 자료가 내 위키미디어 계정으로 공개되는 데 동의합니다.</label>
    <button class="commit" {"disabled" if not posting.LIVE else ""}>{"내 계정으로 공개 게시" if posting.LIVE else "게시 일시 중지"}</button>
    <small>10분 이내에 확인하세요. 새 미리보기를 열면 이전 확인은 만료됩니다.</small></form>"""


class Download:
    def __init__(self, row):
        path = jobs.folder(row).parent / "original.pdf"
        self.length = path.stat().st_size
        if not 0 < self.length == row["bytes"] <= jobs.MAX_PDF:
            raise jobs.Conflict("원본의 크기가 변경되었습니다.")
        self.path = path

    def __iter__(self):
        with self.path.open("rb") as pdf:
            while block := pdf.read(128 * 1024):
                yield block


def route(env, auth, user, shell, detail, render, lock):
    def html(title, body):
        return "200 OK", "text/html", shell(title, body, user), []

    def redirect(location):
        return "303 See Other", "text/plain", "", [("Location", location)]

    match = ROUTE.fullmatch(env["PATH_INFO"])
    if not match:
        raise FileNotFoundError
    key, action = match.groups()
    method = env["REQUEST_METHOD"]
    head = method == "HEAD"
    RATES.take(("view", user.uid), 120)
    if method == "POST":
        RATES.take(("submit", user.uid), 15)
        fields = post_fields(env, auth, user)
        if not key:
            if set(fields) != {"date","volume","ocr"}:
                raise jobs.Invalid("날짜, 권명, 전사 방식을 확인하세요.")
            return redirect("/my/" + jobs.enqueue(user.uid, fields["date"], fields["volume"].strip(), fields["ocr"]))
        row = jobs.owned(user.uid, key)
        if action == "preview":
            return html("공개 전 최종 확인", confirmation(row, user, *posting.preview(auth, user, row, fields)))
        if action == "publish":
            posting.submit(auth, user, row, fields)
            return redirect("/my/" + key)
        raise FileNotFoundError
    if action in ("preview", "publish"):
        return "405 Method Not Allowed", "text/plain", "POST 요청이 필요합니다.", [("Allow", "POST")]
    if not key:
        return HEAD if head else html("내 관보 작업함", home(user, user.uid in auth.admins))
    row = jobs.owned(user.uid, key)
    if not action:
        return HEAD if head else html("관보 작업", show(row, user))
    if row["state"] not in jobs.READY | {"sending"} or row["until"] <= time.time():
        raise FileNotFoundError
    if action == "pdf":
        if not head:
            RATES.take(("pdf", user.uid), 6)
            RATES.take("pdf", 40)
        doc = Download(row)
        filename = f"KoGwanbo-{row['date']}-{key}.pdf"
        return "200 OK", "application/pdf", doc, [("Content-Disposition", f'attachment; filename="{filename}"')]
    if action == "go":
        go = re.fullmatch(r"p=([1-9][0-9]{0,2})", env.get("QUERY_STRING",""))
        if not go or int(go[1]) > row["total"]:
            raise FileNotFoundError
        return redirect(f"/my/{key}/{go[1]}")
    seq = int(action.split(".")[0])
    if seq > row["total"]:
        raise FileNotFoundError
    folder = jobs.folder(row)
    if action.endswith(".jpg"):
        if head:
            return "200 OK", "image/jpeg", None, []
        RATES.take(("img",user.uid), 30)
        if not lock.acquire(blocking=False):
            raise TooMany(2)
        try:
            return "200 OK", "image/jpeg", render(folder, seq), []
        finally:
            lock.release()
    return HEAD if head else ("200 OK", "text/html", detail(row, folder, seq, user, None), [])

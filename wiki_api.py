"""MediaWiki Action API for one requesting user. No cookies or bot fallback."""
from html import escape
import json
import re
import secrets
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from oauth_login import _NoRedirect

COMMONS = "https://commons.wikimedia.org"
SOURCE = "https://ko.wikisource.org"


class WikiError(Exception):
    pass


def multipart(fields, chunk):
    marker = ("kg" + secrets.token_hex(24)).encode()
    parts = []
    for name, value in fields.items():
        parts.append(b"--" + marker + b'\r\nContent-Disposition: form-data; name="' +
                     name.encode("ascii") + b'"\r\n\r\n' + str(value).encode("utf8") + b"\r\n")
    parts.append(b"--" + marker + b'\r\nContent-Disposition: form-data; name="chunk"; filename="part.bin"'
                 b"\r\nContent-Type: application/octet-stream\r\n\r\n" + chunk +
                 b"\r\n--" + marker + b"--\r\n")
    return b"".join(parts), "multipart/form-data; boundary=" + marker.decode()


class Wiki:
    def __init__(self, origin, username, credential, agent):
        if origin not in {COMMONS, SOURCE}:
            raise ValueError
        self.origin = origin
        self.username = username
        self.credential = credential
        self.agent = agent
        self.opener = build_opener(_NoRedirect())
        self.csrf = ""
        self.last = 0

    def call(self, action="query", *, chunk=None, **params):
        fields = dict(action=action, format="json", formatversion=2, maxlag=5,
                      assertuser=self.username, **params)
        fields["assert"] = "user"
        url = self.origin + "/w/api.php"
        data = None
        headers = {"User-Agent": self.agent, "Accept": "application/json"}
        if action == "query":
            url += "?" + urlencode(fields)
        else:
            if not self.csrf:
                raise WikiError("위키 편집 인증이 만료됐습니다.")
            fields["token"] = self.csrf
            if chunk is None:
                data = urlencode(fields).encode("ascii")
            else:
                data, headers["Content-Type"] = multipart(fields, chunk)
        interval = 0.6 if action == "query" else 2
        time.sleep(max(0, self.last + interval - time.monotonic()))
        headers["Authorization"] = "Bearer " + self.credential()
        try:
            with self.opener.open(Request(url, data=data, headers=headers), timeout=30) as result:
                if result.status != 200:
                    raise WikiError("위키 응답을 확인할 수 없습니다.")
                raw = result.read(2_097_153)
            if len(raw) > 2_097_152:
                raise WikiError("위키 응답이 너무 큽니다.")
            reply = json.loads(raw)
            self.last = time.monotonic()
        except HTTPError as ex:
            raise WikiError(f"위키 요청 실패 (HTTP {ex.code}). 권한과 기존 게시 결과를 확인하세요.") from None
        if "error" in reply:
            code = str(reply["error"].get("code", "unknown"))
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", code):
                code = "unknown"
            raise WikiError(f"위키에서 요청을 거부했습니다 ({code}). 계정 권한과 기존 게시 결과를 확인하세요.")
        return reply[action]

    def login(self, needs):
        info = self.call(meta="userinfo|tokens", uiprop="rights|blockinfo", type="csrf")
        user = info["userinfo"]
        if user.get("name") != self.username or "anon" in user or "blockid" in user:
            raise WikiError("위키의 로그인 계정이나 차단 상태를 확인하세요.")
        if not set(needs).issubset(user["rights"]):
            raise WikiError("위키 계정 또는 OAuth 앱에 필요한 권한이 없습니다.")
        self.csrf = info["tokens"]["csrftoken"]
        if not self.csrf or self.csrf == '+\\':
            raise WikiError("위키 인증을 갱신하세요.")

    def info(self, title, image=False):
        extra = {"prop": "imageinfo", "iiprop": "sha1"} if image else {"prop": "info"}
        page, = self.call(titles=title, **extra)["pages"]
        if "invalid" in page or "redirect" in page:
            raise WikiError("위키 문서명 또는 넘겨주기를 확인하세요.")
        return page

    def file_hash(self, name):
        page = self.info("File:" + name, True)
        if page.get("imageinfo"):
            return page["imageinfo"][0]["sha1"]
        if "missing" not in page:
            raise WikiError("기존 파일 정보를 확인할 수 없습니다.")
        return None

    def upload(self, path, name, description):
        length = path.stat().st_size
        filekey = ""
        with path.open("rb") as stream:
            while stream.tell() < length:
                offset = stream.tell()
                part = stream.read(4 * 1024**2)
                if not part:
                    raise WikiError("원본을 끝까지 읽지 못했습니다.")
                extra = {"filekey": filekey} if offset else {}
                upload = self.call("upload", filename=name, stash=1, filesize=length, offset=offset,
                                   chunk=part, **extra)
                if upload.get("warnings") or upload.get("result") not in {"Continue", "Success"}:
                    raise WikiError("공용에서 전송을 보류했습니다. 중복 파일이나 업로드 경고를 확인하세요.")
                if int(upload.get("offset", stream.tell())) != stream.tell() or not upload.get("filekey"):
                    raise WikiError("공용이 받은 파일 조각을 확인하지 못했습니다.")
                filekey = upload["filekey"]
        reply = self.call("upload", filename=name, filekey=filekey, text=description,
                          comment="대한민국 관보 원본 PDF 등록 · KoGwanbo")
        if reply.get("result") != "Success" or reply.get("warnings"):
            raise WikiError("공용 업로드 경고 또는 실패입니다. 덮어쓰지 않고 중단했습니다.")

    def create(self, title, text, model, summary):
        result = self.call("edit", title=title, text=text, contentmodel=model,
                           contentformat="text/x-wiki", createonly=1, summary=summary,
                           watchlist="nochange")
        if result.get("result") != "Success":
            raise WikiError("문서 생성 결과를 확인하세요.")


def page_text(row, username):
    return ('<noinclude><pagequality level="1" user="' + escape(username, quote=True)
            + '" /><div class="pagetext">\n' + row["header"] + '\n\n</noinclude>'
            + row["body"] + '<noinclude>\n' + row["footer"] + '\n</div></noinclude>')


def send(plan, username, credential, agent, report):
    m, pdf = plan["manifest"], plan["pdf"]
    name, expected = m["commons"], m["sha1"]
    commons = Wiki(COMMONS, username, credential, agent)
    source = Wiki(SOURCE, username, credential, agent)
    commons.login([])
    current = commons.file_hash(name)
    if current and current != expected:
        raise WikiError("공용에 다른 내용의 동명 파일이 있습니다. 덮어쓰지 않았습니다.")
    if not current:
        if commons.call(list="allimages", aisha1=expected, ailimit=1)["allimages"]:
            raise WikiError("다른 이름의 동일한 PDF가 이미 공용에 있습니다.")
        if not plan["tags"]:
            raise WikiError("공용에서 같은 이름과 내용의 파일을 찾을 수 없습니다. 라이선스를 검토하세요.")
        for tag in plan["tags"]:
            if "missing" in commons.call(titles="Template:" + tag)["pages"][0]:
                raise WikiError("공용에 없는 라이선스 틀입니다.")
        commons.login(["upload"])
    index = plan["mode"] != "file"
    if index:
        source.login(["edit", "createpage"])
        idx = source.info(m["index"])
        if idx["ns"] <= 0 or ("missing" not in idx and
                              (not current or idx.get("contentmodel") != "proofread-index")):
            raise WikiError("기존 색인 또는 이름공간을 확인하세요.")
        if plan["rows"]:
            sample = source.info("페이지:" + name + "/" + str(plan["rows"][0]["seq"]))
            if sample["ns"] <= 0 or sample["ns"] == idx["ns"]:
                raise WikiError("페이지 이름공간을 확인하세요.")
    if not current:
        report("공용에 PDF 전송 중")
        commons.upload(pdf, name, plan["description"])
    if commons.file_hash(name) != expected:
        raise WikiError("공용 파일 확인을 마치지 못했습니다. 실제 업로드 여부를 확인하세요.")
    links = {"file": "File:" + name}
    if not index:
        return links, "공용에서 원본 PDF를 확인했습니다."
    report("위키문헌에서 공용 파일 확인 중")
    if source.file_hash(name) != expected:
        raise WikiError("위키문헌에서 동일한 원본을 확인하지 못했습니다. 공용 반영 후 다시 시도하세요.")
    if "missing" in idx:
        source.create(m["index"], plan["index"], "proofread-index", "대한민국 관보 교정용 색인 생성 · KoGwanbo")
    links["index"] = m["index"]
    added = kept = 0
    for row in plan["rows"]:
        title = f"페이지:{name}/{row['seq']}"
        report(f"위키문헌 {row['seq']}쪽 처리 중 · 생성 {added} · 기존 {kept}")
        if "missing" not in source.info(title):
            kept += 1
        else:
            source.create(title, page_text(row, username), "proofread-page",
                          "대한민국 관보 전사 초안 생성 (미교정) · KoGwanbo")
            added += 1
        links["last"] = title
    return links, f"공용 원본과 색인 확인 · 새 페이지 {added}쪽 · 기존 문서 유지 {kept}쪽"

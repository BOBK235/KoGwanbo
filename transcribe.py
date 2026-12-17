"""쪽별 전사 후보 생성. 원본, PDF 추출문, OCR 결과를 분리해 보존한다."""
from collections import defaultdict
from pathlib import Path
import re
import json
import shutil
import subprocess
import tempfile
import unicodedata

import pdfplumber

PRIVATE = re.compile(r"[\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]")
BAD = re.compile(r"\ufffd|\(cid:\d+\)|\x00")
PERSONAL = re.compile(
    r"주민등록번호|외국인등록번호|국적(?:상실|취득|회복)|귀화|재산등록|병역사항|형사보상|"
    r"공시송달|생년월일|등록기준지|(?<!\d)\d{6}\s*[-–]\s*[1-8]\d{6}(?!\d)"
)


def wiki_literal(text):
    """인용·틀·링크·표·서명 등이 원문에서 자동 실행되지 않게 한다."""
    table = str.maketrans({c: f"&#{ord(c)};" for c in "&<>{}[]|~'_"})
    lines = []
    for line in text.splitlines():
        line = line.strip().translate(table)
        if line and (line[0] in "#*:;=!" or line.startswith("----")):
            line = f"&#{ord(line[0])};" + line[1:]
        lines.append(line)
    return "\n".join(lines)


def ocr_text(page, lang, psm):
    program = shutil.which("tesseract")
    if not program:
        return "", "Tesseract 미설치"
    if page.width * page.height * (300 / 72) ** 2 > 35_000_000:
        return "", "대형 페이지 별도 처리 필요"
    with tempfile.TemporaryDirectory() as folder:
        img = Path(folder) / "page.png"
        page.to_image(resolution=300, antialias=True).original.convert("L").save(img)
        try:
            result = subprocess.run(
                [program, str(img), "stdout", "-l", lang, "--psm", str(psm), "--dpi", "300"],
                capture_output=True, timeout=150, check=False,
            )
        except subprocess.TimeoutExpired:
            return "", "OCR 시간 초과"
        if result.returncode:
            return "", "OCR 실패, 설치한 언어 팩 확인"
        return result.stdout.decode("utf-8", "replace").strip(), ""


def split_margins(text, meta, seq):
    # 검증 가능한 근대 가로쓰기 양식만 분리. 본문에 섞인 숫자는 지우지 않는다.
    lines = text.strip().splitlines()
    head = foot = ""
    if lines and re.sub(r"\s+", "", lines[0]) == f"제{meta['number']}호관보{meta['date']}":
        head = lines.pop(0)
        if lines and lines[-1].strip() == str(seq):
            foot = lines.pop()
    return head, "\n".join(lines).strip(), foot


def one_page(page, meta, seq, options):
    raw = page.extract_text(x_tolerance=1.5, y_tolerance=2.5) or ""
    head, body, foot = split_margins(raw, meta, seq)
    notes = []
    n = len(re.sub(r"\s", "", body))
    area = max(1, page.width * page.height)
    large = any(abs(im["width"] * im["height"]) > 0.35 * area for im in page.images)
    if large:
        notes.append("큰 그림 또는 스캔")
    elif page.images:
        notes.append("삽도·관인 확인")
    if len(page.lines) + len(page.rects) >= 12:
        notes.append("표·서식 가능성")
    if PRIVATE.search(raw):
        notes.append("사용자 정의 글자 확인")
    if n < 40:
        notes.append("짧은 본문")
    if BAD.search(raw):
        notes.append("깨진 문자")
    uncertain = n < 40 or bool(BAD.search(raw)) or len(PRIVATE.findall(body)) > max(3, n * .02)
    needs_ocr = uncertain or large
    engine, ocr = "pdf", ""
    if options.ocr == "always" or (needs_ocr and options.ocr == "auto"):
        ocr, error = ocr_text(page, options.lang, options.psm)
        if error or not ocr:
            notes.append(error or "OCR 결과 없음")
        else:
            notes.append("OCR 대조 필요")
            if uncertain or options.ocr == "always":
                head, body, foot = split_margins(ocr, meta, seq)
                engine = "ocr"
    if (needs_ocr or options.ocr == "always") and not ocr:
        notes.append("OCR 보류")
    if PERSONAL.search(raw + "\n" + ocr):
        notes.append("개인정보 검토")
    if not body or BAD.search(body):
        notes.append("본문 재확인")
    return {
        "seq": seq, "quality": 1, "method": engine, "flags": notes,
        "header": wiki_literal(head), "body": wiki_literal(body), "footer": wiki_literal(foot),
        "pdf_text": raw, "ocr_text": ocr,
    }


def key(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", text))


def parse_toc(rows, web_toc):
    """PDF 목차의 인쇄 쪽수 후보와 웹 제목을 대조. 동명·누락 시 추측하지 않는다."""
    by_title = defaultdict(list)
    for item in web_toc:
        by_title[key(item["title"])].append(item)
    result = []
    for row in rows:
        hits = []
        for chunk in re.split(r"(?m)^\s*○\s*", row["pdf_text"])[1:]:
            m = re.search(r"[·.]{2,}\s*(\d+)\s*$", chunk, re.M)
            if not m:
                continue
            title = " ".join(chunk[:m.start()].split())
            matches = by_title[key(title)]
            hits.append({
                "title": title, "toc_pdf_page": row["seq"], "printed_start_candidate": int(m[1]),
                "toc_id": matches[0]["toc_id"] if len(matches) == 1 else None,
                "web_title_matches": len(matches)
            })
        if not hits:
            break
        result.extend(hits)
    counts = defaultdict(int)
    for item in result:
        counts[key(item["title"])] += 1
    for item in result:
        if counts[key(item["title"])] > 1:
            item["toc_id"] = None
    return result


def run_pdf(path, meta, options, out, save_json):
    with pdfplumber.open(path) as doc:
        total = len(doc.pages)
        if not total:
            raise ValueError("비어 있는 PDF입니다.")
        if total > getattr(options, "max_pages", total):
            raise ValueError("처리할 수 있는 PDF 쪽수를 초과했습니다.")
        pages = out / "pages"
        pages.mkdir(exist_ok=True)
        rows = []
        for seq, page in enumerate(doc.pages[:options.limit], 1):
            try:
                target = pages / f"{seq:04d}.json"
                if getattr(options, "run_id", None) and target.is_file():
                    row = json.loads(target.read_text(encoding="utf-8"))
                    if row["seq"] != seq:
                        raise ValueError("중간 결과의 PDF 순번이 다릅니다.")
                else:
                    row = one_page(page, meta, seq, options)
                    if getattr(options, "max_pages", None):
                        size = len(json.dumps(row, ensure_ascii=False).encode("utf-8"))
                        options.output_size = getattr(options, "output_size", 0) + size
                        if size > 512 * 1024 or options.output_size > 12 * 1024**2:
                            raise ValueError("전사문 용량 한도를 초과했습니다.")
                    save_json(target, row)
                rows.append(row)
            finally:
                page.close()
            if seq % 50 == 0:
                print(f"  {seq}/{total}쪽", flush=True)
        return total, rows

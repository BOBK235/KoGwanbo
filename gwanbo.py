"""KoGwanbo 0.2.0 — 전자관보를 위키문헌 검토용 초안으로 변환."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile

from transcribe import run_pdf, parse_toc

DAILY = "https://gwanbo.go.kr/user/search/searchDaily.do"
COPYRIGHT = "https://gwanbo.go.kr/user/info/copyright.do"
KST = timezone(timedelta(hours=9))


def save_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=".write-", delete=False) as stream:
        tmp = Path(stream.name)
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    os.replace(tmp, path)


def digest(path, algorithm):
    with path.open("rb") as f:
        return hashlib.file_digest(f, algorithm).hexdigest()


def wiki_drafts(out, meta, total):
    label = meta["volume"]
    issue = f"제{meta['number']}호"
    suffix = "" if label == "정호" else f"/{label}"
    title = f"관보 (대한민국)/{issue}{suffix}"
    filename = f"대한민국 관보 {issue} {label} ({meta['date']}).pdf"
    meta.update(commons=filename, index="색인:" + filename, main=title)
    source = meta["source"] or "출처 URL 확인 필요"
    if source.startswith("https://"):
        source = f"[{source} 원문]"
    commons = (
        "=={{int:filedesc}}==\n{{Information\n"
        f"|description={{{{ko|1=대한민국 관보 {issue} ({label})}}}}\n"
        f"|date={meta['date']}\n|source={source}"
        + (f" · [{COPYRIGHT} 전자관보 저작권 정책]" if meta.get("source","").startswith("https://gwanbo.go.kr/") else "")
        + "\n|author=대한민국 정부\n}}\n"
        "=={{int:license-header}}==\n<!-- 한국 및 미국 저작권 검토 후 근거 기입 -->\n"
        "[[Category:Official Gazettes of South Korea]]\n"
    )
    index = (
        "{{:MediaWiki:Proofreadpage_index_template\n"
        "|종류=journal\n|제목=[[관보 (대한민국)|대한민국 관보]]\n|언어=ko\n"
        f"|권=[[{title}|{issue} {label}]]\n|연도={meta['date'][:4]}\n"
        "|출처=pdf\n|그림=1\n|진행 상황=C\n|쪽별 색인=<pagelist />\n}}\n"
    )
    main = f'<pages index="{filename}" from="1" to="{total}" header="1" />\n'
    for name, text in (("commons", commons), ("index", index), ("main", main)):
        (out / f"{name}.wiki").write_text(text, encoding="utf-8")


def prepare(path, meta, options):
    with path.open("rb") as f:
        if b"%PDF-" not in f.read(1024):
            raise ValueError("PDF 원본이 아닙니다. 다운로드 응답을 확인하세요.")
    if not re.fullmatch(r"\d{1,7}(?:-\d+)?", meta["number"]):
        raise ValueError("호수는 숫자 또는 숫자-숫자 형식이어야 합니다.")
    if not re.fullmatch(r"[가-힣0-9-]{1,24}", meta["volume"]):
        raise ValueError("권명은 한글·숫자·붙임표로 표기하세요.")
    if meta["source"] and not re.fullmatch(r"https://[^\s<>\[\]{}|]+", meta["source"]):
        raise ValueError("세션 정보가 없는 공개 HTTPS 원문 URL이 필요합니다.")
    sha256 = digest(path, "sha256")
    ident = f"{meta['date']}-{meta['number']}-{meta['volume']}-{sha256[:12]}"
    base = options.out / ident
    base.mkdir(parents=True, exist_ok=True)
    original = base / "original.pdf"
    if original.exists():
        if digest(original, "sha256") != sha256:
            raise ValueError("저장된 원본과 해시가 일치하지 않습니다.")
    else:
        with path.open("rb") as src, tempfile.NamedTemporaryFile(dir=base, delete=False) as dest:
            shutil.copyfileobj(src, dest)
        os.replace(dest.name, original)
    # Toolforge는 동일 설정으로 중단된 작업을 재개한다. 로컬 단독 실행은 새 폴더를 쓴다.
    run_id = getattr(options, "run_id", None)
    if run_id:
        out = base / ("draft-" + run_id)
        out.mkdir(exist_ok=True)
        if (out / "manifest.json").exists():
            return out
    else:
        out = Path(tempfile.mkdtemp(dir=base, prefix="draft-"))
    print(f"작업 폴더 {out}", flush=True)
    meta.update(sha256=sha256, sha1=digest(original, "sha1"), trial=options.limit is not None,
                created=datetime.now(KST).isoformat(), ocr=options.ocr, lang=options.lang, psm=options.psm)
    save_json(out / "source.json", meta)
    total, rows = run_pdf(original, meta, options, out, save_json)
    toc = parse_toc(rows, meta.get("web_toc", []))
    save_json(out / "toc.json", toc)
    summary = {
        "total": total, "processed": len(rows),
        "method": dict(Counter(row["method"] for row in rows)),
        "flags": dict(Counter(flag for row in rows for flag in row["flags"])),
        "flagged_pages": [r["seq"] for r in rows if r["flags"]],
        "toc_candidates": len(toc), "web_toc_count": len(meta.get("web_toc", [])),
        "matched_toc_count": sum(t["toc_id"] is not None for t in toc)
    }
    review = "PDF쪽\t방식\t본문문자수\t검토항목\n" + "".join(
        f"{row['seq']}\t{row['method']}\t{len(row['body'])}\t{', '.join(row['flags'])}\n"
        for row in rows
    )
    (out / "review.tsv").write_text(review, encoding="utf-8-sig")
    wiki_drafts(out, meta, total)
    save_json(out / "manifest.json", {**meta, **summary})
    print(json.dumps({k:v for k,v in summary.items() if k != "flagged_pages"}, ensure_ascii=False))
    print("공개 편집 없이 초안만 저장했습니다.")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="cmd", required=True)
    daily = cmd.add_parser("daily", help="전자관보 일자별 페이지에서 권별 PDF 수집")
    daily.add_argument("date", type=date.fromisoformat, nargs="?", default=datetime.now(KST).date())
    daily.add_argument("--volume", help="예: 정호 또는 별권1권. 생략하면 개별 권을 모두 선택")
    daily.add_argument("--headed", action="store_true", help="브라우저 표시")
    local = cmd.add_parser("local", help="이미 내려받은 PDF로 실행")
    local.add_argument("file", type=Path)
    local.add_argument("--date", type=date.fromisoformat, required=True)
    local.add_argument("--number", required=True)
    local.add_argument("--volume", default="정호")
    local.add_argument("--source", default="", help="영구적으로 접근할 수 있는 공개 원문 URL")
    for sub in (daily, local):
        sub.add_argument("--out", type=Path, default=Path("work"))
        sub.add_argument("--ocr", choices=("auto", "off", "always"), default="auto")
        sub.add_argument("--lang", default="kor+eng")
        sub.add_argument("--psm", choices=range(3, 14), type=int, default=3)
        sub.add_argument("--limit", type=int, help="처음 N쪽만 연습용으로 처리")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit은 1 이상이어야 합니다.")
    if args.cmd == "daily":
        from collect import fetch
        if args.date.year < 2001:
            parser.error("2001년 이전 관보는 고급검색·국가기록원에서 원본을 받아 local을 사용하세요.")
        with tempfile.TemporaryDirectory() as tmp:
            files = fetch(DAILY, args, Path(tmp))
            for path, meta in files:
                prepare(path, meta, args)
    else:
        prepare(args.file, {"date": args.date.isoformat(), "number": args.number,
                            "volume": args.volume, "source": args.source}, args)


if __name__ == "__main__":
    main()

"""별도 실행하는 게시 예제. 기본 동작은 오프라인 계획 출력. 일반 이름공간 편집 없음."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re

from gwanbo import digest


def read(path):
    return path.read_text(encoding="utf-8-sig")


def plan(folder, selection):
    m = json.loads(read(folder / "manifest.json"))
    pdf = folder.parent / "original.pdf"
    if digest(pdf, "sha256") != m["sha256"] or digest(pdf, "sha1") != m["sha1"]:
        raise ValueError("원본 해시 불일치")
    if m["processed"] != m["total"] or m.get("trial"):
        raise ValueError("일부 쪽만 처리한 연습용 초안입니다.")
    name = m["commons"]
    if not re.fullmatch(r"[\w ,().-]+\.pdf", name, re.I) or m["index"] != "색인:" + name:
        raise ValueError("공용 파일명과 색인 제목을 확인하세요.")
    if not m["volume"]:
        raise ValueError("권명 누락")
    selected = set()
    if selection:
        for part in selection.split(","):
            match = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
            if not match:
                raise ValueError("쪽 선택 예시 4,6-8")
            start, stop = int(match[1]), int(match[2] or match[1])
            if not 1 <= start <= stop <= m["total"]:
                raise ValueError("PDF 쪽 범위가 올바르지 않습니다.")
            selected.update(range(start, stop + 1))
    pages = []
    for i in sorted(selected):
        row = json.loads(read(folder / "pages" / f"{i:04d}.json"))
        if row["seq"] != i or row["quality"] != 1 or not row["body"].strip():
            raise ValueError(f"{i}쪽의 순서·상태·본문을 확인하세요.")
        print(f"{i}쪽 후보", row["method"], ", ".join(row["flags"]) or "자동 표시 없음")
        pages.append(row)
    description = read(folder / "commons.wiki")
    index = read(folder / "index.wiki")
    data = json.dumps([m, description, index, pages], ensure_ascii=False, sort_keys=True)
    token = hashlib.sha256(data.encode()).hexdigest()[:16]
    return m, pdf, description, index, pages, token


def publish(job, write):
    import pywikibot as pwb
    from pywikibot.proofreadpage import ProofreadPage

    m, pdf, description, indextext, rows, _ = job
    name = m["commons"]
    commons = pwb.Site("commons", "commons")
    source = pwb.Site("ko", "wikisource")
    commons.login()
    source.login()
    if not commons.logged_in() or not source.logged_in():
        raise RuntimeError("양쪽 사이트의 로그인 상태를 확인하세요.")
    target = pwb.FilePage(commons, "File:" + name)
    duplicates = [f.title(with_ns=False) for f in commons.allimages(sha1=m["sha1"], total=3)]
    found = target.exists()
    if found and target.latest_file_info.sha1 != m["sha1"]:
        raise RuntimeError("공용 동명 파일의 내용이 다릅니다. 덮어쓰지 않습니다.")
    if not found and duplicates:
        raise RuntimeError(f"다른 이름의 동일 파일이 있습니다. 기존 파일명을 재사용하세요. {duplicates}")
    # IndexPage 생성자는 기존 색인의 쪽 목록도 요청하므로 새 색인은 일반 Page로 만든다.
    idx = pwb.Page(source, m["index"])
    if idx.namespace() != source.proofread_index_ns:
        raise ValueError("위키문헌 색인 이름공간 확인 필요")
    exists = idx.exists()
    if exists and not found:
        raise RuntimeError("색인이 이미 있고 대응하는 공용 파일이 없습니다. 출처 연결을 확인하세요.")
    if exists and idx.isRedirectPage():
        raise RuntimeError("기존 색인이 넘겨주기입니다. 파일명을 확인하세요.")
    print("공용", "기존 파일 사용" if found else "신규", name)
    print("색인", "기존 내용 보존" if exists else "신규", m["index"])
    if not exists:
        idx.text = indextext
        if not (indextext.startswith("{{:MediaWiki:Proofreadpage_index_template\n")
                and indextext.strip().endswith("}}") and "|쪽별 색인=" in indextext):
            raise ValueError("색인 틀 확인 필요")
    if not write:
        for row in rows:
            title = f"페이지:{name}/{row['seq']}"
            print("건너뜀" if pwb.Page(source, title).exists() else "새로 만들 예정", title)
        return
    if not found:
        if not m["source"] or "한국 및 미국 저작권 검토 후" in description:
            raise ValueError("출처와 한국·미국에서의 권리 근거를 공용 설명에 먼저 기재하세요.")
        if not re.search(r"(?i)\{\{\s*(PD-|Cc-|KOGL|CC0)", description):
            raise ValueError("검토한 공용 라이선스 틀이 필요합니다. 틀의 적합성은 사람이 확인합니다.")
        ok = commons.upload(target, source_filename=str(pdf.resolve()), text=description,
                            summary="대한민국 관보 원본 PDF 등록", chunk_size=4*1024**2,
                            ignore_warnings=False)
        if not ok:
            raise RuntimeError("공용 업로드를 마치지 못했습니다.")
    remote = pwb.FilePage(commons, "File:" + name)
    if not remote.exists() or remote.latest_file_info.sha1 != m["sha1"]:
        raise RuntimeError("공용 업로드 검증 실패. 재확인 전에는 위키문헌에 쓰지 않습니다.")
    linked = pwb.FilePage(source, "File:" + name)
    if linked.latest_file_info.sha1 != m["sha1"]:
        raise RuntimeError("위키문헌에서 참조하는 PDF가 다릅니다.")
    if not exists:
        idx.save(summary="대한민국 관보 교정용 색인 생성", createonly=True, minor=False,
                 contentmodel="proofread-index", contentformat="text/x-wiki")
    for row in rows:
        title = f"페이지:{name}/{row['seq']}"
        page = ProofreadPage(source, title)
        if page.exists():
            print("기존 문서 보존", title)
            continue
        page.text = ""
        page.header, page.body, page.footer = row["header"], row["body"], row["footer"]
        page.not_proofread()
        method = "OCR" if row["method"] == "ocr" else "PDF 좌표 기반"
        page.save(summary=f"대한민국 관보 {method} 전사 초안 생성", createonly=True, minor=False)
        print("생성", title)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--pages", default="", help="공개 검토를 마친 PDF 쪽 번호. 예: 4,6-8")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="온라인에서 기존 파일과 쪽 조회")
    mode.add_argument("--apply-reviewed", metavar="확인값", help="검토 후 실제로 공개 게시")
    args = p.parse_args()
    job = plan(args.folder, args.pages)
    m, _, _, _, pages, token = job
    print(m["commons"], m["index"], f"선택한 페이지 {len(pages)}개")
    print("확인값", token)
    if args.apply_reviewed is not None:
        if args.apply_reviewed != token:
            raise ValueError("확인값 불일치. 현재 초안을 다시 검토하세요.")
        publish(job, True)
    elif args.check:
        publish(job, False)
    else:
        print("오프라인 계획입니다. 실제 실행 시 쪽을 생략해도 PDF 전체와 색인은 공개됩니다.")


if __name__ == "__main__":
    if os.getenv("TOOL_DATA_DIR") or os.getenv("TOOL_TOOLFORGE_API_URL"):
        raise SystemExit("Toolforge에서는 kg plan, kg check, kg publish를 사용하세요.")
    main()

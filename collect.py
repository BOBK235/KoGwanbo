"""전자관보 일자별 조회 화면 전용. 선택한 날짜와 권을 다시 검증한다."""
import os
import re
from urllib.parse import urlsplit, parse_qs

from playwright.sync_api import sync_playwright, expect


class NoIssue(Exception):
    """The site explicitly says no issue was published."""


def get_meta(page, day, label):
    head = page.locator("#ofcttTitleInfo")
    selected = head.locator("a.on")
    expect(selected).to_have_text(label)
    expect(head.locator(".date")).to_have_text(day)
    issue = re.fullmatch(r"제\s*([0-9,-]+)\s*호", head.locator("h2").inner_text().strip())
    if not issue:
        raise ValueError("호수 형식 확인 필요")
    number = issue[1].replace(",", "")
    link = page.get_by_role("link", name="전체 다운로드", exact=True)
    expect(link).to_be_visible()
    target = re.search(r"(I[0-9]{8,})", link.get_attribute("href") or "")
    if not target:
        raise ValueError("권별 다운로드 식별자를 확인할 수 없습니다.")
    cid = target[1]
    entries = page.locator("#daily_contents_list .table_contents_list").evaluate_all(
        """groups => groups.flatMap(g => Array.from(g.querySelectorAll('li a'), a =>
        ({category:g.querySelector('h4').innerText.trim(), title:a.innerText.trim(),
          href:a.getAttribute('href')})))"""
    )
    count = re.search(r"총\s*([\d,]+)\s*건", page.locator("#daily_category_list h2").inner_text())
    if not entries or not count or len(entries) != int(count[1].replace(",", "")):
        raise ValueError("선택된 권의 목차가 불완전합니다.")
    toc = []
    for item in entries:
        query = parse_qs(urlsplit(item.pop("href") or "").query)
        if query.get("contentId") != [cid] or len(query.get("tocId", [])) != 1:
            raise ValueError("목차와 전체 PDF의 권별 식별자가 서로 다릅니다.")
        toc.append({**item, "toc_id":query["tocId"][0]})
    if len({entry["toc_id"] for entry in toc}) != len(toc):
        raise ValueError("목차 식별자가 중복됩니다.")
    return {"number":number, "volume":label[3:-1], "content_id":cid, "web_toc":toc,
            "source":"https://gwanbo.go.kr/ezpdf/customLayout.jsp?contentId=" + cid}


def fetch(url, args, folder):
    d = args.date
    when = re.compile(rf"^{d.year}\.\s*0?{d.month}\.\s*0?{d.day}\.?(?:\s*[월화수목금토일])?$")
    results = []
    with sync_playwright() as pw:
        launch = {"headless": not args.headed}
        if os.environ.get("TOOL_DATA_DIR"):
            launch["env"] = {k: v for k, v in os.environ.items() if not k.startswith(("TOOL_", "KG_", "MW_OAUTH_"))}
        browser = pw.chromium.launch(**launch)
        try:
            page = browser.new_page(accept_downloads=True, locale="ko-KR", timezone_id="Asia/Seoul",
                                    service_workers="block" if getattr(args, "restricted", False) else "allow")
            if getattr(args, "restricted", False):
                def allow_official(route):
                    uri = urlsplit(route.request.url)
                    if uri.scheme == "https" and uri.netloc in {"gwanbo.go.kr", "www.gwanbo.go.kr"}:
                        route.continue_()
                    else:
                        route.abort()
                page.context.route("**/*", allow_official)
            notices = []
            def observe(dialog):
                notices.append(dialog.message)
                dialog.dismiss()
            page.on("dialog", observe)
            page.set_default_timeout(30000)
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            head = page.locator("#ofcttTitleInfo")
            field = page.locator("#datapicker_searchdate")
            expect(field).to_be_visible(timeout=30000)
            want = d.strftime("%Y.%m.%d.")
            if field.input_value() != want:
                field.fill(want)
                page.get_by_role("button", name="검색", exact=True).click()
            try:
                expect(head.locator(".date")).to_have_text(when, timeout=30000)
                expect(head.locator("a:not(#totOfcttTab)").first).to_be_visible(timeout=15000)
            except AssertionError:
                visible = page.locator("body").inner_text()
                if re.search(r"발행된\s*관보가\s*없|관보가\s*발행되지|관보\s*미발행|휴간일", " ".join(notices) + visible):
                    raise NoIssue(d.isoformat()) from None
                raise RuntimeError("발행일 또는 권 선택 실패. 휴간 여부와 조회 화면을 확인하세요.") from None
            # 합산 탭에서 내려받으면 정호만 올 수 있다. 반드시 각 권을 선택한다.
            tabs = head.locator("a:not(#totOfcttTab)")
            expect(tabs.first).to_be_visible(timeout=20000)
            labels = [s.strip() for s in tabs.all_inner_texts()]
            if any(not re.fullmatch(r"관보\([가-힣0-9-]+\)", s) for s in labels):
                raise ValueError(f"확인이 필요한 권명입니다. {labels}")
            if args.volume:
                labels = [s for s in labels if s[3:-1] == args.volume]
            if not labels:
                raise ValueError("요청한 날짜·권에 해당하는 관보가 없습니다.")
            if getattr(args, "restricted", False) and len(labels) != 1:
                raise ValueError("한 번에 한 권만 받을 수 있습니다.")
            seen = set()
            for i, label in enumerate(labels):
                tab = head.get_by_role("link", name=label, exact=True)
                if "on" not in (tab.get_attribute("class") or "").split():
                    tab.click()
                expect(head.locator("a.on")).to_have_text(label, timeout=20000)
                # 제목 탭 변경 후 비동기로 채워지는 목차와 다운로드 링크의 일치를 기다린다.
                page.wait_for_function(
                    """label => {
                    const sel = document.querySelector('#ofcttTitleInfo a.on');
                    const links = Array.from(document.querySelectorAll('#daily_data_list a'));
                    const full = links.find(a => a.innerText.trim() === '전체 다운로드');
                    const viewer = links.find(a => a.innerText.trim() === '전체보기');
                    const cid = full?.getAttribute('href')?.match(/I[0-9]{8,}/)?.[0];
                    const items = document.querySelectorAll('#daily_contents_list li a');
                    return sel?.innerText.trim() === label && cid &&
                        viewer?.getAttribute('href')?.includes(label) && items.length > 0 &&
                        Array.from(items).every(a => new URL(a.href).searchParams.get('contentId') === cid);
                    }""", arg=label, timeout=30000)
                meta = get_meta(page, when, label)
                meta["date"] = d.isoformat()
                cid = meta["content_id"]
                if cid in seen:
                    raise ValueError("동일한 PDF를 여러 권에 연결할 수 없습니다.")
                seen.add(cid)
                if getattr(args, "skip_known", None) and args.skip_known(meta):
                    continue
                with page.expect_download(timeout=120000) as event:
                    page.get_by_role("link", name="전체 다운로드", exact=True).click()
                download = event.value
                if getattr(args, "restricted", False):
                    uri = urlsplit(download.url)
                    if uri.scheme != "https" or uri.netloc not in {"gwanbo.go.kr", "www.gwanbo.go.kr"}:
                        download.cancel()
                        raise ValueError("공식 PDF 다운로드 주소가 아닙니다.")
                path = folder / f"issue-{i}.pdf"
                download.save_as(path)
                meta["download_name"] = download.suggested_filename
                normalized = re.sub(r"[,\s]", "", download.suggested_filename)
                if f"제{meta['number']}호" not in normalized:
                    raise ValueError("호수와 다운로드 파일명이 맞지 않습니다. 원본을 확인하세요.")
                if "관보(" in normalized and label not in normalized:
                    raise ValueError("다운로드된 PDF의 권명이 다릅니다.")
                stamp = re.search(r"(20[0-9]{6})\.pdf$", normalized, re.I)
                if stamp and stamp[1] != d.strftime("%Y%m%d"):
                    raise ValueError("다운로드 파일의 발행일이 다릅니다.")
                results.append((path, meta))
        finally:
            browser.close()
    return results

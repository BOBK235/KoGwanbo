# KoGwanbo 0.1.0

대한민국 관보를 내려받아 공용 설명, 한국어 위키문헌 색인과 쪽별 전사 초안을 만드는 Python 예제입니다. 외부 AI 서비스는 사용하지 않습니다. 수집과 전사는 로컬에서 끝나며 게시 명령은 별도입니다. 자동으로 일반 이름공간을 편집하지 않습니다.

## 먼저 해보기

Windows PowerShell과 Python 3.11 이상을 기준으로 합니다. 압축을 푼 폴더에서 실행합니다.

```powershell
py -3 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m playwright install chromium
& $python gwanbo.py daily 2026-12-17 --volume 정호 --limit 6 --ocr off
```

이 명령은 제21385호 PDF 전체를 받고 처음 여섯 쪽을 처리합니다. 날짜를 생략하면 한국 시간의 오늘을 조회합니다. `--headed`를 붙이면 화면에서 선택한 날짜와 권을 볼 수 있습니다. 아래 명령은 원본을 권별로 수집하거나 이미 받은 PDF를 처리하는 예입니다.

```powershell
& $python gwanbo.py daily 2026-12-16
& $python gwanbo.py daily 2026-12-16 --volume 별권1권
& $python gwanbo.py local ".\sample.pdf" --date 2026-12-17 --number 21385 --volume 정호 --source "https://gwanbo.go.kr/ezpdf/customLayout.jsp?contentId=I0000000000000001797314643941000"
```

마지막 예의 sample.pdf는 해당 날짜의 정호 원본을 가리켜야 합니다. 다른 호를 넣을 때에는 날짜·호수·권명·출처를 모두 바꾸세요. local에서는 입력한 서지를 PDF와 자동으로 대조하지 않습니다. 원본이 있으면 pdfplumber만 설치해도 local을 쓸 수 있습니다. 2001년 이전 스캔은 전자관보 고급검색 또는 국가기록원에서 수집해 local에 전달합니다.

## 처리 원칙

- **수집**은 [전자관보 일자별 화면](https://gwanbo.go.kr/user/search/searchDaily.do)의 날짜를 맞추고 개별 권을 선택합니다. 합산 탭은 제외합니다. 권별 전체 다운로드의 contentId가 각 목차 링크와 같고 항목 수가 맞는지 확인합니다. 같은 제목도 tocId가 다르면 별개입니다. 다운로드 이름의 호수, 파일 서명과 PDF 파싱도 확인합니다. 화면 구조나 파일명이 변하면 collect.py를 먼저 점검하세요. 휴간·응답 지연·지원하지 않는 권명은 자동으로 발행 완료 처리하지 않습니다.
- **페이지 처리**는 PDF 물리 순서 1부터 시작합니다. 인쇄 쪽수 차이가 있으면 색인의 pagelist만 조절합니다. 법령 숫자가 읽기 순서에서 벗어나는 문제를 줄이기 위해 pdfplumber로 글자 좌표를 정렬합니다. 정확히 일치하는 머리말과 마지막 쪽수만 본문과 분리합니다. 원문 전체를 pdf_text에 남깁니다.
- **OCR**은 Tesseract 실행 파일을 PATH에 두고 `tesseract --list-langs`로 확인합니다. 기본 언어는 kor+eng입니다. `--ocr auto`에서 본문이 40자 미만이거나 깨진 글자가 있거나 큰 그림이 있으면 300dpi로 OCR을 시도합니다. 큰 그림만 있는 경우 정상 추출문을 우선하고 OCR은 비교용으로 함께 저장합니다. `--ocr always`는 모든 쪽에서 OCR 결과를 우선합니다. 미설치·실패 시 기존 추출문을 보존하고 검토 대상으로 남깁니다.
- **옛 관보**는 한자·세로쓰기·단 구분이 핵심입니다. 해당 언어 자료를 설치한 뒤 `--ocr always --lang kor_vert+chi_tra_vert --psm 5 --limit 2`로 소량 비교할 수 있습니다. 한 면에 서로 다른 방향·다단이 섞인 경우 영역을 분리해야 합니다. 이 예제에는 영역 분할이나 자동 표 복원 기능이 없습니다. 이체자와 옛 표기는 임의로 바꾸지 않습니다.
- **검토**는 표·관인·특수 글꼴·개인정보 가능성부터 확인합니다. 검토 표시는 경험적 규칙입니다. 표시가 없어도 직접 확인해야 합니다. PDF 안의 문자들이 틀이나 링크로 작동하지 않도록 일부 기호는 문자 참조로 바꿉니다. 원문 대조 뒤 필요한 서식만 복원합니다. 법률 개정문은 그 시점 관보의 개정문 그대로 옮깁니다.

## 산출물

명령이 출력한 작업 폴더는 `work/<날짜>-<호수>-<권명>-<해시 앞자리>/draft-…`입니다. 동일한 원본을 다시 처리하면 원본 PDF를 공유하고 초안 폴더만 새로 만듭니다. 각 폴더는 비공개로 보관하세요.

| 경로 | 쓰임 |
|---|---|
| 상위 폴더의 original.pdf | 받은 바이트 그대로 보존한 원본 |
| source.json, manifest.json | 출처, 실행 조건, 해시, 권별 웹 목차와 처리 통계 |
| review.tsv | 쪽별 처리 방식과 확인할 항목. Excel에서 열 수 있음 |
| pages/0006.json 등 | pdf_text와 ocr_text를 대조한 뒤 header, body, footer를 교열. quality는 1 유지 |
| toc.json | PDF 앞부분의 목차에서 추출한 인쇄 시작 쪽 후보. 웹과 PDF 양쪽에서 제목이 유일하게 일치할 때만 toc_id 부여 |
| commons.wiki | 공용 설명 초안. 발행 주체·원본 URL·권리 근거 확인 필요 |
| index.wiki | 한국어판 색인 초안. 진행 상황 C, 쪽별 색인과 표지 확인 필요 |
| main.wiki | 전권 끼워넣기 예시. 사람이 교정 상태·페이지 범위 확인 후 사용 |

날짜가 같아도 정호와 별권은 각각 하나의 PDF와 하나의 색인을 가집니다. 일반 문서명은 정호를 `관보 (대한민국)/제21385호`, 별권을 `관보 (대한민국)/제21384호/별권1권`처럼 짓는 제안입니다. 호외·별권 제목 규칙과 연도별 목록은 실제 편집 전 공동체와 정하세요. 공용 파일명도 예시입니다.

### 한 쪽에 공고가 두 건일 때

A가 차지하는 구간을 페이지 본문 안에서 다음처럼 지정합니다.

```wikitext
<section begin="notice-a" />첫 번째 공고 원문<section end="notice-a" />
<section begin="notice-b" />두 번째 공고 원문<section end="notice-b" />
```

일반 문서에서는 다음처럼 지정합니다. 경계는 원문을 보고 정합니다. 다음 공고 시작 쪽에서 1을 뺀 값을 끝 쪽으로 일괄 적용하면 안 됩니다.

```wikitext
<pages index="예시.pdf" include="12" onlysection="notice-a" />
```

여러 쪽에 걸치면 첫 쪽과 끝 쪽의 해당 범위에 맞는 표지를 넣고 `fromsection`, `tosection`을 씁니다. [끼워넣기 안내](https://ko.wikisource.org/wiki/위키문헌:끼워넣기_길라잡이)와 [구간 끼워넣기 예시](https://en.wikisource.org/wiki/Help:Labeled_section_transclusion)를 참고하세요.

## 게시 예제 사용 시 주의

**실제 게시에는 공용 및 한국어 위키문헌에서 해당 작업에 필요한 승인과 공개 적합성 검토가 선행되어야 합니다.** PDF 전체에는 전사 대상 밖의 쪽도 포함됩니다. 개별 전사문만 제외해도 원본에 있는 개인정보는 그대로 공개됩니다. 미해결 사항이 한 쪽이라도 있으면 해당 PDF의 공개를 보류하세요. 프로그램이 법률 적합성이나 봇 권한을 판정하지 않습니다.

1. [행정안전부 정책](https://gwanbo.go.kr/user/info/copyright.do)은 전자관보 자체에 저작권법 제7조를 적용합니다. 기타 게시물의 조건은 별개입니다. [공용 라이선스 정책](https://commons.wikimedia.org/wiki/Commons:Licensing)에 따라 원산국과 미국에서의 근거를 검토합니다. [PD-South Korea-exempt](https://commons.wikimedia.org/wiki/Template:PD-South_Korea-exempt)와 [PD-EdictGov](https://commons.wikimedia.org/wiki/Template:PD-EdictGov)의 범위를 각각 확인합니다. 두 틀을 전체 관보에 일괄로 붙이지 않습니다. 민간 도판·지도·부록은 따로 살펴봅니다.
2. [공용 봇 신청](https://commons.wikimedia.org/wiki/Commons:Bots/Requests)과 [한국어 위키문헌 봇 정책](https://ko.wikisource.org/wiki/위키문헌:봇)을 확인합니다. 봇 비밀번호 발급과 봇 작업 승인은 별개입니다. 게시 예제는 두 사이트 모두에 접근하도록 설정한 Pywikibot을 사용합니다. [설정 안내](https://www.mediawiki.org/wiki/Manual:Pywikibot/BotPasswords)에 따라 user-config.py에 commons의 commons 계정과 wikisource의 ko 계정을 설정하고 비밀번호 파일은 별도로 보관합니다.
3. `--limit`으로 일부만 처리한 폴더는 게시에 쓰지 않습니다. 원본·메타데이터·색인·권리 근거를 검토하고 commons.wiki의 주석을 검토한 라이선스 정보로 대체합니다. pages에서 공개할 쪽의 본문과 머리말 및 꼬리말을 확인합니다. 아래 경로는 실제 작업 폴더로 바꾸세요.

```powershell
$draft = ".\work\해당-호의-폴더\draft-작업번호"
& $python publish.py $draft --pages 6,9-10
& $python -m pip install -r requirements-publish.txt
& $python publish.py $draft --pages 6,9-10 --check
```

첫 실행은 오프라인 계획만 출력합니다. `--check`는 온라인에서 공용 파일명, 동일 SHA-1, 색인과 선택한 문서 존재 여부를 확인합니다. 다른 이름으로 동일 파일이 발견되면 정지합니다. 이 경우 기존 파일의 실제 내용과 판본을 확인한 뒤 manifest.json의 commons·index 및 main.wiki의 파일명을 기존 이름으로 맞추어 다시 확인합니다. 기존 공용 파일이 바이트 단위로 다르더라도 육안으로 같은 스캔인지 별도 검색하세요.

4. 공개가 승인된 경우에 한해 같은 쪽을 지정하고 `--check` 대신 `--apply-reviewed 확인값`을 쓰면 실제 업로드와 위키 편집을 수행합니다. 확인값은 선택 범위와 산출물의 변경 감지용입니다. **쪽을 지정하지 않아도 실제 실행에서는 원본 PDF 전체와 색인을 공개합니다.** 신규 파일 경고를 무시하지 않으며 공용과 위키문헌이 참조하는 PDF의 해시가 맞을 때만 진행합니다. 기존 색인·페이지를 덮어쓰지 않고 신규 전사문은 교정 안 됨으로 기록합니다. 일부 작업만 성공하면 자동 취소되지 않습니다. 원격 상태를 확인한 뒤 같은 작업을 다시 시도합니다. 은폐·삭제 이력이 있는 문서는 재생성하지 않도록 사전에 확인하세요.

## 운영 확장

현재는 날짜별 수동 실행 예제입니다. 서비스로 전환할 때는 수집, 전사, 공개 검토, 게시를 별도 작업으로 분리합니다. 데이터베이스에 (원본 식별자, SHA-256), (파일 버전, PDF 쪽 순번), (권, tocId)를 저장하고 원격 문서 제목·판 번호와 처리 상태를 기록합니다. 게시 중단 뒤에는 원격 결과를 재조회해 누락분만 처리합니다. 정정·취소는 별도 게재문과 원문을 연결하고 과거 관보를 보존합니다. Toolforge에서는 [Jobs](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Jobs_framework)로 예약과 상태 점검을 하고 대량 스캔 처리는 별도 작업으로 배정할 수 있습니다.

## 이번 확인 범위

2026년 12월 16일 제21384호에서 합산 117건, 정호 109건, 별권 8건을 화면에서 확인했습니다. 12월 17일 제21385호 정호를 공식 화면에서 내려받아 local 모드에서 313쪽을 처리했습니다. 검증 통계는 example 폴더에 있습니다. Tesseract가 없는 환경이어서 OCR 후보 5쪽은 보류했습니다. Python의 브라우저 수집 전체 실행, 실제 OCR 인식, 온라인 중복 조회와 공개 편집은 검증하지 않았습니다. 수집 화면이나 위키 설정이 바뀌면 재점검해야 합니다.

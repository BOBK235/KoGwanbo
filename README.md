# KoGwanbo 0.2.1

대한민국 전자관보의 정호·별권을 수집하고, 한국어 위키문헌에서 교정할 초안을 준비하는 도구입니다. [Toolforge 설치와 운영](TOOLFORGE.md) 6절에 Wikimedia OAuth 등록과 요청 제한 설정을 정리했습니다.

**0.2.0에서 올릴 때** 공유 비밀번호 인증이 종료됩니다. 전용 OAuth 앱과 중앙 사용자 ID 허용 목록이 있어야 원문을 볼 수 있습니다. 기존 초안은 보존합니다. 빌드 후 웹을 재시작하기 전에 새 이미지에서 한 번만 `kg snapshot`을 실행하세요. `kg setup`에도 이 단계가 포함됩니다.

## 사용 흐름

1. `kg setup`으로 Chromium을 설치하고 언어 팩 및 시험 이미지 인식을 확인합니다.
2. `kg fetch 2026-12-17` 또는 `kg scheduled`가 수집과 전사를 수행합니다. 날짜는 한국 시간입니다. 정기 작업은 전날 발행분을 대상으로 합니다.
3. 공개 현황판에서 집계를 봅니다. 허용된 위키미디어 계정으로 로그인하면 원문과 전사 초안을 대조할 수 있습니다.
4. 도구 계정에서 초안을 교열하고 `kg plan`, `kg check`로 확인합니다. 별도의 `kg publish` 작업만 공용과 위키문헌을 수정합니다.

이 명령들은 이미지의 Procfile에 정의한 프로세스입니다. Toolforge 로그인 서버에서는 `toolforge jobs run`을 통해 실행합니다. 예약 수집과 웹 서비스에는 공개 편집 기능이 없습니다.

최근 24시간 동안 원문 검토는 중앙 사용자 ID별로, 관보 준비와 실제 게시는 도구 계정 전체에서 작업 종류별로 각각 100건까지 허용합니다. 80건부터 경고합니다. 같은 작업의 다른 쪽을 열어도 검토 한도는 그대로입니다. `kg quota`로 준비·게시 사용량을 확인합니다.

## 구조

| 파일 | 담당하는 일 |
|---|---|
| tf.py, storage.py | Toolforge 실행, 권별 상태·중복·재개 관리, 봇 설정 |
| collect.py | Playwright로 일자와 권 선택, contentId 및 tocId 대조, 원본 다운로드 |
| transcribe.py | 좌표 기반 텍스트 추출, Tesseract OCR, 머리말·꼬리말 분리, 검토 항목 표시 |
| gwanbo.py | 원본 보존, 공용 설명·색인·페이지 및 본문 끼워넣기 초안 |
| dashboard.py, dashboard.css | 작업 현황과 인증 후 원본·전사문 대조 |
| oauth_login.py | Wikimedia OAuth 2.0, PKCE, 중앙 사용자 ID 확인, 세션과 로그아웃 |
| limits.py | 최근 24시간 사용량 저장과 분당 웹 요청 제한 |
| publish.py | SHA-1 중복 조회, 공용 분할 업로드, 새 색인과 신규 페이지만 생성 |
| Procfile, project.toml, requirements.txt, .python-version | 웹과 작업 프로세스, 시스템 패키지, Python 의존성 |
| Send-Source.ps1, Toolforge.ps1 | Windows의 Git 업로드·SSH 배포 보조 명령 |

## 원문 처리와 한계

- PDF 물리 순서 1부터 페이지 이름을 매깁니다. 인쇄 쪽수와 다르면 색인의 pagelist를 조정하세요. PDF 목차의 인쇄 시작 쪽은 후보입니다. 목차 순서가 웹과 다를 수 있어 공백을 정리한 제목이 양쪽에서 유일하게 일치할 때만 tocId를 연결합니다.
- Tesseract로 인식할 때 기본 언어는 kor+eng입니다. 300dpi로 렌더링하며 짧은 본문·큰 이미지·깨진 문자를 감지합니다. 표와 도면, 세로쓰기 다단 배치, 특수 글자는 자동으로 복원하지 않습니다. OCR과 PDF 추출문을 함께 남깁니다. 외부 AI API는 사용하지 않습니다.
- 원문은 pdf_text와 ocr_text에 보존합니다. body에서 일부 위키문법 기호를 이스케이프합니다. 문단과 표를 확인하고 header, body, footer만 편집하세요. 법령 문구를 현행 조문으로 바꾸지 않습니다.
- 한 쪽에 두 공고가 있으면 원문 대조 후 `<section begin="a" />…<section end="a" />`로 표시하고 개별 문서에서 `<pages index="파일.pdf" include="12" onlysection="a" />`처럼 구간을 끼워 넣을 수 있습니다. 이 작업은 수동입니다.
- 발행일별 화면이 제공되지 않는 2001년 이전 관보는 원본 PDF를 별도로 확보합니다. 정정·취소와 최초 공고의 자동 연결, 누락일 자동 보충, 과거 기록 일괄 이관은 포함하지 않습니다.

## 로컬 사용

Python 3.12에서 다음 명령으로 Toolforge 작업 형식을 확인할 수 있습니다. 로컬에서는 kg 대신 python tf.py를 사용합니다. Windows의 PowerShell 예시입니다.

```powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
$env:KOGWANBO_HOME = Join-Path $PWD "kogwanbo-data"
& $py tf.py list
Copy-Item -LiteralPath .\sample.pdf -Destination "$env:KOGWANBO_HOME\inbox\sample.pdf"
& $py tf.py local 2026-12-17 sample.pdf --number 21385 --limit 6 --ocr off
```

기존 독립형 처리 명령 `python gwanbo.py local sample.pdf --date 2026-12-17 --number 21385`도 사용할 수 있습니다. 이 방식의 초안은 Toolforge 목록에 자동 등록되지 않습니다.

## 확인한 범위

Windows와 Python 3.12에서 0.2.0으로 만든 제21385호 정호 313쪽 초안의 일부를 복사해 화면과 실제 JPEG 출력을 확인했습니다. 모의 OAuth 응답으로 로그인 허용·거부, 일회용 요청 검증, 로그아웃, 재로그인 후 한도 유지, 80·100·101건 경계와 24시간 만료를 점검했습니다. 실제 Toolforge 빌드, Wikimedia 로그인, 수집·OCR·게시 및 대규모 부하 시험은 수행하지 않았습니다.

코드의 MIT 라이선스는 수집한 원본과 전사문에는 적용되지 않습니다.

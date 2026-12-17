# KoGwanbo 0.3.0 · 사용자별 OAuth 등록과 웹 배포

**메타위키 앱 설정 → Windows PowerShell에서 소스 반영 → Toolforge 빌드와 실행 → 내 관보 작업함**

이번 버전부터 위키미디어 계정으로 로그인한 사람은 별도 관리자 등록 없이 관보를 수집하고 원본 PDF를 내려받을 수 있습니다. 공개 게시에는 각자 승인한 OAuth 권한과 해당 위키에서 본인 계정이 가진 권한을 사용합니다.

**0.2.1에서 변경하는 경우** 기존의 본인 확인 전용 OAuth 앱만으로는 파일 업로드와 문서 생성이 되지 않습니다. 쓰기 권한을 갖는 새 KoGwanbo 앱을 등록해 클라이언트 ID와 비밀키를 교체하고, 웹 수집 작업자 `kg-web-worker`를 실행하세요. 콜백 주소는 같습니다.

| 구분 | 0.3.0에서 할 수 있는 일 |
|---|---|
| 비로그인 방문자 | 운영자 수집 현황 확인과 로그인 |
| 로그인한 위키미디어 사용자 | 본인 작업 신청, PDF 다운로드, 원문·전사문 대조, 게시 미리보기 |
| 양쪽 위키에 필요한 권한이 있는 신청자 | 자기 계정으로 공용에 PDF를 등록하고 선택에 따라 한국어 위키문헌 색인과 미교정 페이지 생성 |
| 기존 `KG_ADMIN_USER_IDS`에 등록한 운영자 | 운영자가 별도로 수집한 기존 자료를 `/review`에서 검토. 다른 사람의 웹 작업함에는 접근할 수 없음 |

## 1. 메타위키에서 OAuth 앱 등록

[OAuth 2.0 앱 등록 페이지](https://meta.wikimedia.org/wiki/Special:OAuthConsumerRegistration/propose/oauth2)에 위키미디어 계정으로 로그인합니다. KoCaseImport의 앱이나 0.2.1의 본인 확인 전용 키와 구분되도록 새 앱 이름을 정합니다.

| 등록 항목 | 입력값 또는 선택 |
|---|---|
| Application name | `KoGwanbo – Gazette Importer` 등 구별 가능한 이름 |
| 버전 | 항목이 있다면 `0.3.0` |
| 소스·프로젝트 주소 | [https://github.com/BOBK235/KoGwanbo](https://github.com/BOBK235/KoGwanbo) · 검토를 신청할 때는 0.3.0 소스를 먼저 반영해 두세요. |
| Callback URL | `https://kogwanbo.toolforge.org/oauth/callback` |
| Use as prefix | 해제. 마지막에 슬래시를 붙이거나 쿼리 문자열을 추가하지 않습니다. |
| Owner-only / This consumer is for use only by … | 해제. 여러 사용자가 각각 승인해야 합니다. |
| Public / Non-confidential client | 해제. 기밀 클라이언트인지 묻는 경우에는 기밀로 선택합니다. |
| Allowed OAuth2 grant types | `Authorization code`와 `Refresh token`을 선택하고 `Client credentials`는 해제 |
| Applicable projects | 메타위키, 공용, 한국어 위키문헌을 모두 포함하는 범위. 한 프로젝트만 고를 수 있는 형식이라면 전체 프로젝트 선택 |
| User identity verification only | **해제**. 필요한 일반 권한을 아래처럼 직접 선택합니다. |

### 요청 권한

등록 양식의 언어에 따라 표시 문구가 조금 다를 수 있습니다. 역할이 같은 항목을 선택합니다.

| 항목 | 설정과 필요 이유 |
|---|---|
| 기본 접근과 사용자 식별 | 기본 읽기 권한 및 프로필 확인을 사용합니다. 선택 항목이 있으면 일반 접근을 허용합니다. |
| Edit existing pages | 기본 편집 권한이 별도 항목이면 선택합니다. 코드는 문서 생성 시 `createonly`를 사용합니다. |
| Create, edit, and move pages | 선택. 위키문헌 색인과 페이지 생성에 사용합니다. 이동 기능은 호출하지 않습니다. |
| Upload new files | 선택. 공용에 새 PDF를 올리는 데 사용합니다. |
| Upload, replace, and move files | 해제. 동명 파일을 덮어쓰지 않습니다. |
| High-volume editing, bot, 관리자 권한, 보호 문서 편집, 이메일과 실명 | 요청하지 않습니다. |

### 신청서 영문 설명 초안

```text
KoGwanbo lets signed-in Wikimedia users request a volume of the Republic of Korea Official Gazette by date, download the official PDF, and review its extracted text or OCR draft. Each user can access only their own web jobs. After a preview and explicit confirmation of copyright, privacy and publication scope, the tool uses the requesting user's OAuth authorization to upload a new PDF to Wikimedia Commons and, if selected, create an Index and unproofread Page entries on Korean Wikisource. It does not overwrite files or existing pages, move pages, or edit the main namespace. It does not use a shared bot account for web submissions. Access tokens are kept in web process memory only. Preparation and publication are each limited to 100 accepted requests per Wikimedia central user ID in a rolling 24-hour period.
```

제출 후 발급된 **Client ID**와 **Client secret**을 비밀번호 관리자에 보관합니다. **관리자 심사 전에는 앱 등록자 계정으로만 시험할 수 있습니다.** 다른 사용자가 로그인하려면 메타위키에서 해당 앱을 승인해야 합니다. [앱 등록 및 심사 상태](https://meta.wikimedia.org/wiki/Special:OAuthConsumerRegistration)를 확인하고, 승인 후에는 운영자 목록에 없는 두 번째 계정으로 별도의 작업함이 열리는지 확인하세요. 새 앱을 처음 이용할 때는 사용자마다 새 권한에 동의해야 합니다.

0.2.1에서 전환할 때는 기존 앱과 키를 유지한 채 2절의 소스 반영과 새 앱 신청부터 진행할 수 있습니다. 기존 사용자의 로그인 중단을 줄이려면 새 앱 승인 후 아래 4~5절의 키 교체와 재시작을 진행하세요.

## 2. Windows에서 새 소스 올리기

예시 도구명은 `kogwanbo`입니다. 다른 도구명을 사용한다면 도구 계정, 이미지 이름 두 곳, 웹 주소와 콜백 주소를 함께 바꾸세요. KoGwanbo 전용 저장소를 사용하세요.

### Windows PowerShell · 압축 해제

배포 ZIP을 다운로드 폴더에 저장한 경우입니다. 경로가 다르면 실제 위치를 사용합니다. 같은 이름의 기존 작업 폴더가 있으면 비어 있는 다른 폴더를 사용하세요.

```powershell
Expand-Archive -LiteralPath 'C:\Users\twotw\Downloads\KoGwanbo-0.3.0-toolforge.zip' -DestinationPath 'C:\Users\twotw\KoGwanbo-030'
Set-Location -LiteralPath 'C:\Users\twotw\KoGwanbo-030\KoGwanbo-0.3.0-toolforge'
Get-ChildItem -Force -File
```

### Windows PowerShell · 기존 GitHub 저장소에 반영

기존 로컬 저장소의 수정 사항을 보호하기 위해 새 폴더에 복제합니다. 배포본의 변경만 반영하며 기존 저장소의 예시 자료는 그대로 둡니다. 아래에서 한 단계라도 실패하면 다음 단계 전에 원인을 해결하세요.

```powershell
git clone --branch main https://github.com/BOBK235/KoGwanbo.git C:\Users\twotw\KoGwanbo-030\repository
```

```powershell
Copy-Item -Path '.\*' -Destination 'C:\Users\twotw\KoGwanbo-030\repository' -Force
Set-Location -LiteralPath 'C:\Users\twotw\KoGwanbo-030\repository'
git status --short
git diff --stat
```

`jobs.py`, `harvest.py`, `portal.py`, `posting.py`, `wiki_api.py`, `OAUTH.md`가 추가되고 기존 파일이 변경됩니다. 아래 명령은 배포 대상만 스테이징합니다.

```powershell
git add -- .gitattributes .gitignore .python-version LICENSE Procfile README.md TOOLFORGE.md OAUTH.md project.toml requirements.txt service.template Send-Source.ps1 Toolforge.ps1 dashboard.css collect.py dashboard.py gwanbo.py limits.py oauth_login.py publish.py storage.py tf.py transcribe.py jobs.py harvest.py portal.py posting.py wiki_api.py
git diff --cached --stat
git diff --cached --check
```

비밀키, 인증 파일, 관보 원본, 개인 작업 자료가 포함되지 않았는지 확인합니다. 다음 명령은 실제로 main 브랜치에 소스를 공개합니다.

```powershell
git commit -m "KoGwanbo 0.3.0: per-user OAuth collection and publishing"
git push origin main
```

## 3. Toolforge 빌드와 설치 확인

### Windows PowerShell · SSH 접속

`YOUR_UNIX_NAME`만 KoCaseImport에 사용한 UNIX 셸 계정명으로 교체합니다. 처음 접속할 때는 [공식 SSH 지문](https://wikitech.wikimedia.org/wiki/Help:SSH_Fingerprints/login.toolforge.org)을 확인하세요.

```powershell
ssh YOUR_UNIX_NAME@login.toolforge.org
```

### Toolforge Bash · 계정과 빌드 확인

```bash
become kogwanbo
```

```bash
whoami
```

`tools.kogwanbo`인지 확인합니다. 다른 도구 계정이면 OAuth 키를 등록하지 마세요.

```bash
toolforge build start https://github.com/BOBK235/KoGwanbo.git --ref main
```

```bash
toolforge build show
```

이번 빌드의 ID, 소스 URL, `Ref: main` 및 `Status: ok`를 확인하세요. 진행 중이면 조회만 반복합니다. 실패하면 `toolforge build logs`로 원인을 확인합니다.

```bash
toolforge jobs images
```

기본 이미지 `tool-kogwanbo/tool-kogwanbo:latest`가 보이면 초기 설치와 공개 현황 요약 생성을 진행합니다.

```bash
toolforge jobs run kg-setup-030 --image tool-kogwanbo/tool-kogwanbo:latest --mount=all --command "kg setup" --mem 2Gi --cpu 1 --retry 0 --wait 1800
```

```bash
toolforge jobs logs kg-setup-030
```

로그에서 **KoGwanbo 0.3.0**과 **READY**를 확인하세요. 같은 이름의 작업이 남아 있다면 `toolforge jobs list`에서 상태를 확인하고, 다시 실행하는 경우 작업 이름과 로그 이름을 함께 바꿉니다.

## 4. 새 OAuth 값 저장

### Toolforge Bash · 한 줄씩 실행

도구 계정으로 로그인한 상태에서 입력합니다. `toolforge envvars create`는 이미 있는 변수의 값도 교체합니다. 기존 앱으로 되돌릴 필요가 있으면 이전 값을 안전한 곳에 따로 보관하세요. 다른 운영자의 작업이 진행 중이면 새로 시작하기 전에 배포 시각을 조율하세요.

먼저 Client ID를 입력합니다. 아래 명령을 실행하고 새 앱의 ID만 붙여넣은 뒤 Enter를 누릅니다. 정상 출력은 숨겨 두었으므로 입력 안내도 보이지 않을 수 있습니다.

```bash
toolforge envvars create MW_OAUTH_CLIENT_ID >/dev/null
```

같은 방법으로 **새 앱의 비밀키만** 입력합니다. 명령 뒤에 키를 붙이지 마세요. 입력할 때 글자가 보이지 않는 것이 정상입니다.

```bash
toolforge envvars create MW_OAUTH_CLIENT_SECRET >/dev/null
```

등록한 콜백 URL과 정확히 같은 값을 저장합니다.

```bash
toolforge envvars create MW_OAUTH_REDIRECT_URI 'https://kogwanbo.toolforge.org/oauth/callback'
```

**일반 사용자를 추가하기 위해 `KG_ADMIN_USER_IDS`를 설정할 필요가 없습니다.** 기존 운영자 목록은 유지해도 됩니다. 목록을 비우면 기존 운영자 자료의 검토 권한만 닫힙니다. 웹 작업에는 봇 비밀번호나 KoCaseImport의 토큰 키가 필요하지 않습니다.

처음에 실제 게시를 막고 수집과 미리보기만 점검하려면 아래 선택 명령을 먼저 실행합니다. 이 설정은 생략하면 게시 허용이 기본값입니다. 처음부터 게시를 허용할 때는 6절의 활성화 명령으로 기존 중지 설정을 해제할 수 있습니다.

```bash
toolforge envvars create KG_LIVE_EDITS 0
```

## 5. 수집 작업자와 웹 시작

### Toolforge Bash · 수집 작업자 1개

수집과 OCR은 전용 작업자에서 처리합니다. 기존 `kg-daily`는 운영자용 정기 수집이며 이 작업자를 대체하지 않습니다. 먼저 `toolforge jobs list`를 확인하세요. `kg-web-worker`가 아직 없을 때만 다음 명령을 실행합니다.

```bash
toolforge jobs run kg-web-worker --image tool-kogwanbo/tool-kogwanbo:latest --mount=all --command "kgworker" --mem 2Gi --cpu 1 --continuous
```

같은 이름의 작업자가 이미 설치된 이후에 새 빌드를 반영하려면 진행 중인 처리의 종료를 기다린 뒤 아래 재시작 명령만 사용합니다.

```bash
toolforge jobs restart kg-web-worker
```

```bash
toolforge jobs show kg-web-worker
toolforge jobs logs kg-web-worker
```

**확인**　 로그에서 `KoGwanbo 0.3.0 · 수집 작업자 시작`을 확인합니다. 수집 작업자와 웹은 같은 도구 계정, 동일한 이미지, `--mount=all`을 사용해야 합니다.

### Toolforge Bash · 웹서비스

기존 0.2.1 서비스가 실행 중인 경우입니다. 웹 재시작 시 기존 로그인과 진행 중인 웹 게시가 종료되므로 이미 공개한 항목이 있는지 확인합니다.

```bash
toolforge webservice buildservice restart --mount=all
```

처음 설치하거나 웹이 중지된 경우에는 위 재시작 명령 대신 다음 명령을 실행합니다.

```bash
toolforge webservice buildservice start --mount=all
```

```bash
toolforge webservice status
```

### Windows PowerShell · 새 탭에서 확인

```powershell
(Invoke-WebRequest -UseBasicParsing -Uri 'https://kogwanbo.toolforge.org/healthz').Content
(Invoke-WebRequest -UseBasicParsing -Uri 'https://kogwanbo.toolforge.org/').Content.Contains('KoGwanbo 0.3.0')
Start-Process 'https://kogwanbo.toolforge.org/my'
```

결과는 `ok`, `True` 순서입니다. 상태 URL은 저장소를 확인합니다. 수집 작업자의 연결 상태는 작업함의 수집 신청 버튼에서 별도로 확인하세요.

## 6. 첫 로그인과 관보 게시 절차

1. [내 관보 작업함](https://kogwanbo.toolforge.org/my)에서 **위키미디어로 로그인**을 누르고 메타위키에서 새 앱 이름과 권한을 확인합니다. 0.2.1과 달리 최초 로그인 후 중앙 ID를 운영자에게 전달하는 단계가 없습니다.
2. 본인의 계정명과 최근 24시간 수집·게시 사용량을 확인합니다. 제3자의 계정으로 로그인돼 있다면 로그아웃한 뒤 올바른 계정을 선택하세요.
3. **발행일**, **권명**, **전사 방식**을 선택합니다. 예를 들어 2026-12-17, 정호, 필요한 쪽만 OCR을 선택합니다. 권명은 [전자관보 일자별 조회](https://gwanbo.go.kr/user/search/searchDaily.do)의 표기를 따릅니다. 한 번에 한 권을 신청합니다.
4. **수집 신청**을 누른 뒤 **상태 새로고침**으로 진행 상황을 확인합니다. `검토 가능`이 되면 **원본 PDF 다운로드**와 **원본과 전사문 대조**를 사용합니다. PDF의 쪽 번호는 파일 첫 쪽부터 1로 셉니다.
5. 공용 PDF만, PDF와 색인, PDF·색인과 선택한 페이지 중 하나를 선택합니다. 세 번째 경우에만 `1,3-5`처럼 번호를 입력합니다. 위키문헌 일반 이름공간은 편집하지 않습니다.
6. 새 파일을 올리려면 각 자료에서 실제 적용되는 공용 라이선스 틀 이름을 확인해 중괄호 없이 입력합니다. 지원 형식은 `PD-…`, `CC-…`, `CC0`, `KOGL` 계열의 매개변수 없는 이름으로, 최대 3개를 쉼표로 구분합니다. 비우면 같은 이름·같은 내용의 기존 공용 파일만 사용합니다. 권리 근거가 불명확하거나 별도 매개변수가 필요하면 이 경로로 게시하지 마세요.
7. **게시 내용 미리보기**에서 신청자, 전체 PDF, 선택한 쪽, 공용 설명, 색인 초안을 확인합니다. 미리보기만으로 편집되지는 않습니다. 10분 후 또는 새 미리보기 생성 시 이전 확인은 만료됩니다.
8. PDF 전체의 저작권과 제3자 자료, 개인정보, 공개 범위를 검토한 뒤 세 항목을 체크합니다. **내 계정으로 공개 게시**를 누르면 실제로 위키에 전송합니다. 전사문은 미교정 상태로 생성됩니다. 게시가 끝날 때까지 로그아웃하지 마세요.
9. 작업 상세의 상태와 공용·색인·페이지 링크를 확인합니다. 같은 이름의 다른 PDF, 다른 이름의 같은 PDF, 업로드 경고가 있으면 새 업로드를 중단합니다. 기존 위키문헌 문서는 덮어쓰지 않습니다.

**공개 범위**　 1쪽만 선택해도 공용에 올라가는 것은 PDF 전체입니다. 개인정보 표시는 검토 보조 기능입니다. 소수의 텍스트 쪽만 공개하고 나머지 원본을 비공개로 유지하는 용도로 사용할 수 없습니다. 관보라고 해서 모든 수록 자료의 권리 상태가 같다고 가정하지 마세요.

### Toolforge Bash · 미리보기 전용 점검을 마친 경우

4절에서 게시를 중지했다면 다음 명령으로 허용하고 웹을 다시 시작합니다. 로그인 세션이 초기화되므로 다시 로그인한 뒤 미리보기를 새로 만듭니다.

```bash
toolforge envvars create KG_LIVE_EDITS 1
toolforge webservice buildservice restart --mount=all
```

## 7. 사용량 제한과 데이터 보관

| 항목 | 기준 |
|---|---|
| 사용자 식별 | OAuth 프로필의 중앙 사용자 ID. 재로그인과 브라우저 변경 후에도 같은 사용량을 적용 |
| 수집·전사 | 최근 24시간 사용자별 100건. 진행 중이거나 보관된 동일 발행일·권명·OCR 설정은 기존 작업을 재사용 |
| 위키 게시 | 최근 24시간 사용자별 별도 100건. 선택한 쪽 수와 무관하게 최종 승인한 게시 작업 1건을 계산 |
| 한도 표시 | 각 80건부터 경고, 100번째까지 허용. 신규 101번째부터 HTTP 429 및 재시도 시간 반환. 접수 후 실패도 포함 |
| 동시 사용과 대기 | 사용자별 진행 작업 최대 3건, 검토 대기·완료 자료 최대 20건. 전체 수집 접수 시 진행 작업 상한은 100건이며 저장 공간 제한도 함께 적용 |
| 원본과 보관 공간 | PDF 50 MiB·500쪽까지. 사용자별 256 MiB, 웹 자료 전체 1 GiB. 준비 중에는 작업당 68 MiB를 미리 예약 |
| 작업 시간 | 대기 30분, 수집·전사 30분, 게시 30분. 웹 게시 1건, 수집 1건을 각각 처리하며 다른 게시가 진행 중이면 잠시 후 재시도 |
| 신청·열람 | 사용자별 분당 작업함 요청 120회, 그중 POST 15회, 이미지 30회, PDF 내려받기 6회. PDF 다운로드는 전체 분당 40회 |
| 보관 | 준비 완료 후 24시간 동안 원본·초안 보관. 작업 기록은 접수 후 7일. 작업자가 주기적으로 정리하며 중지된 동안에는 정리도 지연됨 |
| 인증 | 접근 토큰은 웹 프로세스 메모리에만 둡니다. 갱신 토큰은 저장하지 않습니다. 미사용 30분, 최장 12시간 또는 접근 토큰 만료 중 빠른 시점에 재로그인 |

로그아웃하면 해당 세션의 후속 위키 요청이 차단됩니다. 이미 전송한 요청과 완료된 편집은 되돌리지 않습니다. 수집은 계속되며 재로그인하면 자신의 작업을 다시 볼 수 있습니다. 24시간 보관 기한은 Toolforge 작업 사본에 적용됩니다. 위키에 게시된 파일과 편집은 각 위키의 절차에 따라 관리합니다.

## 8. 문제 해결과 운영상 주의사항

| 증상 | 먼저 확인할 항목 |
|---|---|
| `/my` 404 | 0.3.0 빌드와 재시작, 앱 ID·비밀키·콜백 변수를 확인합니다. 콜백은 정확한 `https://도구명.toolforge.org/oauth/callback` 형식이어야 합니다. |
| `/my` 401 | 로그인 전 정상 응답입니다. 로그인 버튼으로 시작합니다. |
| 등록자만 인증 성공 | 앱이 소유자 전용인지, 새 쓰기 권한의 앱이 승인됐는지 확인합니다. 운영자 명단에 일반 사용자를 추가할 필요는 없습니다. |
| 콜백 400 또는 502 | 이전 콜백을 새로고침하지 말고 같은 브라우저의 작업함에서 로그인을 다시 시작합니다. 새 앱의 ID·키 조합과 콜백 URL을 확인합니다. |
| 수집 작업자 연결 대기 | `toolforge jobs show kg-web-worker`와 `toolforge jobs logs kg-web-worker`로 실행 상태를 확인합니다. 웹과 작업자가 같은 공유 저장소를 사용해야 합니다. |
| 로그인은 되지만 게시 거부 | 본인 확인 전용 앱인지, 두 위키의 활성 계정과 생성·업로드 권한이 있는지, 앱의 프로젝트 범위가 충분한지 확인합니다. |
| 공용에는 보이지만 위키문헌은 실패 | 공용 파일과 색인을 먼저 확인합니다. 위키문헌에서 같은 파일이 조회된 뒤 동일 원본 재사용으로 다시 미리보기합니다. 중간에 성공한 편집은 남습니다. |
| 웹 재시작 후 게시 중 표시 | 새 위키 요청은 진행되지 않습니다. 수집 작업자가 수 분 내 중단 상태를 정리하면 위키의 실제 기록을 먼저 확인합니다. |
| 429 | 표시된 시간 이후 다시 시도합니다. 분당 제한, 작업자 사용 중, 대기열, 보관 공간 또는 24시간 한도가 원인일 수 있습니다. |

운영은 웹 인스턴스 1개, Gunicorn 워커 1개, 연속 수집 작업자 1개를 기준으로 합니다. 운영자 CLI와 사용자 웹 작업은 저장 위치와 권한 경로가 다릅니다. 단, 같은 Toolforge 도구 계정의 유지관리자는 공유 저장소와 설정에 접근할 수 있습니다. 도구 계정의 유지관리자는 최소화하세요. 키, 토큰, 쿠키, 전체 콜백 URL은 로그나 문의 글에 넣지 마세요.

### 참고 자료와 검증 범위

- [Wikimedia API 인증](https://www.mediawiki.org/wiki/Wikimedia_APIs/Authentication) · [OAuth 개발자 문서](https://www.mediawiki.org/wiki/OAuth/For_Developers) · [MediaWiki의 편집 및 업로드 권한 항목](https://www.mediawiki.org/wiki/Manual:Pywikibot/OAuth/Wikimedia)
- [MediaWiki 파일 업로드](https://www.mediawiki.org/wiki/API:Upload) · [새 문서 생성과 createonly](https://www.mediawiki.org/wiki/API:Edit) · [공용 라이선스 정책](https://commons.wikimedia.org/wiki/Commons:Licensing)
- [Toolforge Build Service](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Build_Service) · [작업 실행과 관리](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Jobs_framework) · [환경 변수 관리](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Envvars_Service)

로컬에서 관보 일부의 전사와 이미지·PDF 응답, 모의 인증과 위키 API를 통한 소유권·게시 절차와 한도 동작을 확인했습니다. 실서버의 전자관보 다운로드, Wikimedia OAuth 승인, 실제 위키 쓰기, Toolforge 배포와 부하 시험은 별도로 확인해야 합니다.

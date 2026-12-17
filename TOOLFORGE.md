# KoGwanbo 0.2.1을 Windows에서 Toolforge에 올리기

기존 0.2.0 운영자는 **6.1절**부터 확인하세요. 새로 배포할 때는 1~4절을 진행한 뒤 6절에서 검토자 로그인을 연결합니다. 웹에서 관보 원문을 보려면 전용 Wikimedia OAuth 앱 등록이 필요합니다.

**기본 경로**는 공개 Git 저장소에 코드 올리기 → Toolforge 이미지 빌드 → 브라우저·OCR 확인 → 6쪽 시험 수집 → 웹 화면 확인입니다. 정기 수집과 위키 게시는 따로 켭니다. 첫 배포에는 위키 봇 비밀번호가 필요하지 않습니다.

이 문서에서 `kogwanbo`는 예시 도구명입니다. 발급받은 실제 도구명으로 바꾸세요. 기존 KoCaseImport에 영향을 주지 않도록 별도의 도구 계정을 사용하는 편이 좋습니다.

## 1. 배포 전 준비

- [Toolsadmin](https://toolsadmin.wikimedia.org/)에서 Toolforge 이용 권한, 도구 계정, 해당 도구의 유지관리자 권한을 확인합니다. 이미 이용 중이면 기존 개발자 계정과 SSH 키를 재사용할 수 있습니다.
- [도구 계정 관리](https://toolsadmin.wikimedia.org/tools/)에서 새 도구를 만들거나 참여합니다. 도구용으로 **비어 있는 공개 Git 저장소** 하나를 준비합니다. Wikimedia GitLab 또는 GitHub를 사용할 수 있습니다. 초기 README 등은 만들지 않습니다.
- Windows에 Git과 OpenSSH 클라이언트가 필요합니다. ZIP의 압축을 풀고 Procfile이 보이는 폴더에서 PowerShell을 엽니다. Git 커밋 작성자 이름과 이메일은 공개할 정보를 사용하세요.
- [Toolforge 규칙](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Rules)에 따라 코드에 OSI 승인 라이선스가 필요합니다. 포함된 MIT 라이선스와 저작자 표시를 검토하고 공개할 수 있을 때만 전송합니다. 자료 자체의 공개 조건은 별개입니다.

다음 세 값은 실제 계정과 저장소에 맞게 변경합니다. ShellUser에는 위키 사용자명 대신 UNIX 셸 계정명을 씁니다.

```powershell
$tf = @{ ShellUser = 'my-shell-name'; Tool = 'kogwanbo' }
$repo = 'https://gitlab.wikimedia.org/toolforge-repos/kogwanbo.git'
Get-Command git, ssh, scp
git config user.name
git config user.email
```

SSH 키 경로를 지정하려면 다음 줄을 한 번 더 실행합니다.

```powershell
$tf.IdentityFile = "$HOME\.ssh\id_ed25519"
```

첫 접속은 `.\Toolforge.ps1 @tf -Action Shell`로 확인합니다. [공식 SSH 호스트 키 안내](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Quickstart#Connect_to_Toolforge_servers_using_SSH)와 표시된 지문이 일치할 때만 진행하세요. `whoami`가 `tools.kogwanbo`이면 도구 계정에 들어온 것입니다. `exit`로 PowerShell에 돌아갑니다. 서명되지 않은 스크립트가 차단되면 내용을 검토한 후 해당 파일만 `Unblock-File -LiteralPath .\Toolforge.ps1` 및 `Unblock-File -LiteralPath .\Send-Source.ps1`로 해제하거나 아래 수동 명령을 사용하세요.

## 2. 코드를 공개 저장소에 올리기

처음에는 전송 대상만 봅니다. 미리보기는 외부 작업을 실행하지 않습니다.

```powershell
.\Send-Source.ps1 -Repository $repo
.\Toolforge.ps1 @tf -Action Build -Repository $repo -Preview
```

내용을 확인한 뒤 다음 명령을 실행하면 main 브랜치에 커밋을 공개합니다.

```powershell
.\Send-Source.ps1 -Repository $repo -Push
```

GitLab에 SSH 키를 등록한 경우 위 Git 전송 명령 대신 아래 명령을 사용할 수 있습니다. 도구 서버 접속용 SSH 키 등록과 Git 서버의 인증은 별개입니다.

```powershell
.\Send-Source.ps1 -Repository $repo -SshRemote 'git@gitlab.wikimedia.org:toolforge-repos/kogwanbo.git' -Push
```

이 스크립트는 임시 폴더에 Git 저장소를 복제한 뒤 명시한 소스와 문서만 복사합니다. 임시 폴더 위치를 출력하며 강제 푸시하지 않습니다. 재사용 시 저장소에 있는 동일 이름 파일을 이번 배포본으로 바꾸므로 수정 사항이 있다면 먼저 병합하세요. 직접 Git으로 올려도 됩니다. 저장소 최상위에 Procfile, project.toml, .python-version, requirements.txt, tf.py가 있어야 합니다. ZIP만 올리거나 한 단계 아래의 폴더에 넣으면 빌드되지 않습니다.

## 3. Toolforge에서 이미지 빌드

```powershell
.\Toolforge.ps1 @tf -Action Build -Repository $repo
.\Toolforge.ps1 @tf -Action BuildStatus
```

빌드가 진행 중이면 BuildStatus만 다시 실행합니다. **Status가 ok가 된 뒤** 다음 단계로 진행하세요. 실패했으면 `-Action Shell`에서 `toolforge build logs`로 확인합니다.

```powershell
.\Toolforge.ps1 @tf -Action Images
.\Toolforge.ps1 @tf -Action Setup
```

이미지 이름은 기본적으로 `tool-kogwanbo/tool-kogwanbo:latest`입니다. 실제 이름이 다르면 아래의 수동 배포 절차에서 IMG만 교체합니다. Setup은 최초 실행과 이미지 변경 후에 실행합니다. Chromium을 Toolforge 공유 저장소의 전용 경로에 설치하고 한국어·영어 OCR 시험, 세로쓰기 언어 팩, 브라우저 구동을 확인합니다. 프로그램이 출력한 작업 이름을 복사해 로그를 봅니다.

```powershell
.\Toolforge.ps1 @tf -Action Status
.\Toolforge.ps1 @tf -Action Logs -Job 'kg-setup-실제로출력된숫자'
```

작업 이름의 한글 부분을 그대로 실행하지 마세요. 예시 전체를 실제 작업 이름으로 바꿉니다. 로그에서 `READY`를 확인합니다. 진단만 다시 실행할 때는 `-Action Doctor`를 사용합니다. 한 번 실행하는 작업의 대기 시간은 1,800초입니다. SSH 연결이 끊기거나 화면에서 시간 초과가 나도 작업이 남아 있을 수 있으므로 먼저 Status를 확인합니다.

## 4. 시험 수집과 웹 서비스 시작

```powershell
.\Toolforge.ps1 @tf -Action Sample
.\Toolforge.ps1 @tf -Action StartWeb
```

Sample은 2026년 12월 17일 정호 등 해당 날짜의 권별 PDF를 내려받아 각 권의 처음 6쪽을 처리합니다. OCR을 끈 시험용이며 위키 게시가 차단됩니다. 시험 원본도 PDF 전체 용량을 차지합니다. 작업이 성공한 뒤 웹 서비스가 시작되면 다음 주소를 확인하세요.

| 주소 | 기대하는 결과 |
|---|---|
| https://kogwanbo.toolforge.org/healthz | ok |
| https://kogwanbo.toolforge.org/ | 관보 수집 현황, 시험 수집 6 / 313쪽 |
| https://kogwanbo.toolforge.org/review | OAuth 앱을 설정하지 않으면 404, 설정 후 비로그인 시 401과 로그인 링크 |

웹 페이지가 필요 없으면 StartWeb을 생략하고 List 및 Logs만 사용해도 됩니다. 공개 화면에는 발행일, 호수, 권, 처리량과 상태가 표시됩니다. 명시적으로 공개를 원하지 않는 자료는 전용 도구에 넣지 마세요.

이제 하루치 전체를 처리합니다.

```powershell
.\Toolforge.ps1 @tf -Action Fetch -Date 2026-12-17
.\Toolforge.ps1 @tf -Action List
```

작업 로그에서 16자리 작업 ID와 작업 폴더를 확인하세요. **작업 ID**는 관보 초안을 식별합니다. `kg-fetch-...`는 일회성 **Toolforge 작업 이름**입니다. 둘은 다릅니다.

## 5. 정기 수집을 선택하는 경우

```powershell
.\Toolforge.ps1 @tf -Action Schedule
```

이 명령은 `kg-daily` 한 개를 등록합니다. Toolforge가 배정한 매일 1회 실행 시간에 **한국 시간 전날** 발행분을 수집합니다. 특정 시각으로 고정하지 않습니다. 정호와 별권을 별도로 처리하고 동일한 원본 식별자·목차·설정의 완료분을 건너뜁니다. 같은 식별자에서 PDF만 바뀐 경우 수동으로 `--refresh`를 붙여 재수집합니다. 정기 작업에는 위키 게시 기능이 없습니다.

최근 로그는 `.\Toolforge.ps1 @tf -Action Logs -Job kg-daily`로 봅니다. 사이트가 명시적으로 미발행을 알린 경우 NO_ISSUE를 기록합니다. 응답이 불명확하면 실패로 남깁니다. 여러 날짜를 자동으로 역추적하지 않으므로 빠진 날은 Fetch로 지정합니다. 정기 작업만 해제하려면 도구 셸에서 `toolforge jobs delete kg-daily`를 실행합니다. 다른 작업까지 지우는 flush는 사용하지 않습니다.

## 6. Wikimedia OAuth로 원문 검토 권한 설정

### 6.1 기존 도구를 업데이트할 때

0.2.1에서 공유 비밀번호 로그인을 제거했습니다. 검토자가 여러 명이면 각자 위키미디어 계정으로 로그인합니다. **OAuth 로그인은 원문·전사문 열람에만 사용합니다.** 웹에서는 수집, OCR, 원본 업로드, 위키 편집을 시작할 수 없습니다. 9절의 봇 비밀번호는 게시 작업에만 필요합니다.

1. 2~3절에 따라 새 코드를 올리고 빌드 성공을 확인합니다. 새 이미지로 `kg setup`을 실행했다면 공개 요약이 이미 생겼습니다. 브라우저를 다시 설치할 필요가 없다면 `.\Toolforge.ps1 @tf -Action Snapshot`만 실행해도 됩니다. 교정한 초안을 다시 수집하지 마세요.
2. 6.2~6.3절대로 OAuth 앱과 환경 변수를 구성한 뒤 웹을 재시작합니다. 바로 설정하기 어려우면 0.2.1로 먼저 재시작해 검토 경로를 닫아 두세요. 실행 중인 0.2.0에는 종전 인증 방식이 남아 있습니다.
3. 로그인과 권한 확인이 끝나면 기존 도구에 `KG_REVIEW_SHA256`이 설정돼 있던 경우에만 도구 셸에서 `toolforge envvars delete KG_REVIEW_SHA256`으로 정리합니다. 이전 버전으로 되돌리면 공유 비밀번호 인증도 다시 활성화될 수 있습니다. 장애가 나면 검토 화면을 닫은 상태에서 설정을 점검하세요.
4. 기존 예약 작업의 이미지와 중복 등록 여부를 확인합니다. 0.2.1을 사용해야 새 한도에 포함됩니다. 새 버전은 전사 조건과 기존 작업 ID를 그대로 사용합니다.

**직접 올린 PDF를 다시 처리할 때** 기존 작업의 `source.json`에서 원문 주소를 확인하세요. 파일이 같아도 `--source`를 생략하거나 바꾸면 새 작업이 생기고 준비 한도에서 1건을 씁니다. 같은 작업을 이어 보려면 `kg list`에서 기존 ID를 찾아 검토하세요. 재실행하는 경우 원문 주소와 발행일·호수·권, 전사 설정을 모두 유지해야 중복으로 인식합니다.

### 6.2 전용 앱 등록

[메타위키 OAuth 2.0 앱 등록](https://meta.wikimedia.org/wiki/Special:OAuthConsumerRegistration/propose/oauth2)을 엽니다. KoCaseImport와 같은 변수 이름을 쓰지만 도구 계정과 OAuth 앱은 각각 별도로 만드세요. 클라이언트 ID나 비밀키를 공유하지 마세요.

| 등록 항목 | 권장 입력 |
|---|---|
| 이름·설명 | KoGwanbo · 대한민국 관보 전사문 검토자 본인 확인 |
| 프로젝트 URL | 실제 공개 소스 저장소 주소 |
| 콜백 URL | `https://kogwanbo.toolforge.org/oauth/callback`. 도구명만 실제 값으로 바꾸고 끝에 슬래시를 붙이지 않습니다. |
| 콜백 일치 방식 | 주소 전체 일치. 접두어 허용 해제 |
| 클라이언트 종류 | 서버에서 키를 보관하는 기밀 클라이언트. 소유자 전용과 공개 클라이언트 선택 해제 |
| 허용하는 OAuth 2.0 흐름 | `Authorization code`와 `Refresh token`. 이 도구는 발급받은 토큰을 프로필 조회 후 보관하거나 갱신하지 않습니다. |
| 요청 권한 | `User identity verification only`에 해당하는 본인 확인만 선택. 이메일, 편집, 파일 업로드 권한 불필요 |

발급 화면을 닫기 전에 클라이언트 ID와 비밀키를 안전하게 보관하세요. 실제 로그인 때 브라우저는 메타위키로 이동합니다. 도구는 고정된 메타위키 엔드포인트로 인증 코드를 교환하고 프로필의 `sub` 값을 읽습니다. 이 숫자가 **위키미디어 중앙 사용자 ID**입니다. 위키별 로컬 사용자 ID나 표시 이름을 넣으면 다른 계정에 권한을 줄 수 있습니다.

### 6.3 Toolforge에 설정하기

Windows PowerShell에서 도구 셸을 엽니다.

```powershell
.\Toolforge.ps1 @tf -Action Shell
```

이후 명령은 **도구 계정의 리눅스 셸에서 한 줄씩** 실행합니다. 먼저 아래 표에서 입력할 값을 준비합니다. 비밀키는 Git, 브라우저 주소, 메신저, 명령 인수에 남기지 마세요.

| 변수 | 입력값 |
|---|---|
| `MW_OAUTH_CLIENT_ID` | 방금 등록한 KoGwanbo 앱의 클라이언트 ID |
| `MW_OAUTH_CLIENT_SECRET` | 같은 앱의 비밀키 |
| `MW_OAUTH_REDIRECT_URI` | 등록한 HTTPS 콜백 주소 전체 |
| `KG_ADMIN_USER_IDS` | 검토를 허용한 중앙 사용자 ID를 쉼표로 구분한 목록. 처음에 본인 ID를 모르면 이 설정을 생략합니다. |

아래 함수는 터미널에서 값을 숨겨 입력받고, 표준 입력으로 전달합니다. CLI가 저장한 값을 다시 출력할 수 있어 정상 출력은 숨깁니다. 명령이 실패하면 해당 변수를 다시 설정한 뒤 다음 단계로 넘어갑니다.

```bash
set +x
kg_set_var() {
    local value
    read -r -s -p "$1 입력 후 Enter > " value || return 1
    printf '\n'
    test -n "$value" || return 1
    printf '%s' "$value" | toolforge envvars create "$1" >/dev/null
}
kg_set_var MW_OAUTH_CLIENT_ID
kg_set_var MW_OAUTH_CLIENT_SECRET
kg_set_var MW_OAUTH_REDIRECT_URI
```

ID를 이미 확인했다면 다음 줄도 실행합니다. ID를 모르면 이 줄을 건너뜁니다.

```bash
kg_set_var KG_ADMIN_USER_IDS
```

웹이 실행 중이면 아래 명령을 실행합니다. 아직 시작하지 않았다면 `restart`를 `start`로 바꿉니다.

```bash
toolforge webservice buildservice restart --mount=all
```

1. 기본 주소의 `/review`를 열고 **위키미디어로 로그인**을 누릅니다. 검토 권한을 아직 부여하지 않았다면 인증 후 **403** 화면에 본인의 중앙 사용자 ID가 표시됩니다. 허용 목록이 비어 있으면 누구도 원문을 볼 수 없습니다. 최초 로그인한 사람에게 자동으로 권한을 부여하지 않습니다.
2. 셸에서 `kg_set_var KG_ADMIN_USER_IDS`를 실행해 확인한 ID를 입력하고 웹을 다시 시작합니다. 다른 사람의 ID는 메타위키에서 해당 계정과 맞는지 독립적으로 확인하세요. 이 명령은 목록 전체를 교체하므로 기존에 계속 허용할 ID도 함께 입력합니다. SSH 연결을 새로 열면 함수를 다시 정의합니다.
3. 다시 로그인해서 목록, 원문 이미지와 전사 초안을 확인합니다. **로그아웃** 후 같은 이미지 주소로 직접 접근해도 인증을 요구해야 합니다. 로그아웃은 KoGwanbo 세션에만 적용됩니다.
4. 권한을 회수할 때는 목록에서 대상 ID를 제외하고 재시작합니다. 모두 회수하려면 `toolforge envvars delete KG_ADMIN_USER_IDS` 후 재시작합니다. 로그인 자체를 닫으려면 `MW_OAUTH_CLIENT_SECRET`을 제거하고 재시작합니다. 키 유출이 의심되면 메타위키에서도 키를 폐기·교체하세요.

### 6.4 요청 제한

KoCaseImport 0.4.0의 준비·게시 기준에 맞춰 최근 24시간을 계산합니다. **80건에서 경고하고 100건까지 허용합니다.** 101번째 신규 요청은 가장 오래된 건이 24시간을 채울 때까지 보류됩니다. 자정에 일괄 초기화하지 않습니다.

| 구분 | 집계 기준과 1건의 의미 |
|---|---|
| 원문 검토 | OAuth 중앙 사용자 ID별 100건. 처음 연 관보 작업 ID 하나가 1건입니다. 직접 이미지 열기도 포함합니다. 같은 작업의 다른 쪽, 이미지, 새로고침, 로그아웃 후 재방문은 추가로 세지 않습니다. 서로 다른 시험본·재처리본은 작업 ID가 다릅니다. |
| 관보 준비 | 도구 계정 전체 100건. `fetch`·`scheduled`·`local`이 함께 사용합니다. 정호·별권은 PDF별 1건입니다. 시험 수집과 강제 재다운로드도 포함합니다. 통상적인 중복 건너뛰기는 차감하지 않습니다. |
| 실제 게시 | 도구 계정 전체 100건. 검토 확인값을 통과한 `publish` 한 번이 1건입니다. 한 번에 선택한 쪽 수와 무관합니다. 직전 성공과 확인값이 같은 중복 요청은 생략합니다. `plan`·`check`는 게시 한도를 쓰지 않습니다. |

예약 작업과 셸 명령에는 웹 로그인 주체가 없어 도구의 한도를 공유합니다. 준비와 게시는 독립적으로 계산합니다. 작업을 허용한 뒤 다운로드·전사·게시가 실패해도 그 시도는 남습니다. 웹에서 한도를 넘으면 HTTP 429와 `Retry-After` 헤더를 반환합니다. 셸 작업은 남은 초를 알리고 종료합니다. 여러 권을 받다가 한도에 도달하면 이미 받은 권을 먼저 처리합니다. 나머지는 시간이 지난 뒤 같은 날짜로 다시 실행하세요.

검토 사용량은 로그인한 화면에 표시합니다. 준비·게시 사용량은 Windows에서 `.\Toolforge.ps1 @tf -Action Quota`로 작업을 실행하고 출력된 작업 이름을 `-Action Logs -Job`에 넣어 확인합니다. 리눅스 셸에서는 7절 함수로 `kg_job quota quota`를 실행합니다.

`kogwanbo-data/usage/`에 최근 접수 시각과 검토 작업 ID를 기록합니다. 사용자별 파일명에 중앙 ID의 SHA-256 값을 사용합니다. 이 값은 익명성을 보장하지 않습니다. 원문·비밀번호·OAuth 토큰은 이 기록에 넣지 않습니다. 만료 항목은 다음 접근 때 정리합니다. 공유 저장소를 유지하면 재시작 후에도 한도가 이어집니다. 첫 실행 시 기존 작업의 완료 시각과 마지막 게시 시각을 사용해 가능한 범위에서 최근 24시간을 복원합니다. 이전 버전에서 기록하지 않은 실패나 같은 작업의 과거 게시 횟수는 복원할 수 없습니다.

### 6.5 짧은 시간에 몰리는 요청과 운영 한계

아래 분당 값은 KoGwanbo 웹에 추가한 기본값입니다. 앞의 24시간 작업 한도와 독립적입니다.

| 최근 60초 동안의 요청 | 한도 |
|---|---|
| 로그인 시작 / 콜백 / 미인증 검토 요청 | 웹 프로세스 전체에서 각각 20 / 30 / 60회 |
| 공개 현황 | 웹 프로세스 전체 240회. 별도 상태 확인 경로 `/healthz`는 10초에 한 번만 저장소를 점검해 응답을 재사용 |
| 로그인한 검토 요청 | 중앙 ID당 120회. 그중 이미지 생성은 최대 30회 |
| 동시 처리 | 웹 프로세스에서 OAuth 교환 1건과 원본 렌더링 1건까지 각각 허용. 이미 처리 중인 같은 종류의 요청은 429로 응답 |

- 로그인 시도는 10분 안에 한 번만 사용할 수 있습니다. 세션은 30분간 사용하지 않거나 발급 후 12시간이 지나면 만료됩니다. 계정당 최대 10개, 전체 최대 5,000개입니다. 세션 쿠키는 HTTPS에서만 전달되며 `HttpOnly`와 `SameSite=Lax`를 사용합니다.
- **웹 인스턴스 1개와 Gunicorn 워커 1개**를 유지하세요. 로그인 상태와 분당 제한은 프로세스 메모리에 있습니다. 재시작하면 다시 로그인해야 합니다. 여러 워커를 쓰려면 로그인 상태와 분당 제한도 공유 저장소로 옮겨야 합니다.
- 공개 화면은 `overview.json`에 미리 생성한 누적 집계와 최근 100건만 표시합니다. 서버 캐시 60초와 브라우저 캐시 30초 때문에 변경 반영에 시간이 걸립니다. 원문과 검토 정보는 캐시를 허용하지 않습니다. 이미지 HEAD 요청은 PDF를 렌더링하지 않습니다.
- 전달된 IP 헤더를 사용자 식별에 사용하지 않습니다. 로그인 전에는 공통 한도를 쓰므로 요청이 집중되면 정상 방문자도 기다릴 수 있습니다. 이 제한으로 네트워크 수준의 DDoS를 차단할 수는 없습니다. 서비스 가용성이 떨어지면 [Toolforge 지원](https://wikitech.wikimedia.org/wiki/Help:Cloud_Services_communication)을 요청하세요.
- 웹과 작업이 같은 Toolforge 계정에서 실행됩니다. 프로세스가 불필요한 환경 변수를 제거해도 도구 유지관리자와 같은 계정의 다른 프로세스까지 격리하지는 못합니다. 게시가 필요할 때만 봇 키를 설정하고 유지관리자 권한을 최소화하세요. 콜백의 전체 URL, 쿠키, 요청 헤더가 로그나 오류 보고서에 남지 않도록 운영 설정도 확인하세요.

## 7. 수동 명령으로 배포하거나 특정 권만 처리하기

PowerShell 보조 스크립트 대신 사용할 수 있는 절차입니다. 이미 실행한 단계는 반복하지 마세요. Windows에서 `ssh my-shell-name@login.toolforge.org`로 접속한 뒤 다음과 같이 실행합니다.

```bash
become kogwanbo
toolforge build start https://gitlab.wikimedia.org/toolforge-repos/kogwanbo.git --ref main
toolforge build show
```

빌드 성공 후, 도구 계정 셸에서 함수를 한 번 정의합니다. SSH를 다시 연결했다면 IMG와 함수도 다시 정의합니다.

```bash
IMG=tool-kogwanbo/tool-kogwanbo:latest
kg_job() {
    local name="kg-$1-$(date +%s)"
    shift
    echo "$name"
    toolforge jobs run "$name" --image "$IMG" --mount=all --command "kg $*" --mem 2Gi --cpu 1 --wait 1800 --retry 0
    toolforge jobs logs "$name"
}
```

이 함수는 공백이 없는 인수를 사용합니다. 각 명령의 결과를 확인하고 다음 단계로 넘어갑니다.

```bash
kg_job setup setup
kg_job sample fetch 2026-12-17 --limit 6 --ocr off
toolforge webservice buildservice start --mount=all
kg_job volume fetch 2026-12-16 --volume 별권1권
kg_job status list
```

정기 수집은 원하는 경우에만 아래 명령으로 등록합니다.

```bash
toolforge jobs run kg-daily --image "$IMG" --mount=all --command 'kg scheduled' --mem 2Gi --cpu 1 --retry 0 --timeout 14400 --schedule '@daily'
```

## 8. PDF를 직접 전달하기

전자관보의 해외 접속 제한, 화면 개편, 과거 관보 등으로 자동 수집이 어려우면 원본을 직접 전송할 수 있습니다. 셸 계정으로 접속한 후 도구 계정으로 파일을 넘깁니다. 아래 예는 제21385호를 사용합니다. 파일명은 중복되지 않게 정하세요.

**Windows PowerShell**에서 실행합니다.

```powershell
scp .\sample.pdf my-shell-name@login.toolforge.org:kg-21385.pdf
ssh my-shell-name@login.toolforge.org
```

**로그인한 개인 셸**에서 원본을 도구 계정에 전달합니다. 기존 파일을 덮어쓰지 않도록 새 파일명으로 진행합니다.

```bash
chmod 600 ~/kg-21385.pdf
cat ~/kg-21385.pdf | become kogwanbo sh -c 'umask 077 && set -C && cat > "$HOME/kogwanbo-data/inbox/issue-21385.pdf"'
sha256sum ~/kg-21385.pdf
become kogwanbo
sha256sum ~/kogwanbo-data/inbox/issue-21385.pdf
```

두 해시가 같아야 합니다. 앞서 Setup을 실행해 inbox가 있어야 합니다. 7절의 IMG와 kg_job 함수를 다시 정의한 다음 아래 명령을 실행합니다.

```bash
kg_job local local 2026-12-17 issue-21385.pdf --number 21385 --source 'https://gwanbo.go.kr/ezpdf/customLayout.jsp?contentId=I0000000000000001797314643941000'
```

다른 PDF는 실제 발행일·호수·권명·출처를 확인해 바꿉니다. 세로쓰기 자료를 시험하려면 `--ocr always --lang kor_vert+chi_tra_vert --psm 5 --limit 2`를 추가합니다. 대형 스캔 일괄 처리 전 PDF 안의 단과 글자 방향을 확인하세요.

## 9. 검토와 위키 게시

**이 단계는 Toolforge 배포와 별개입니다.** [공용 봇 승인](https://commons.wikimedia.org/wiki/Commons:Bots/Requests)과 [한국어 위키문헌 봇 등록 절차](https://ko.wikisource.org/wiki/위키문헌:봇)를 확인하고 해당 작업에 필요한 승인을 받은 뒤 공개하세요. [행정안전부 전자관보 저작권 정책](https://gwanbo.go.kr/user/info/copyright.do)과 [공용 라이선스 기준](https://commons.wikimedia.org/wiki/Commons:Licensing)에 따라 한국·미국에서의 근거와 제3자 자료, 개인정보를 PDF 전체에서 확인합니다. 일부 쪽만 선택해도 PDF 전체가 공개됩니다.

### 초안 교열

도구 계정에서 7절의 함수를 정의한 뒤 `kg_job status list`를 실행합니다. 해당 작업의 실제 폴더로 이동하지 않아도 아래와 같이 편집할 수 있습니다.

```bash
ID=실제16자리작업ID
D=$(find "$HOME/kogwanbo-data/work" -type d -name "draft-$ID" -print -quit)
test -n "$D" && printf '%s\n' "$D"
```

올바른 경로가 출력된 경우에만 다음 단계로 진행합니다.

```bash
less "$D/review.tsv"
nano "$D/commons.wiki"
nano "$D/index.wiki"
nano "$D/pages/0006.json"
kg_job plan plan "$ID" --pages 6
```

공용 설명의 라이선스 주석은 검토한 실제 틀과 근거로 교체합니다. 색인의 링크와 쪽 번호를 확인합니다. 쪽 JSON은 header, body, footer를 편집하고 따옴표와 줄바꿈의 JSON 표기를 유지합니다. quality는 1입니다. 원문 보존용 pdf_text, ocr_text는 수정하지 않습니다. main.wiki는 교정 후 사용할 일반 문서 초안입니다.

### 봇 계정 연결

[특수:봇 비밀번호](https://ko.wikisource.org/wiki/특수:봇비밀번호)에서 해당 계정에 필요한 편집·새 문서 생성·파일 업로드 권한을 부여합니다. 같은 계정으로 양쪽 위키에서 로그인할 수 있어야 합니다. 개인 로그인 비밀번호를 사용하지 않습니다. 다음 명령마다 숨긴 입력창이 뜹니다.

```bash
# 6.3절의 kg_set_var 함수를 현재 셸에 먼저 정의합니다.
kg_set_var KG_BOT_USER
kg_set_var KG_BOT_SUFFIX
kg_set_var KG_BOT_PASSWORD
```

예를 들어 봇 로그인 이름이 `ExampleBot@KoGwanbo`라면 차례대로 `ExampleBot`, `KoGwanbo`, 발급받은 봇 비밀번호만 입력합니다. 환경 변수는 도구 전체에 전달되므로 도구 유지관리자에게만 접근을 허용하세요. 새 작업에서 Pywikibot 설정은 임시 디렉터리에 생성됩니다. 명령·저장소·로그에 비밀번호를 넣지 않습니다.

### 온라인 확인과 게시

```bash
kg_job check check "$ID" --pages 6
```

공용의 동명 파일·동일 해시, 기존 색인과 페이지를 확인합니다. 다른 이름으로 같은 PDF가 있으면 정지합니다. 기존 파일의 판본을 확인하고 manifest.json의 commons와 index, main.wiki의 index 파일명을 맞춥니다. 동일 호수의 다른 스캔본도 수동으로 검색하세요.

다음은 **실제로 공개하는 명령**입니다. 아래 확인값 자리를 방금 출력된 16자리 값으로 바꿉니다. 변경한 자료나 선택 범위가 있으면 check를 다시 실행합니다.

```bash
kg_job submit publish "$ID" --pages 6 --confirm 실제확인값
```

범위는 `--pages 4,6-9`처럼 지정합니다. PDF와 색인만 먼저 올리려면 plan, check, publish 모두 `--pages 6` 대신 `--index-only`를 씁니다. 기존 페이지 내용은 유지합니다. 공용에 업로드된 파일이 위키문헌에 아직 반영되지 않으면 중단될 수 있습니다. 이미 올린 파일·색인을 확인한 뒤 다시 check부터 실행합니다. 일부 성공한 편집은 자동 취소되지 않습니다.

## 10. 운영 점검과 업데이트

| 현상 | 확인 및 조치 |
|---|---|
| SSH 로그인 실패 | UNIX 셸 이름, 공개 키 등록 위치와 `-IdentityFile`을 확인합니다. |
| 빌드 실패 | 공개 HTTPS Git URL, main 브랜치, 최상위 파일, `toolforge build logs`를 확인합니다. |
| Chromium 실행 실패 | Setup 로그에서 브라우저 다운로드와 누락된 공유 라이브러리를 확인합니다. 의존성은 project.toml에서 수정 후 재빌드합니다. |
| 한국어 OCR 누락 | Doctor 로그, tesseract-ocr-kor와 TESSDATA_PREFIX를 확인합니다. 이미 보류된 권은 `--edition 2`로 다시 처리합니다. |
| 웹 503 또는 공개 집계가 오래됨 | 웹과 작업의 `--mount=all`, `$HOME/kogwanbo-data/records`, `overview.json`을 확인합니다. 필요하면 Snapshot을 실행하고 캐시 갱신을 기다립니다. |
| 검토 화면 404 | 세 OAuth 변수, 콜백 주소와 실제 도구 주소, 허용 목록의 숫자 형식, 웹 재시작을 확인합니다. |
| 인증 후 403 | 6.3절에서 본인의 중앙 사용자 ID를 확인하고 검증된 ID만 허용합니다. |
| 콜백 400 또는 502 | 같은 브라우저에서 10분 안에 로그인을 다시 시작합니다. 앱의 비밀키와 콜백 주소, 워커 수를 확인합니다. 콜백 URL은 공유하지 마세요. |
| 429 또는 작업 한도 도달 | 화면이나 작업 로그에 나온 초만큼 기다립니다. 수동 반복 요청과 자동 무한 재시도를 피하세요. |
| 이름이 같은 작업이 이미 있음 | `toolforge jobs list`로 활성 상태를 먼저 확인합니다. kg-daily 중복 등록은 피합니다. |
| 휴간과 조회 오류 구분 필요 | 전자관보의 일자별 화면에서 확인합니다. 미확인 날짜를 자동으로 휴간 처리하지 않습니다. |
| 저장량이 늘어남 | `du -sh "$HOME/kogwanbo-data/"*`로 확인합니다. 원본·교정본을 자동 삭제하지 않습니다. |

새 코드로 갱신할 때는 2~3절을 다시 진행하고 기존 웹 서비스는 `-Action RestartWeb`으로 재시작합니다. 이미지가 바뀌면 브라우저 버전도 바뀔 수 있어 Setup을 다시 실행합니다. 예약 작업이 이전 이미지에 고정되어 있으면 kg-daily만 확인 후 재등록합니다. 원본과 작업 기록은 Git과 별도로 보관하며 배포 시 지우지 않습니다. 기존 0.1.0 결과는 자동 이관되지 않습니다.

### 공식 참고 자료

- [Wikimedia API 인증과 OAuth 2.0 등록](https://www.mediawiki.org/wiki/Wikimedia_APIs/Authentication)
- [MediaWiki OAuth 사용자 프로필과 중앙 사용자 ID](https://www.mediawiki.org/wiki/OAuth/For_Developers)
- [Toolforge 시작과 SSH 접속](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Quickstart)
- [Build Service와 시스템 패키지](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Build_Service)
- [작업 실행과 예약](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Jobs_framework)
- [환경 변수 관리](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Envvars_Service)
- [파일 전송과 권한](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Managing_and_sharing_files)
- [Pywikibot 봇 비밀번호 설정](https://www.mediawiki.org/wiki/Manual:Pywikibot/BotPasswords)

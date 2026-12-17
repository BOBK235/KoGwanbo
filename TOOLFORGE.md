# KoGwanbo 0.3.0 운영

**신규 배포와 0.2.1 업데이트는 [OAUTH.md](OAUTH.md)를 따르세요.** 메타위키 앱 등록부터 소스 전송, 빌드, 키 교체, 연속 작업자 실행 및 웹 시작까지 포함합니다. 아래는 운영 중 참고하는 도구 계정의 Bash 명령입니다. 예시 도구명은 kogwanbo입니다.

## 웹과 작업자

| 구성 | 담당 | 인증과 저장 |
|---|---|---|
| web | 홈페이지, 내 작업함, 권리·개인정보 확인, 게시 스레드 1개 | 세션·접근 토큰은 프로세스 메모리에 한정 |
| kgworker | 사용자별 다운로드 대기열, 전사, 만료 자료 정리 | 공유 폴더 web-v1을 사용하며 사용자 토큰을 전달받지 않음 |
| kg | 기존 운영자 CLI 수집·전사·점검·별도 게시 | records와 work, 별도 운영자 봇 계정 |

웹 인스턴스와 웹 워커는 각각 1개입니다. 수집도 연속 작업자 1개만 실행하세요. 모든 작업에 `--mount=all`이 필요합니다. Toolforge의 공유 경로 `~/kogwanbo-data`는 public_html 안에 두지 않습니다. 웹 개인 자료는 `web-v1/documents`에 있고 접수 이력은 `web-v1/queue.json`에 있습니다. 실행 중 잠금 파일이나 대기열을 지우지 마세요.

웹의 `/`는 운영자용 원본과 분리한 집계만 표시합니다. `/my`는 모든 로그인 사용자의 개인 작업함입니다. `/review`는 운영자의 기존 자료 대조용입니다. 운영자가 필요한 경우에만 `toolforge envvars create KG_ADMIN_USER_IDS`를 실행해 쉼표로 구분한 검증된 위키미디어 중앙 ID 전체를 입력하고 웹을 재시작합니다. 일반 사용자의 웹 신청에 이 값은 필요하지 않습니다.

### 상태와 로그

```bash
toolforge build show
toolforge webservice status
toolforge jobs list
toolforge jobs show kg-web-worker
toolforge jobs logs kg-web-worker
toolforge webservice buildservice logs
du -sh ~/kogwanbo-data/*
```

웹이나 작업자 재시작 전 진행 중인 작업을 확인합니다. 웹이 중단되면 진행 중이던 게시 요청이 자동으로 재전송되지 않습니다. 게시 실패는 실제 위키에서 결과를 먼저 확인한 뒤 같은 작업에서 새 미리보기로 재신청합니다. 수집 작업자는 다시 시작할 때 이전 수집 중단 건을 정리합니다. 운영 중 수집 작업자가 중지되면 24시간이 지난 원본의 웹 접근은 차단되지만 저장소 정리는 재가동 이후에 이루어집니다.

## 별도 운영자 CLI

웹 사용자가 입력하는 작업 번호와 아래 CLI의 작업 번호는 서로 바꿔 쓸 수 없습니다. CLI는 웹 신청자별 한도와 독립적으로 준비·게시 각각 도구 계정 전체 최근 24시간 100건을 적용합니다. 명령을 반복할 때 같은 이름이 있으면 작업 이름을 바꾸세요.

### 수집과 이력

```bash
toolforge jobs run kg-manual-030 --image tool-kogwanbo/tool-kogwanbo:latest --mount=all --command "kg fetch 2026-12-17 --volume 정호" --mem 2Gi --cpu 1 --retry 0 --wait 1800
toolforge jobs logs kg-manual-030
```

```bash
toolforge jobs run kg-list-030 --image tool-kogwanbo/tool-kogwanbo:latest --mount=all --command "kg list" --mem 2Gi --cpu 1 --retry 0 --wait 1800
toolforge jobs logs kg-list-030
```

예약 수집이 필요하고 이전 예약이 없을 때만 다음 명령을 실행합니다. 한국 시간 전날의 발행분이 대상입니다. 예약 작업은 위키 편집을 실행하지 않습니다.

```bash
toolforge jobs run kg-daily --image tool-kogwanbo/tool-kogwanbo:latest --mount=all --command "kg scheduled" --mem 2Gi --cpu 1 --retry 0 --timeout 14400 --schedule '@daily'
```

### 직접 보유한 PDF

도구 계정이 읽을 수 있는 적법한 원본만 `~/kogwanbo-data/inbox/issue-21385.pdf`에 넣습니다. 아래 주소의 식별자를 실제 원문 식별자로 바꾸세요. 원문 주소와 전사 설정이 바뀌면 작업 ID도 달라집니다. 기존 작업을 계속 검토하려면 원래 ID를 사용하세요.

```bash
toolforge jobs run kg-local-030 --image tool-kogwanbo/tool-kogwanbo:latest --mount=all --command "kg local 2026-12-17 issue-21385.pdf --number 21385 --source https://gwanbo.go.kr/ezpdf/customLayout.jsp?contentId=I000000000000" --mem 2Gi --cpu 1 --retry 0 --wait 1800
```

웹에서는 임의 URL이나 사용자 PC 파일을 받지 않습니다. 발행일·권명으로 지정한 전자관보 원본만 수집합니다.

### 운영자 명의의 수동 게시가 필요한 경우에만

이 기능은 웹 OAuth 게시와 독립적입니다. [공용 봇 정책](https://commons.wikimedia.org/wiki/Commons:Bots), [위키문헌 봇 안내](https://ko.wikisource.org/wiki/위키문헌:봇), [공용 라이선스 정책](https://commons.wikimedia.org/wiki/Commons:Licensing)을 확인하세요. 공동 웹 도구에 봇 비밀키를 상시 보관하지 않는 편이 안전합니다. 같은 도구의 유지관리자는 도구 계정 권한으로 저장소와 설정에 접근할 수 있습니다.

1. 목록에 표시된 작업 폴더에서 `commons.wiki`와 `index.wiki`를 확인하고 전체 PDF의 권리·개인정보, 선택한 `pages/NNNN.json`의 본문과 머리말·꼬리말을 검토합니다. 공용 설명의 임시 주석을 실제 저작권 근거와 라이선스 틀로 바꿉니다.
2. 아래 예시의 `0123456789abcdef`를 실제 운영자 작업 ID로 바꿉니다. 색인까지만 생성하려면 세 명령 모두 `--pages 6`을 `--index-only`로 바꿉니다.
3. `kg plan`은 오프라인 점검입니다. `kg check`와 `kg publish`만 Pywikibot의 봇 비밀번호를 사용합니다. 필요한 경우 [봇 비밀번호](https://ko.wikisource.org/wiki/특수:봇비밀번호)를 발급해 Toolforge의 KG_BOT_USER, KG_BOT_SUFFIX, KG_BOT_PASSWORD를 각각 숨김 입력으로 설정합니다. 비밀값을 명령 인수에 넣지 않습니다.

```bash
toolforge jobs run kg-plan-030 --image tool-kogwanbo/tool-kogwanbo:latest --mount=all --command "kg plan 0123456789abcdef --pages 6" --mem 2Gi --cpu 1 --retry 0 --wait 1800
toolforge jobs logs kg-plan-030
```

```bash
toolforge jobs run kg-check-030 --image tool-kogwanbo/tool-kogwanbo:latest --mount=all --command "kg check 0123456789abcdef --pages 6" --mem 2Gi --cpu 1 --retry 0 --wait 1800
toolforge jobs logs kg-check-030
```

다음 명령은 **실제 공개 게시**입니다. check에서 나온 확인값을 입력하세요. 쪽 범위나 전사문을 바꿨다면 check를 다시 실행합니다.

```bash
toolforge jobs run kg-submit-030 --image tool-kogwanbo/tool-kogwanbo:latest --mount=all --command "kg publish 0123456789abcdef --pages 6 --confirm 실제확인값" --mem 2Gi --cpu 1 --retry 0 --wait 1800
```

# 테스트와 소스 검증

[문서 홈](../README.md) · [이번 패키지의 실제 결과](TEST_REPORT.md)

## 환경

AI불씨 P0의 독립 검사: `python scripts/validate_aispark_p0.py`.
이벤트 루프·의존성 제한은 `NOT_RUN`으로 남기며 유료 API를 호출하지 않습니다.
[2026-12-02 구현 범위와 실제 검증 결과](AISPARK_P0_20261202.md)를 함께 확인하세요.

Python 3.11 이상으로 만든 별도 가상환경에서:

```bash
python -m pip install -r requirements-dev.txt
python scripts/build_previews.py
```

운영 서버를 테스트 대상으로 쓰지 않습니다. 테스트는 임시 DB와 합성 입력을 사용합니다. `app.main`의 모듈 import는 기본 앱의 데이터 폴더를 생성할 수 있으므로, 빈 소스 작업 복사본에서 실행하거나 `HUB_DATA_DIR`을 테스트 전용 경로로 설정하세요. CI는 `artifacts/runtime-data`를 사용하며 이 폴더는 소스·검증 artifact에 포함하지 않습니다.

전체 호환성 회귀의 기본 환경은 `HUB_AI_PROFILE=legacy`입니다. Odyssey 검사는 fixture 안에서 `odyssey_openai`를 명시하고 종료 후 복원합니다. 운영 서비스의 프로필·키·데이터 경로를 테스트 셸에 그대로 가져오지 마세요.

Windows에서는 UTF-8 텍스트 처리를 위해 필요하면 `$env:PYTHONUTF8='1'`을 지정합니다. CI에는 이 환경 변수가 설정되어 있습니다.

## 검사별 명령

| 검사 | 명령 | 무엇을 확인하는가 |
|---|---|---|
| 저장소 | `python scripts/check_repo.py` | 필수 파일, 소스 경로·대표 비밀정보 패턴, UTF-8/JSON/Python 문법, 버전, 상대 문서 링크 |
| 스테이징 | `python scripts/check_repo.py --staged` | Git index의 실제 새 내용에 운영 파일·키가 포함되는지 보조 검사 |
| 서버·패키징 | `python -m pytest -q` | 기존 서버·완료 권한과 추가 소스 ZIP 정책 |
| 관리자 키 | `python -m pytest -q tests/test_admin_key.py` | 8자 경계·기존 키 폐기·세션/표시 권한·재시작·환경 변수 우선순위 |
| 실제 HTTP | `python scripts/live_smoke.py` | 별도 Uvicorn 프로세스를 루프백 HTTP로 호출 |
| UI | `python scripts/browser_smoke.py` | 클라이언트·관리자 데모 UI |
| 관리자 키 UI | `python scripts/admin_key_browser.py` | 관리자 설정의 8자 입력 제한·확인·409 오류·재로그인 (합성 인증) |
| 할 일 UI | `python scripts/todo_regression.py` | 일~토·주간 이동·완료·확대·관리자 데모 동기화 |
| 완료 통신 모의 | `python scripts/todo_transport_regression.py` | 실제 클라이언트 코드 + 모의 HTTP/WS의 충돌·실패·타임아웃 |
| 크기 회귀 | `python scripts/preview_regression.py --seconds 65` | 관리자 미리보기 크기 유지·리사이즈·탭 왕복 |

브라우저 검사에는 Chromium이 필요합니다.

```bash
python -m playwright install chromium
# Linux의 시스템 라이브러리도 필요한 환경:
python -m playwright install --with-deps chromium
```

시스템 Chromium을 사용할 때는 `CHROMIUM_PATH`를 실제 실행 파일로 지정할 수 있습니다. 기본적으로 기존 시스템 Chromium/Chrome을 찾거나 Playwright의 브라우저를 사용합니다.

완료 통신 모의 검사는 각 시나리오에서 `about:blank`로 이동한 뒤 새 fixture 문서를 주입하여 이전 시나리오의 타이머·리스너·전역 상태가 남지 않도록 분리했습니다. 앱 코드가 아니라 테스트 실행 환경을 정리하는 변경입니다.

## 출력 파일

원본 결과는 **`artifacts/test-results/`**, 검사 중 화면 캡처는 **`artifacts/screenshots/`**로 보냅니다. 두 폴더는 Git과 소스 ZIP에서 제외합니다. `docs/TEST_REPORT.md`에는 검토한 결과만 요약합니다.

```bash
python -m pytest -q --junitxml=artifacts/test-results/backend.xml
python scripts/check_repo.py --json artifacts/test-results/repository.json
```

JUnit·디버그 로그는 커질 수 있고 요청 내용 등을 포함할 수 있으므로 기본 소스 배포에 넣지 않습니다. README 이미지가 필요하면 `python scripts/capture_docs.py`로 합성 데이터 화면 세 장을 `docs/assets/`에 생성합니다. 운영 화면은 캡처하지 않습니다.

## GitHub Actions

`.github/workflows/ci.yml`에는 다음 작업을 정의했습니다.

- Ubuntu Python 3.11/3.13/3.14, Windows Python 3.12에서 서버·패키징 테스트와 HTTP 스모크. Windows portable 목록에도 Personal Agent·권한·예산·입력·음성 회귀를 포함합니다.
- Ubuntu Chromium에서 UI·완료 통신 모의·65초 미리보기 회귀 및 음성 → 에이전트 lifecycle 모의 검사. Node VM 검사는 같은 production JavaScript의 GET-only 재연결·상태 전환을 별도로 검사합니다.
- Docker Compose 설정 검사, 이미지 빌드, 비루트 프로세스·health endpoint 검사.

`.github/workflows/source-archive.yml`은 수동 실행으로 소스 ZIP과 체크섬을 생성합니다. 배포·Release 생성·원격 서버 변경은 하지 않습니다. 최초 업로드 후 실제 Actions 실행 결과를 확인해야 합니다.

Actions는 공식 저장소의 커밋 SHA에 고정하고 `contents: read`, checkout 자격 증명 비지속 옵션을 사용합니다. 워크플로는 GitHub-hosted runner를 대상으로 작성했습니다. Enterprise/self-hosted 환경의 별도 정책·호환성은 확인하지 않았습니다.

## 결과 해석

Chromium `set_content` 검사는 실제 배포 서버에 브라우저를 접속시키는 E2E 검사가 아닙니다. 통신 모의 검사는 실제 LAN을 시험한 것이 아니며, 루프백 HTTP도 iPad/Safari를 시험한 것이 아닙니다. Docker CI 정의가 있는 것과 로컬에서 Docker를 실제 실행한 것은 구분합니다.

실기기에서는 첫 연결, 세션 만료, Safari 가로/세로·홈 화면, Wi-Fi 끊김·복구, 서버 재시작, 장시간 사용, 실제 백업 복원, 사용할 NAS의 ACL을 별도로 확인하세요.


## 0.1.2 추가 검사

```bash
python scripts/all_tasks_regression.py
python scripts/all_tasks_transport_regression.py
```

새 위젯과 관리자에서 640개를 끝까지 탐색하는 UI 검사, 10,000개 공통 정렬 검사, 서버 스냅샷의 301/640/10,000개 무잘림 검사, 소스 업데이트 도구의 충돌/롤백 보호를 포함합니다. [현재 통합 검증](TEST_REPORT.md)를 확인하세요.

## 0.1.4 LLM 테스트
```bash
python -m pytest -q tests/test_llm.py
python scripts/llm_regression.py
```
탐색이 제한된 시험 환경에서는 `HUB_BROWSER_BRIDGE=1`을 명시하여 set_content + Python HTTP 브리지를 사용합니다. 그 경우 브라우저 WS는 모의이며, backend HTTP는 실제 루프백입니다. 실제 모델 추론은 하지 않고 테스트 응답만 사용합니다. 정상적인 배포 환경에서는 해당 환경변수 없이 직접 localhost 탐색으로 시험합니다.

## LLM 클라이언트 위젯

```bash
python -m pytest -q tests/test_llm_display.py
python scripts/llm_widget_regression.py
python scripts/llm_widget_live.py
```

마지막 검사는 이 환경에서 직접 Chromium 루프백 탐색이 차단되어 명시적 HTTP 브리지를
사용합니다. 실제 HTTP/API/SQLite + 모의 LLM, 브라우저 WS 이벤트 주입이며 물리 LAN 검사가 아닙니다.
[현재 통합 검증](TEST_REPORT.md)

## 소비기한 알리미 회귀

위의 오프라인 환경과 테스트 전용 데이터 경로를 사용합니다. 기존 운영 설정과 API 키를
읽거나 전달하지 않습니다. 아래 명령은 재현 절차이며 통과 여부는 해당 실행 결과로 확인합니다.

```bash
python scripts/build_previews.py
python -m pytest -q tests/test_food.py tests/test_food_protocol.py tests/test_food_commands.py tests/test_food_agent.py tests/test_stt_accuracy.py tests/test_personal_agent_benchmark_runtime.py --junitxml=artifacts/test-results/food.xml
node scripts/food_expiry_regression.js
python scripts/food_expiry_browser.py
```

서버 검사는 관리자 CRUD, 표시 배치 opt-in, 입력 검증, 지난 날짜 보존, 중복 요청,
낡은 버전 거부, 승인 트랜잭션·롤백·재시작, source-only 음성 슬롯과 모의 전사 전달을
확인합니다. 과거 식품 조회와 파생 결과의 표시 권한도 현재 DB와 대조합니다.

Node 검사는 실제 위젯/편집기 JavaScript에 합성 DOM·HTTP를 연결합니다. 173개 항목의
끝까지 탐색, 3열 순서, 날짜 강조, 입력 보존, 타임아웃 동일 ID 재시도, 409 충돌 후
명시적 새로고침, 401 인증 만료와 문자열 이스케이프를 검사합니다. Chromium 검사는
1440/768/390px 관리자 폼과 4×2/확대 위젯을 합성 fixture로 렌더링합니다. 브라우저
시작이 차단된 환경에서는 Node 통과와 Chromium 미실행을 구분합니다.

새 어댑터의 벤치마크 연결은 검토된 타입·테스트 DB 경로·고정 시계와 미승인 변경 탐지를
검사합니다. 기존 외부 데이터셋이나 정답·projection·채점 기준을 변경하지 않습니다.
신규 회귀 뒤 전체 pytest, 저장소/벤치마크 정책, 기존 HTTP와 브라우저 회귀도 실행합니다.

## OpenAI Personal Agent 오프라인 회귀

별도 테스트 환경과 합성 입력만 사용합니다. 아래 명령은 실행 절차이며 실기기·유료 API·운영 배포를 검증했다는 기록이 아닙니다. 일반 회귀에서는 `OPENAI_API_KEY`, `HUB_OPENAI_API_KEY`를 전달하지 않고, `HUB_PERSONAL_AGENT_ENABLED`, `HUB_OPENAI_ENABLED`, `HUB_OPENAI_AUDIO_ENABLED`를 `false`로 둡니다. `HUB_RUN_LIVE_OPENAI_TESTS=1`을 설정하지 않습니다. 테스트 내부에서 필요한 정책과 응답만 모의로 설정합니다.

```bash
python -m pytest -q tests/test_personal_agent.py tests/test_agent_adapter_safety.py tests/test_agent_budget_safety.py tests/test_agent_grounding_safety.py tests/test_agent_ingress.py tests/test_agent_speech_safety.py tests/test_agent_visibility.py --junitxml=artifacts/test-results/personal-agent.xml
node scripts/agent_speech_transport_regression.js
python scripts/agent_speech_browser.py
```

검증 범위는 동일 요청의 동시 실행·재시작·오디오 중복 방지, 사용량 누락/오류/취소의 미정 비용 유지, 정확한 대상 그라운딩, 관리자 승인·UoW 롤백, 알람 회차 ID/version 고정, 공유 메모 변경 후 표시 재검사와 소유자별 음성 결과입니다. 이벤트 루프와 `asyncio.to_thread`는 실제 비동기 동작을 유지합니다.

Node 검사는 브라우저 없이 실행하며 production JS + 합성 DOM/API/timer를 사용합니다. 별도 npm 설치는 필요하지 않습니다. Chromium 검사는 같은 JS의 렌더링을 `set_content` fixture로 확인합니다. 어느 검사도 마이크·OpenAI·실제 LAN을 사용하지 않습니다. 브라우저 실행이 환경 권한으로 막히면 통과로 기록하지 말고 CI나 허용된 검증 환경에서 별도로 실행합니다.

CI는 provider 키와 live-test 허용값을 비워 둡니다. 저장소에 별도 유료 opt-in 검사가 존재하더라도 표준 회귀에서는 실행하지 않습니다. 실제 호출은 비용·데이터 전송 동의와 별도 테스트 한도가 필요한 다른 검증 단계입니다.

## Odyssey PC 분리 회귀

위의 격리된 환경에서 실행합니다. 테스트 내부의 합성 키·음성·provider transport만 사용하며 실제 OpenAI·PC·SSH에 연결하지 않습니다.

```bash
python -m pytest -q tests/test_odyssey_agent.py tests/test_odyssey_backend.py tests/test_odyssey_ai_runtime.py --junitxml=artifacts/test-results/odyssey.xml
node scripts/odyssey_ui_regression.js
python scripts/runtime_browser.py
```

PC 설정이 켜진 채 남아 있어도 업로드·전사·에이전트 결과가 클라우드 전용 경로를 유지하는지, 비활성 정책·키 누락·예산 초과·공급자 실패가 PC 폴백을 일으키지 않는지 확인합니다. 이전 대기 작업의 무단 클라우드 전환, 전사 도중 에이전트 비활성화 후 명령 실행, 중복 과금도 검사합니다. 상태 조회·진단은 로컬 준비 조건만 확인하며 실제 공급자 성공을 주장하지 않습니다.

Node 검사는 LLM 탭을 열기 전 음성 전달, 읽기 전용 과거 이력, 새 요청의 Personal Agent 경로와 상태 문구를 검사합니다. Chromium 검사는 PC-free 진단의 표시·문자열 이스케이프·반응형 폭을 합성 fixture에서 확인합니다. 실제 Odyssey 배포와 PC 전원 종료 후 iPad 검증은 [운영 안내](ODYSSEY_OPENAI.md)의 별도 단계입니다.

## Personal Agent 정책 저장/예산 입력 회귀

```bash
python -m pytest -q tests/test_agent_policy_routes.py
node scripts/odyssey_ui_regression.js
python scripts/agent_policy_browser.py
```

관리자 정책 PUT의 FastAPI `Request` 바인딩, 관리자 인증/CSRF/Origin 거부, 숫자 예산·동의 저장, 음성 multipart 바인딩을 합성 환경에서 확인합니다. Node 검사는 검증 오류 422와 로그인 만료 401의 표시를 확인합니다. Chromium 검사는 실제 CSS 숫자 입력 너비와 화면 폭 1440/390px을 확인합니다. 실제 서비스의 쿠키·터널·OpenAI 키/권한 및 유료 호출은 검증하지 않습니다.

## GPT-Transcribe 호환·어휘·벤치마크 도구 회귀

```bash
python -m pytest -q tests/test_gpt_transcribe.py tests/test_transcription_hints.py tests/test_openai_stt_benchmark.py tests/test_agent_budget_safety.py tests/test_agent_policy_routes.py --junitxml=artifacts/test-results/gpt-transcribe.xml
node scripts/odyssey_ui_regression.js
```

위 검사는 합성 WAV, 모의 공급자 응답, 임시 DB로 동작합니다. urllib/httpx의 실제 multipart 직렬화, 새 `languages[]`/`keywords[]`, 구형 요청 형식 보존, 저장 모델·동의·예산 유지, duration 정산/미정 usage, 중복 호출 방지, 어휘 힌트의 메모 제외를 확인합니다. 새 모델 선택기는 위 Chromium 검사에도 포함됩니다. 실제 OpenAI 인식 품질·비용·지연을 측정한 결과가 아닙니다.

기존 외부 250문항 suite는 텍스트 명령 해석 평가이며 음성 인식 평가가 아닙니다. 새 [STT 비교 도구](GPT_TRANSCRIBE_BENCHMARK.md)는 별도 녹음/정답 manifest, 명시적 유료 실행, 독립 예산을 요구하며 생산 DB나 실제 할 일·일정 실행 경로에 접근하지 않습니다. 입력이나 키가 없으면 `NOT_RUN`으로 보고하고 API 요청을 하지 않습니다.

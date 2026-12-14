# Changelog

이 파일은 multi-agent-starter **패키지/배포**의 버전 이력이다.
**설치된 시스템의 동작** 변경 이력은 생성된 폴더의 `CHANGELOG.md`
(정본: `generator/templates/{claude,codex}/CHANGELOG.md`)를 참조한다.
형식은 [Keep a Changelog](https://keepachangelog.com/), 버전은 [Semantic Versioning](https://semver.org/lang/ko/)을 따른다.

## [4.0.0] - 2026-12-14

### Added
- **새 플러그인 `mah` (Claude Code 전용)** — 규칙과 코드를 플러그인 한 벌에만 둔다. 프로젝트에는
  `tasks/`, `_local/`, `.harness/manifest.json`, `CLAUDE.md` 관리 블록(28줄)만 남는다. 종전에는
  설치할 때마다 규칙 문서·어댑터·hook을 폴더에 복사해서 설치본마다 버전이 달라지고 현장에서 고친
  내용이 정본으로 돌아오지 않았다.
- **hook이 규칙을 강제한다** — 승인되지 않은 워커 호출, 예산 초과, 워커 CLI·MCP 직접 호출을
  거부한다. `log.md`에 `[VERIFICATION]`이 없으면 `status: done`으로 닫을 수 없고, `log.md`의 기존
  줄은 고치거나 지울 수 없다. 하네스 루트가 아닌 폴더에서는 python을 띄우지 않고 바로 통과한다
  (호출당 약 2ms).
- **명령 `mah`** — `init`(새 설치), `migrate`(레거시 설치본 이전, 기본 dry-run), `rollback`,
  `doctor`(점검, `--scan`으로 설치본 목록), `call`(외부 워커 호출), `task new`, `config show|validate`,
  `export`.
- **스킬 `mah:orchestrate`·`mah:admin`** — 오케스트레이션 규칙은 필요할 때만 로드된다. 본문 235줄에
  세부는 references 10개로 나눴다.
- **삭제 없는 이전** — `mah migrate`는 레거시 시스템 파일을 지우지 않고 `_local/legacy/`로 옮기고
  백업을 남긴다. Codex 하네스가 같은 폴더를 쓰는 경우 `_shared/`·`_templates/`·`AGENTS.md`·`.codex/`·
  `.mcp.json`은 한 바이트도 바꾸지 않는다.
- **워커 모델 핀 단일화** — Claude 워커 모델은 사용자 설정의 환경변수
  `CLAUDE_CODE_SUBAGENT_MODEL` 한 곳에서 정한다. 에이전트 정의와 문서에는 모델 ID를 두지 않는다.

### Fixed
레거시 런타임(`_shared/`, `multi-agent-starter`의 claude 템플릿 포함)의 결함을 고쳤다.
- 승인 게이트가 한글·공백·특수문자가 든 작업 폴더를 찾지 못하던 문제(현장 패치를 정본에 반영).
- 게이트가 허용할 때 `allow`를 내보내 권한 확인까지 건너뛰게 하던 문제. 이제 허용이면 아무것도
  출력하지 않는다.
- 디스패처 경로를 따옴표로 감싸면 게이트가 워커 호출로 인식하지 못하던 문제.
- 워커가 빈 출력으로 끝나도 성공으로 처리하던 문제. 이제 오류로 보고 폴백으로 넘어간다.
- 디스패처가 임시 파일을 남기던 문제, git 저장소가 아닌 폴더에서 codex CLI 폴백이 바로 죽던 문제.
- 불변식 검사가 대상 파일이 없을 때 통과로 판정하던 문제.

### Changed
- `multi-agent-starter` 플러그인은 유지보수만 한다. 새 설치와 기존 설치본 이전은 `mah`를 쓴다.
  codex·antigravity 템플릿과 `.codex-plugin`은 이번 릴리스에서 바꾸지 않았다.

## [3.9.0] - 2026-08-23

### Added
- **brief `@inline:` 전개 (3 flavor 공통)** — 디스패처(`call_worker.sh`)가 brief의
  `@inline: /절대/경로` 마커를 파일 전문으로 전개해 프롬프트에 포함시킨다(신규 헬퍼
  `_shared/adapters/expand_brief.sh`). 격리 cwd(`isolated_tmp`) 워커가 격리 밖 파일을
  read_file 하면 권한 프롬프트가 뜨고 비대화(no_tty) 실행이라 자동 거부로 죽는 문제
  (온디바이스 실측 2026-08-23)의 근본 해소 — 파일 접근 도구가 아예 불필요해진다.
  마커 없는 brief는 바이트 단위 무변경 경로. 실패는 백엔드 호출 전 명확히(파일 없음
  exit 6, 총량 512KB 초과 exit 7 — `EXPAND_BRIEF_MAX_BYTES`로 조정).
  task_dir 유도는 원본 brief 경로(`BRIEF_ORIG`) 기준으로 고정해 전개 시에도 불변.
- validate C1 필수 파일에 `_shared/adapters/expand_brief.sh` 추가.
- 오프라인 디스패처 테스트 `tests/dispatcher/test_inline.sh` (전개 도달·무마커 무변경·실패 경로).

## [3.8.0] - 2026-08-09

### Added
- **task 완료 시 볼트 자동 export (3 flavor 공통)** — 지침(`CLAUDE.md`/`AGENTS.md`) Task Lifecycle에
  10번 항목을 신설했다. task가 `done`이 되면 `_shared/adapters/export_to_vault.sh <task>`를 실행하고
  성공 시 `log.md`에 `[DECISION] 볼트 export: <inbox 경로>`를 남긴다. 볼트가 없거나 스크립트가 비0으로
  끝나면 **건너뛰고 그 사실만 보고**한다(fail-open — export 실패가 task 완료를 막지 않는다).
  종전엔 브리지 스크립트만 있고 트리거가 순수 수동이라, 볼트로 넘어가지 않은 산출물이 쌓였다.
- **설치 절차에 goal 요금가드 배선 확인 단계(5-3)** — `configure-multiagent` 스킬이 설치 직후
  `command -v coach`와 Stop 훅(`coach --hook`) 배선을 확인하고, 없으면 loadout guard 품목으로
  안내한다. **전역 `~/.claude/settings.json`에 이미 배선돼 있으면 폴더별 재설치 불필요**임을 명시.
  가드 자산의 정본은 loadout이므로 이 패키지는 자산을 배포하지 않고 확인 절차만 갖는다.

### Changed
- **claude flavor: strategist 슬롯의 기본이 "Orchestrator 직접 처리"로 승격** — claude-main 핀
  (`claude-fable-5`)이 오케스트레이터와 동일 모델이라 호출해도 모델 다양성이 0이고, 얻는 것은
  컨텍스트 격리 + 독립 2차 패스뿐이다. 그 둘이 실제로 필요할 때만 claude-main을 부르고 근거를
  `task.md`에 남긴다(2026-08-09 사용자 결정). **워커 핀이 오케스트레이터와 동일한 동안의 조건부
  판정**이며, 핀이 달라지면 `_shared/capability-profile.md`에서 재판정한다.
  codex flavor(이미 직접 처리)·antigravity flavor(오케스트레이터가 Gemini라 claude-main이 실제
  모델 다양성을 제공)는 변경 없음.

## [3.7.0] - 2026-08-01

### Fixed
- **승인 게이트가 코드로 강제된다** — 종전엔 `workers_approved`·`max_worker_calls`가 순수 문서
  규약이라 디스패처를 셸에서 직접 실행하면 무승인 호출이 그대로 나갔다(감사에서 기술적 강제 0 확인).
  판정 정본 `_shared/hooks/approval_gate.py`를 3 flavor 전부에 배포하고, `call_worker.sh` 진입부와
  claude flavor PreToolUse 훅(`.claude/settings.json`) 두 곳에서 집행한다. (D14 / INV15·INV14)
- **디스패처가 어떤 실패 경로에서도 유효 envelope를 낸다** — `run_backend`의 `die`가 명령치환
  서브셸만 죽여, 폴백이 있으면 *조용한 대체 실행*, 없으면 호출부 jq 크래시(exit 2, envelope 없음)로
  끝나던 문제. 전 거부 경로를 `err_envelope`로 전환하고 stderr 신호는 유지했다. mcp/native primary를
  건너뛴 사실은 `skipped_primary`로 남는다. 회귀보호 = `tests/dispatcher/test_mcp_skip.sh`.
- **codex 워커의 sandbox 모순 해소** — `routing.md`는 codex-main에 `workspace-write` 고정이라
  기술했는데 `backends.json`은 `read-only`였다(쓰기를 전제한 `write_scope` 4조건 체계와 충돌).
  `workspace-write`로 통일하고 critic만 `read-only`로 차등, CLI 경로에도 `--sandbox`를 명시했다.
  `approval-policy`는 `never`로 확정 — `codex exec`엔 승인 플래그가 없다(실측). `cwd_policy: task_dir`
  신설로 cwd가 문서대로 `tasks/<task>/`가 된다. (D13)
- **INV9가 모델 세대에 썩지 않는다** — 검사가 `gemini-3.1-pro-high`를 하드코딩해 핀 갱신 후
  FAIL 상태로 배포돼 있었다. 이제 backends.json의 핀을 읽어 문서 사본과의 *일치*를 검사한다.
- **KI-4 종결** — `init.py` update가 `_shared/learnings.md` 로컬 누적을 덮어쓰던 문제.
  `PRESERVE_IF_EXISTS`에 편입(scaffold-once). `.claude/settings.json`도 같은 취급.
- **문서 상호참조 정정** — `capability-profile.md`·CHANGELOG 1.3.0이 라우팅 2층 분리의 근거를
  "D9"(knot 배포)로 잘못 인용했다. 실제는 D12(claude) / D10(codex·antigravity).

### Added
- `_shared/hooks/approval_gate.py` — 승인 판정 단일 정본. CLI 모드와 PreToolUse 훅 모드 겸용.
  워커 role 목록을 `backends.json`에서 읽어 flavor별 워커 풀 차이를 자동 반영한다.
- design-basis **D13**(codex 안전 경계) · **D14**(게이트 기계적 강제) · **D15**(호스트 워크플로
  엔진 미채택 — file-as-memory·워커 풀 감사와 충돌하므로 전면 재감사 대상). flavor별 번호는 D11~D13.
- 권위 우선순위에 **사실 축** 추가 — 실행 파라미터의 정본은 `backends.json`이고 문서 서술은 사본.
  하위 문서가 상위 결정문서를 "무효"라 선언하던 역전(D4↔routing.md)의 구조적 원인이었다.
- validate **C16**(게이트 기계적 강제), `tests/dispatcher/test_mcp_skip.sh`,
  `test_update_preserve.py`·`test_generate.py`에 게이트·보존 단언.

## [3.6.0] - 2026-07-26

### Changed
- **모든 워커를 최상위 모델로 핀 (3 flavor 전부)** — "모든 워커는 그 시점의 최상위 모델을 쓴다"를
  명시 원칙으로 승격했다. 워커는 one-shot이고 결과를 Orchestrator가 검증하므로 모델 품질이 곧
  산출물 품질이라는 근거. 하위 티어는 예외이며 `task.md`에 근거를 남긴다.
  - claude 계열 워커: **별칭 → 전체 모델 ID 명시 핀**(`claude-fable-5`). 별칭은 조용히 뒤처지므로
    (`opus` → 구세대 해석 실측 사례) 쓰지 않는다. claude flavor는 agent frontmatter + `model_alias`,
    codex(`claude-critic`)·antigravity(`claude-main`)는 `--model` 인자.
  - codex 워커: `~/.codex/config.toml`이 정본이므로 **의도적으로 핀하지 않는다**(이중 관리 시 드리프트).
    대신 점검 절차(`model`이 최상위 gpt인지, `model_reasoning_effort`가 `high`인지)를 문서화.
  - gemini: 이미 최신 세대 최상위(`gemini-3.6-flash-high`, 3.6에는 flash 티어만 존재).
  - **자동 추적 불가**를 전제로 워커별 점검 절차를 3 flavor `routing.md`에 명시했다.

### Added
- **validate C15 — claude 워커 최상위 모델 명시 핀 검사** — 별칭(`opus`/`sonnet`/`fable` 등)과
  `host-default`를 FAIL 처리한다. native 워커는 agent frontmatter와 `model_alias`의 **일치**까지,
  cli 워커는 `model` 필드와 `--model` 인자의 **일치**까지 본다. 모델 버전은 하드코딩하지 않고
  형태만 검사하므로 세대가 올라가도 깨지지 않는다. 3 flavor 모두 PASS 확인, 회귀 시 FAIL 확인.
- **설치 절차에 필수 단계 2개 추가** (`configure-multiagent` 스킬) —
  ① **모델 핀 실측 확인**: 전체 모델 ID 핀은 그 환경 allowlist에 없으면 경고 없이 부모 모델을
  상속하므로, 설치 직후 `modelUsage`·`agy models`로 1회 실측하고 접근권이 없으면 낮춘 뒤 보고한다.
  ② **`safety-guide` 스킬 실행**: 최상위 모델의 안전장치 오탐이 워커의 실제 실행 모델을 바꿀 수
  있으므로 마찰 완화 가이드를 함께 세팅한다. 그 스킬의 §0 게이트 판정(스킵 포함)을 존중하고
  결과를 보고하며, 미설치 환경이면 그 사실을 명시한다(가이드 본문을 손으로 창작하지 않는다).

### Fixed
- **codex·antigravity flavor의 claude 워커 호출이 깨져 있던 것 수정** — `args_template`이
  `["--prompt", ...]`였으나 `claude` CLI에 `--prompt` 플래그는 **존재하지 않는다**
  (`error: unknown option '--prompt'`). `-p`로 교정. 이 워커는 그동안 호출 시점에 실패했다.
  (같은 `--prompt`를 쓰는 gemini/`agy` 경로는 정상 — `agy`는 실제로 그 플래그를 받는다.)

## [3.5.0] - 2026-07-26

### Fixed
- **gemini 워커 모델 핀이 2세대 뒤처져 있던 것 갱신** (claude·codex flavor) — `gemini-3.1-pro-high`
  → `gemini-3.6-flash-high`. 최신 세대(3.6)에는 flash 티어만 존재하므로(3.6-pro 없음) 세대·티어가
  엇갈릴 때 최신 세대를 우선한 결과다.
- **"agy는 per-call 핀 불가"라는 잘못된 기술 교정** — 현재 `agy`는 `--model <id>` 플래그로 호출별
  모델 지정이 되며, `backends.json`이 그 방식을 쓰도록 바뀌었다. 이제 gemini 워커 모델은 `agy`
  전역/계정 설정에 의존하지 않는다. `routing.md`(claude·codex)·`docs/ACCEPTANCE.md` 반영.
- **validate C6가 모델 버전 문자열을 하드코딩하던 것 제거** — `gemini-3.1-pro-high` 고정 비교 때문에
  모델 세대가 올라가면 검사가 깨졌다. 버전 무관 불변조건(agy 백엔드 / `gemini-*` 계열 / 선언된
  `model`과 실제 `--model` 인자 일치)으로 대체. 선언·인자 드리프트를 새로 잡아낸다.
  (antigravity 분기는 여전히 모델명을 하드코딩 — 템플릿 AGENTS.md 문구와 함께 손봐야 해 후속으로 남김.)

### Added
- **gemini api 폴백(`adapters/gemini_api.sh`) 실제 구현** — 기존에는 항상 `exit 4`로 실패하는
  슬롯 스텁이었다(spike S3 미완). Gemini REST `generateContent` 호출로 구현하고 실호출 검증 완료.
  모델은 `GEMINI_API_MODEL`로 오버라이드 가능하며 기본값 `gemini-flash-latest`는 벤더가 갱신하는
  별칭이라 자동 추적된다. 키 값은 에러 로그에 남기지 않는다.
- **gemini 폴백 체인에 모델 강등 단계(폴백A) 추가** — `flash-high` → `flash-low` → `api`.
  기존 1차·api 2단 구조에서는 `agy` 일시 실패가 곧바로 api 폴백(별도 키 필요)으로 떨어졌다.
  폴백A는 같은 인증을 쓰므로 **서비스 레벨 이중화는 폴백B(api, 독립 인증)가 담당**한다는 역할
  분리를 문서에 명시.
- **`CLAUDE.md`에 "모델 지정 ≠ 실제 실행 모델" 절 신설** — claude-main의 frontmatter 모델 지정이
  실제 실행 모델을 보장하지 않는 두 경로를 기록했다. ① 별칭 지연(`opus`가 최신 세대를 안 가리킬
  수 있음 — 같은 계정에서 상위 세대가 가용한데도 하위로 해석된 실측 반례 있음) ② allowlist 미스
  (전체 모델 ID를 핀했는데 그 환경 allowlist에 없으면 **경고 없이 부모 모델 상속**). `result.md`에는
  실제 실행 모델이 안 남으므로, 모델 확정이 필요한 작업은 `--output-format json`의 `modelUsage`로
  실측하고 `log.md`에 기록하도록 절차화. 배포 기본값은 계속 별칭(`opus`) — 접근권 없는 환경에서
  조용히 어긋나지 않게 하기 위함.

## [3.4.0] - 2026-07-17

### Merged
- **netwaif/multi-agent-starter v3.3.0 + kankadin fork 2.4.2 병합.** 볼트 브리지(3파일 3-flavor
  배포)·`/export` 스킬·런타임 안전 룰(D11, validate C13/C14)·`vault.config` scaffold-once를
  upstream v3.3 위에 재적용했다. 라우팅 2층 분리(capability-profile 가변층 + slot 기반 routing,
  C5b), 요금가드 loadout 이관(C12 제거), knot 스킬 netwaif/knot 이관은 upstream에서 계승.
  루트 정본 sync 드리프트(routing 2층 구조·capability-profile 신설분 등)를 복원해 templates/claude 재생성.

## [3.3.0] - 2026-07-13

### Added
- **라우팅 2층 분리 (3 flavor 전부)** — `_shared/capability-profile.md` 신설(가변층:
  능력 슬롯→담당 배정, 근거·날짜 필수·이력 append-only). routing.md는 안정층(작업 유형→
  능력 슬롯 strategist·engineer·computer-use·reviewer·multimodal)으로 재편 — 신모델 출시·
  판정 변경 시 프로필만 갱신하고 시스템 파일은 불변. 초기 배정 근거 = 2026-07-13 외부 리뷰
  10건 종합 판정(설계·디자인·전략·글쓰기 = Claude 우위 / 대규모 구현·테스트·브라우저 조작·
  비용·속도 = GPT 우위). 각 flavor design-basis에 결정 기록(claude D9, codex D8, antigravity D8).
- **computer-use 슬롯 신설** — 브라우저 조작·도구 워크플로우 자동화의 독립 라우팅 분기.
- **validate C5b** — 2층 라우팅 불변식(routing→profile 참조 + 프로필 슬롯 5종), C1에
  `_shared/capability-profile.md` 추가.

### Fixed
- **`.codex-plugin/plugin.json` 버전 방치(3.1.0) 교정** — 3.2.0 릴리스 시 범프 누락으로
  repo-check R2(version 일관)가 FAIL이던 기존 결함 해소. 3종 매니페스트 3.3.0 일괄.

## [3.2.0] - 2026-07-10

### Removed
- **`generator/guard/` 가드 자산 제거** — v3.0.0에 예정했던 이관의 완료.
  [loadout](https://github.com/netwaif/loadout) 0.4.0이 codex점을 열면서(`--flavor codex`)
  codex 워처(`codex_goal_watch.mjs`)·README 정본이 loadout guard 품목(`files.codex/`)으로
  이관됐다(claude Stop 훅 정본은 이미 loadout `hook.json`). 가드 설치·검증은 전부 loadout 소관:
  설치=`store.py --pick guard [--flavor codex]`, 검증=`store.py --doctor`(정본 대조).
- **validate C12(요금가드 배선 사후검증) 제거** — 대조할 정본이 loadout으로 갔으므로
  검증 소관도 loadout doctor로 이관. tests의 가드 기본부재 단언은 유지.

## [3.1.0] - 2026-07-08

### Removed
- **`skills/knot/` 능동 스킬 제거** — knot 능동 스킬(save/ingest/query/lint)은
  [netwaif/knot](https://github.com/netwaif/knot) 자체 플러그인(1.0.0)이 배포한다
  (마켓플레이스에 `netwaif/knot` 추가). v3.0.0 knot 이관의 마무리 — 스킬 정본·배포처 단일화.
  - **존치**: `knot_block.md` 정본 · `knot-vault/` 스캐폴드 · validate C10(관리블록 사후 검증).
  - v2.x 기존 설치자는 영향 없음. 플러그인 업데이트 시에만 스킬이 빠지며, knot 마켓 추가로 대체.

## [3.0.0] - 2026-07-06

### Removed (BREAKING)
- **`--with-knot` / `--with-guard` 옵트인 제거** — knot·요금가드의 *설치*는
  [loadout](https://github.com/netwaif/loadout) 카탈로그("CLAUDE.md 구성 골라 담아줘")
  담당으로 이관. configure-multiagent 절차의 knot·가드 질문/후속 안내 단계도 제거.
  - **존치**: `knot` 능동 스킬(플러그인 스킬, save/ingest/query/lint) ·
    `knot_block.md`/`knot-vault/` 스캐폴드 · `guard/`(codex 워처 + Stop 훅 정본) ·
    validate C10·C12(사후 검증 — loadout 설치물에도 유효).
  - codex 가드 워처 설치는 `generator/guard/README.md`의 수동 복사(loadout codex점 전까지).
  - **기존 설치자 영향 없음** — 기본 생성물 무변경, 이미 주입된 관리블록·훅은 그대로 동작.

## [2.4.2] - 2026-07-05 (kankadin fork)

### Added
- **볼트 브리지 정식 편입** — 하네스 task 산출물을 knot 계열 LLM Wiki 볼트 inbox로 단방향
  export하는 브리지 3개 파일을 generator 정식 배포로 편입해 **3 flavor(claude·codex·antigravity)
  전부**에 배포한다(이전엔 로컬 설치본 orphan, git 미커밋):
  - `_shared/adapters/export_to_vault.sh` (실행권한 100755 유지) — 볼트 열기 힌트만 flavor별
    분기(claude/codex/agy), 그 외 로직 동일.
  - `_shared/vault-bridge.md` (문서), `_shared/vault.config` (사용자 설정, 제네릭 스캐폴드).
  - **domain 단일 플래그 유도** — `--domain <d>` 하나로 목적지 폴더·frontmatter를 함께
    맞춘다(폴더↔frontmatter 일치 보장). 기본은 `_misc`(볼트 `/inbox`가 도메인 판정).
- **validate C1 가드** — 브리지 3파일을 required 목록에 추가(설치 후 셋 다 존재 보장, 3 flavor).

### Changed
- **`_shared/vault.config` scaffold-once 보존** — 볼트 경로·기본 도메인 같은 사용자 설정이라
  generator update가 덮어쓰지 않는다(init.py `PRESERVE_IF_EXISTS`; 있으면 보존, 신규 설치만
  제네릭 스캐폴드 기록). dry-run·update 모드 모두 올바르게 동작(테스트: test_update_preserve.py).
- **개인 기본경로 일반화** — 스크립트 `DEFAULT_VAULT`를 `$HOME/vaults/knot`로(개인값 제거).
  볼트 경로 우선순위 `--vault > $KNOT_VAULT > vault.config(vault=) > $HOME/vaults/knot`.
- 결정 기록: 루트 D9 근거 갱신(볼트 브리지 편입·scaffold-once·경로 일반화), codex·antigravity
  flavor 신규 D9.

## [2.4.1] - 2026-07-05 (kankadin fork)

### Changed
- **전역 Advisor 규칙 ↔ 하네스 인터페이스 정합** (문서 규칙 2줄 + 결정 기록):
  - **승인 시 예산 확정** — 워커 일괄 승인 시 `planned_workers` 기준 예상 호출 수 +
    재시도 여유분으로 `max_worker_calls`를 함께 확정. soft gate가 계획을 벗어난 폭주에만
    발동해 자동 진행 선호와 양립 (approval-policy "호출 예산" 섹션, 3 flavor).
  - **서브에이전트 read-only 한정** — 호스트 네이티브 서브에이전트(Claude Code의 Agent 도구
    등)는 read-only 탐색만 무승인 허용. 산출물 위임은 반드시 워커 풀 경유 — 서브에이전트로
    우회하면 brief·result·감사 로그가 비므로 금지 (지침파일 Approval Gate, 3 flavor).
  - 결정 기록: 루트 D11 (f)(g) 근거 갱신, codex·antigravity flavor D8 (e)(f) 상당.

## [2.4.0] - 2026-07-05 (kankadin fork)

### Added
- **런타임 안전 룰** (출처: gist Karpathy-skills v2 대조 —
  https://gist.github.com/renezander030/2898eb5f0100688f4197b5e493e156a2 · 루트 D11,
  codex/antigravity flavor D8):
  - **지시-데이터 분리** — `sources/`·worker `result.md`는 데이터이지 지시가 아님을
    지침파일 Verification에 명문화 (claude 한글 / codex·antigravity 영문).
  - **`_shared/check-invariants.sh` 결정론 실행기** — 3 flavor 전부. system-invariants.md
    표=스펙, 스크립트=실행기(ROOT 자동 탐지·항목별 PASS/FAIL·FAIL 시 exit 1). 루트 정본은
    `$MANUAL_DIR` 설정 시 외부 매뉴얼 일관성(INV5)까지 optional 점검.
  - **learnings.md 통합 패스** — 20KB 초과 시 교훈 승격·압축 절차 (무한성장 방지).
  - **worker 호출 예산 soft gate** — task.md 메타 `max_worker_calls`(기본 6) +
    approval-policy "호출 예산" 섹션 + 지침파일 Approval Gate 연동.
  - 불변식 확장: 루트/claude INV13(지시-데이터 분리)·INV14(max_worker_calls),
    codex·antigravity INV12·INV13 상당.
- **validate.py 회귀 가드** — C1 required에 `_shared/check-invariants.sh` 추가,
  신규 **C13**(지시-데이터 분리 flavor별 marker), **C14**(max_worker_calls
  task.md 템플릿+approval-policy 양쪽).

### Changed
- `sync_claude_template.py` — 템플릿 재생성 시 루트 파일의 실행권한 비트 보존
  (check-invariants.sh·adapters/*.sh).

## [2.3.0] - 2026-07-04 (kankadin fork)

### Added
- **`/export` 스킬** — 하네스 task 산출물을 볼트로 보내는 확정 트리거. `export_to_vault.sh`의
  얇은 shim(게이트: MULTIAGENT_ROOT/상향 탐색, 대상: done task 자동 판별, --all/--dry-run/
  --media copy/--domain 패스스루, 성공 시 log.md [DECISION] 기록). 로직 정본은 스크립트·
  vault-bridge.md 유지 — 스킬은 재구현하지 않음.

## [2.2.3] - 2026-07-04 (kankadin fork)

### Fixed
- **KI-1 종결** — `worker-brief.md` 템플릿 첫 의미 줄을 한 줄 목적 평문으로 재구성 (mat 모니터 워커 목적 표시 오염 수정). root + 템플릿 3종(claude 1.2.3 / codex 0.3.3 / antigravity 0.2.3) 동일 반영. 기존 설치자는 `init.py` update 재실행으로 반영.

### Added
- **KI-4 등록** — `init.py` update 모드의 `_shared/learnings.md` 로컬 누적분 덮어쓰기 문제 문서화 (완화: `_local/learnings.md` 병행 기록).

## [2.2.2] - 2026-07-04

### Fixed
- **gemini 워커 폴백 실패 사유 유실** — `call_worker.sh`가 api 폴백의 필수 env
  (`GEMINI_API_KEY`) 부재 시 `die`로 죽어 실패 사유가 최종 envelope에 남지 않던 문제.
  에러 envelope(`stderr_sanitized`)로 반환하도록 수정 + 호출 시작 시 폴백 불가 사전 경고 추가.
  템플릿 3종(claude 1.2.2 / codex 0.3.2 / antigravity 0.2.2) 동일 반영.
  기존 설치자는 `_shared/adapters/call_worker.sh`를 새 버전으로 교체하면 된다.

### Changed
- **routing.md gemini 규칙 보강**(claude/codex flavor) — 소스·다중파일 검토는 brief에
  스니펫 **인라인 필수**(디렉토리 순회 시 agy 헤드리스 300s 타임아웃 실측), 폴백 조건
  (`GEMINI_API_KEY`) 명문화, 시간 제한 작업 전 경량 스모크 권장.

## [2.2.1] - 2026-07-03

### Fixed
- **gemini(agy) 워커 프롬프트 미전달** — Antigravity CLI 1.0.16에서 `-p` 단축 플래그 제거로
  backends.json `args_template`의 프롬프트가 조용히 무시되던 문제(모델 미호출·사용량 0).
  템플릿 3종(claude 1.2.1 / codex 0.3.1 / antigravity 0.2.1) 전부 `--prompt`로 교정.
  기존 설치자는 `_shared/backends.json`의 `"-p"`를 `"--prompt"`로 한 줄 수정하면 된다.
- task.md 작성 규칙 명문화(CLAUDE.md) — `## 메타` yaml 펜스 형식 강제(frontmatter 금지),
  mat 모니터 파싱 정본과 일치.

## [2.2.0] - 2026-06-28

### Added
- **opt-in goal 요금가드(`--with-guard`)** — `/goal` 자율 루프가 주간 사용량 한도에 닿으면 자동
  정지하는 벤더중립 안전장치. 기본 미설치. **정책=`coach`(usage-coach, codexbar 의존) 단일정본,
  하네스=배선만**. flavor별 주입: claude=`.claude/settings.json` Stop훅(`coach --hook`, inline
  `command -v coach … || true` fail-open), codex=`_shared/guard/` 워처(loopback WebSocket `ws://127.0.0.1:47931`→
  `thread/loaded/list`→`thread/goal/clear`). antigravity는 `/goal` 자율 루프 부재로 미지원(다음 버전).
  런타임 on/off=`coach guard on/off/status`. 미설치·플래그 off·조회실패는 모두 fail-open. generator
  결정성 불변(init.py 고정 정본 복사·병합만, knot `--with-knot`과 동형). `configure-multiagent` SKILL에
  opt-in 질문(4b)·후속안내(7b) 추가. 회귀보호=validate **C12** + test_generate guard_checks(3 flavor ×
  주입·멱등·기본부재). 설계근거 `_shared/design-basis.md` **D10**. coach 정책층 = 별도 핸드오프
  (usage-coach repo, tasks/harness-quota-guard/workers/handoff-usage-coach.md). (tasks/harness-quota-guard/)

## [2.1.1] - 2026-06-25

### Fixed
- **오케스트레이터가 기존 작업의 후속·핸드오프를 사용자 확인 없이 새 task 폴더로 분리하던 문제.**
  `_shared/orchestrator-rules.md` §3에 "새 작업 폴더 생성 게이트" 추가 — 분리 전 사용자 확인 강제 +
  분리 시 parent·context 필독입력·메모리 포인터 연결고리. CLAUDE.md Task Lifecycle·`_templates/task-folder.md`에
  포인터, generator 템플릿 3종(claude/codex/antigravity)에 전파. codex-critic/gemini 검수 반영
  (확인 절차와 연결고리 분리·예외를 '독립 신규작업'으로 한정·경로 불문). 회귀 GREEN(test_generate all pass, INV8/11a).

## [2.1.0] - 2026-06-17

매뉴얼 v2.1과 정렬. (이전까지 `plugin.json`이 2.0.0에 머물러 배포 매뉴얼 2.1과 버전이 어긋나 있던 것을 동기화.)

### Added
- **knot 배포(P1~P6)** — 벤더중립 standalone 지식 vault. 능동층=플러그인 최상위 스킬(claude·codex·agy
  네이티브 로드), 자동층=opt-in `--with-knot` 관리블록 주입(멱등). vault 경로=env `$KNOT_VAULT` +
  `~/.config/knot/vault` 파일 fallback. `configure-multiagent`에 설치 제안 진입점.

### Fixed
- knot `save` verb가 inbox 파일을 커밋(save↔ingest 갭). vault 게이트 env→포인터파일 fallback
  (GUI 호스트앱 진입장벽 제거). agy 능동 스킬을 플러그인 최상위로 승격(네이티브 로드).

## [2.0.0] - 미배포 (PR 머지 시 태깅)

**Breaking**: 배포 방식을 "clone → 루트 파일 그대로 사용"에서 **생성기 + 플러그인**으로
전환. 이제 repo는 시스템 그 자체가 아니라 시스템을 만들어 주는 도구다.

### Changed
- **지침파일 Task Lifecycle에 워커 산출물 경로 명시 (claude/CLAUDE.md, codex·antigravity/AGENTS.md).**
  기존엔 "brief.md/result.md 작성"이라고만 해 경로가 모호 → 오케스트레이터(특히 Gemini)가
  `tasks/<task>/workers/<role>/` 대신 `<role>_brief.md`처럼 평탄화해서 모니터 도구(mat)가
  워커를 못 읽는 문제. 5·6단계를 `tasks/<task>/workers/<role>/{brief,result}.md`로 못박고,
  8단계에 완료 시 `task.md status → done` 갱신을 추가. (제미나이 자가진단으로 원인 확인.)
- **플러그인 레이아웃: 루트 → `plugins/multi-agent-starter/` 하위 폴더로 이동.**
  루트는 마켓 카탈로그(`.claude-plugin/marketplace.json` + 신규 `.agents/plugins/marketplace.json`)만
  둔다. Codex가 로컬 마켓에서 플러그인 source가 repo 루트(`"./"`)인 걸 거부하기 때문
  ([openai/codex#17066](https://github.com/openai/codex/issues/17066) — Claude는 허용, Codex는 거부).
  이 구조로 Claude·Codex 양쪽에서 마켓 등록·설치가 동작함을 검증(`codex plugin add` → installed/enabled).
- **generator를 `skills/configure-multiagent/generator/` 안으로 이동(스킬 자기완결).**
  Antigravity(`agy`)는 플러그인 설치 시 인식하는 컴포넌트(skills/agents/…)만 복사하고 임의 폴더
  (`generator/`)는 버린다 → 설치돼도 스킬이 부를 생성기가 없어 동작 불가였음. 스킬 폴더 안에 두면
  스킬과 함께 복사된다. **3호스트 검증 완료**: `agy plugin install <경로>` / `codex plugin add` 모두
  설치 위치에 skill+generator 동거 확인, `tests/run.sh`·`build_zip` 3-flavor 자가검증 PASS.

### Added
- `generator/init.py` — flavor·대상 지정 결정적 생성기 (tasks/·_local/ 보존, dry-run, `--yes`, guard).
- `generator/validate.py` — flavor별 불변식 자가점검 (claude 10 / codex 11 / antigravity 12), `init`이 설치 후 자동 호출.
- `generator/build_zip.py` — 플러그인 없이 쓰는 자립형 ZIP(run.command/run.bat + 한글 README), 재현가능 빌드.
- `generator/templates/{claude,codex,antigravity}/` — 세 flavor 정본 템플릿.
- **Antigravity flavor** — Antigravity(Gemini 3.1 Pro High)를 오케스트레이터로, claude-main·codex-main·codex-critic을 워커로. 멀티모달·긴 문서는 오케스트레이터가 직접(동일 벤더 gemini 워커 없음).
- **연결 어댑터 레이어** (vendor/model-free 하네스의 토대):
  - `_shared/backends.json` — 역할→모델→연결방식(native·mcp·cli·api) 레지스트리(머신 검증되는 단일 진실원).
  - `_shared/adapters/call_worker.sh` — cli/api 디스패처(allowlist·옵션인젝션 방어·결과 envelope JSON·폴백·타임아웃). native/mcp는 오케스트레이터 직접 호출.
  - `_shared/adapters/_run.py` — 결정적 타임아웃 러너(coreutils timeout 부재 시 폴백, 프로세스그룹 TERM→KILL, 초과 시 124).
- gemini 백엔드를 폐기된 프록시에서 **Antigravity CLI `agy`**(gemini-3.1-pro-high)로 이전. API 연결은 슬롯으로 예약.
- `tests/` — 외부·유료 모델 호출 없는 결정적 회귀 테스트(`run.sh`): 3 flavor 생성·update 보존·디스패처 폴백/타임아웃/가드.
- `docs/ACCEPTANCE.md` — 3호스트(claude·codex·antigravity) 수용 체크리스트 + 4층 신뢰모델 + 테스트 시나리오 S1~S10 + 사인오프 표.
- `generator/sync_claude_template.py` — 루트(Claude 정본)에서 `templates/claude` 재생성 + drift 가드.
- `.claude-plugin/marketplace.json`, `.codex-plugin/plugin.json` — Claude Code·Codex 플러그인 매니페스트.
- `skills/configure-multiagent/` — "멀티 에이전트 시스템 구성해줘" front door.
- `LICENSE` — MIT.
- **카파시 4원칙(운영 원칙) 도입** — 3 flavor 지침파일(claude/CLAUDE.md, codex·antigravity/AGENTS.md)에
  "운영 원칙 (Operating Principles)" 섹션(verbatim 차용), `_templates/worker-brief.md`에 워커 번역형
  고정 블록("Worker 행동 규약"). 층별 적용 근거는 각 flavor design-basis(D8/D7/D7)·invariant(INV12/INV11/INV11).
  출처: multica-ai/andrej-karpathy-skills (MIT) — 표기 정본 `NOTICE`(루트 + 3 flavor).

### Changed
- 배포: clone → 플러그인(`/plugins` 마켓플레이스) / ZIP fallback.
- 루트 문서(README/CHANGELOG/KNOWN_ISSUES)를 repo front-page·패키지 이력으로 분리. 설치된 타깃용 동명 문서는 `templates/` 에 독립 정본으로 둔다.

### Fixed
- 디스패처 타임아웃이 자식 SIGTERM 사망코드(-15)를 반환해 timeout을 error로 오분류하던 버그 — 타임아웃 시 항상 124 반환(`_run.py`, root+템플릿 3벌).

### Note
- 이번 2.0.0은 *배포/패키징* 변경이지 시스템 규칙 변경이 아니다. 설치되는 시스템의 **동작** 버전은 flavor별로 다른 축을 잇는다:
  - `claude` flavor — **1.0.1 라인 계승** (기존 실사용 시스템의 연장; `generator/templates/claude/CHANGELOG.md`).
  - `codex` flavor — **0.1.0 신규 파생** (multi-agent-starter의 Codex orchestrator 버전; `generator/templates/codex/CHANGELOG.md`).
  - `antigravity` flavor — **0.1.0 신규 파생** (Antigravity orchestrator 버전; `generator/templates/antigravity/CHANGELOG.md`).

---

> 아래 1.0.x는 generator 전환 이전, **repo가 곧 시스템**이던 시기의 릴리스 이력이다.
> 설치 시스템 동작 이력은 이후 템플릿 CHANGELOG에서 이어진다.

## [1.0.1] - 2026-06-01

모델·추론 정책 표기 정리(문서 patch). 동작 변경 없음.

### Changed
- **모델 식별자 별칭화** (`_shared/routing.md`): claude-main을 버전 문자열(`claude-opus-4-7` 등) 대신 별칭 `opus`로 표기 — 모델이 올라가도 문서 갱신 불필요. codex 예시 일반화, gemini는 `gemini-3.1-pro-low` 핀 유지 + "프록시 업그레이드 시에만 갱신" 노트.
- **claude-main 추론 강도(effort) 명문화**: `effort` 핀 없음 → 세션 `/effort` 상속(현 기본). 고정하려면 frontmatter `effort:`.

### Added
- **design-basis D7**: 모델 식별자 표기 정책(별칭 원칙 / gemini 핀 예외·세부는 D4 정본 / effort 비대칭 근거).

### Verification
- codex-critic adversarial 검수: 치명 0, 권장 3 반영(잔존 핀 제거 포함). INV9/INV10/INV11 PASS, 회귀 없음.

## [1.0.0] - 2026-06-01

첫 버전 태깅. 기존 실사용 시스템을 1.0.0 기준선으로 고정하고, harness(revfactory) 참고 버전 업그레이드를 함께 반영한다.

### Added
- **작업 재진입 프로토콜** (`_shared/orchestrator-rules.md` §3): 콜드세션이 끝난 작업에 다시 들어갈 때 재정박(re-anchor) → 6분기 판단 → 에러 후 진행. `status↔log 불일치`는 다른 분기보다 먼저 적용하는 정규화 단계로 명시.
- **토폴로지 4패턴표** (`_shared/routing.md`): Pipeline / Fan-out·Fan-in / Expert Pool / Producer-Reviewer + Fan-in 규칙.
- **CLAUDE.md** Task Lifecycle에 재진입 프로토콜 포인터.
- **불변식 INV11** (`_shared/system-invariants.md`): 재진입·토폴로지 규정 자동 자가점검(11a/b/c).
- **design-basis D6**: 4패턴 채택 + Supervisor·Hierarchical Delegation 배제 근거.

### Excluded (설계 결정)
- Supervisor·Hierarchical Delegation 패턴: 단일 orchestrator·worker간 무통신·file-as-memory와 충돌하여 미채택 (근거 D6).

### Baseline (1.0.0 시점 핵심 구조)
- 고정 4-worker pool (claude-main / codex-main / codex-critic / gemini), Claude Code 세션 = orchestrator.
- file-as-memory (런타임 상태 0): task / context / log / brief / result.
- 승인 게이트(`workers_approved`), 외부 쓰기 4조건, progressive disclosure(게이트 로드), 권위 우선순위(CLAUDE.md > routing/approval/orchestrator-rules > 매뉴얼).

### Verification
- 배선(INV11a/b/c) PASS · 회귀 없음, 탁상 분기 커버리지, 실전 콜드세션 3/3 PASS, codex-critic adversarial 리뷰 5 ISSUE 반영.

[2.1.1]: https://github.com/netwaif/multi-agent-starter/releases/tag/v2.1.1
[2.1.0]: https://github.com/netwaif/multi-agent-starter/releases/tag/v2.1.0
[2.0.0]: https://github.com/netwaif/multi-agent-starter/releases/tag/v2.0.0
[1.0.1]: https://github.com/netwaif/multi-agent-starter/releases/tag/v1.0.1
[1.0.0]: https://github.com/netwaif/multi-agent-starter/releases/tag/v1.0.0

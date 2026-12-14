---
name: admin
description: "멀티에이전트 하네스(mah)의 설치·이전·되돌리기·점검. 트리거: '멀티 에이전트 시스템 구성해줘', '하네스 설치', '하네스 세팅', '하네스 이전/마이그레이션', '레거시 하네스를 플러그인으로 옮겨줘', '하네스 되돌려줘/롤백', '하네스 점검', 'mah doctor', '워커 모델 핀 설정/확인'. 명령은 mah init / migrate / rollback / doctor. 작업 오케스트레이션 자체는 mah:orchestrate."
---

# 하네스 관리 — mah init · migrate · rollback · doctor

얇은 설치가 원칙이다. 프로젝트에는 `tasks/`, `_local/`, `.harness/manifest.json`, `CLAUDE.md` 안의 관리
블록(30줄 이하)만 두고, 규칙과 코드는 전부 플러그인 `mah`에 있다. 그래서 플러그인을 갱신하면 모든
프로젝트가 같은 규칙으로 돈다.

## 공통 절차 — dry-run을 보여 주고 확인받은 뒤 실행

`migrate`는 기본이 dry-run이고, `init`은 `--dry-run` 플래그가 있다. 둘 다 **먼저 dry-run 출력을
사용자에게 그대로 보여 주고, 확인을 받은 뒤** 실제 실행(`--execute` 또는 플래그 없는 `init`)으로
넘어간다. 대상 폴더는 `--target D`로 지정하고, 생략하면 현재 폴더다. 실행 결과는 `mah doctor`로 마무리한다.

## mah init — 새 설치

```bash
mah init [--target D] [--allow-nested] [--dry-run]
```

- 만드는 것: `tasks/`, `_local/`(`backends.override.json`·`learnings.md`·`vault.config` 스캐폴드),
  `.harness/manifest.json`(루트 마커), `CLAUDE.md`에 관리 블록 삽입. 기존 `CLAUDE.md` 내용은 바이트
  그대로 두고 블록만 끝에 덧붙인다(마커 `<!-- mah:start … -->`/`<!-- mah:end -->`). 블록이 이미 있으면
  그 구간만 정본으로 교체하고, 마커가 한쪽만 있으면 손상으로 보고 건드리지 않는다. 이미 있는 파일은
  덮어쓰지 않으므로 두 번 실행해도 같다(두 번째는 "변경 없음").
- 대상이 레거시 설치본(`_shared/backends.json`)이면 거부하고 `mah migrate`를 안내한다.
- 조상이나 후손 폴더(깊이 4까지)에 이미 하네스가 있으면 거부하고 경로를 보여 준다. 루트가 겹치면 현재
  폴더에서 위로 가장 가까운 루트만 유효하기 때문에, 의도한 중첩일 때만 `--allow-nested`로 넘긴다
  (manifest `nested: true`).
- 설치 후: `mah doctor` → 아래 "모델 핀" 설정 → 워커 백엔드를 쓰는 프로젝트면 `mah config validate`.

## mah migrate — 레거시 풀 설치본 → 얇은 설치

```bash
mah migrate [--target D] [--execute]
```

- 기본은 dry-run. 조치 표(대상 → 조치 → 목적지)·동거 여부·이월될 커스텀 role·기본 role 값 차이·중첩
  경고·백업 위치를 보여 준다. 사용자가 확인하면 `--execute`.
- 실행 전 이번 이전이 건드릴 파일 전부를 `~/.claude/multi-agent-harness/backups/<루트 슬러그>-<시각>/`에
  복사한다(위치는 환경변수 `MAH_BACKUP_DIR`로 바꿀 수 있다). 중간에 실패하면 이미 한 조치를 되돌리고
  비0으로 끝난다 — 반쯤 이전된 상태를 남기지 않는다.
- 레거시 시스템 파일(`_shared/`·`_templates/`·`.claude/agents/claude-main.md`·README 등 생성기가 깔았던
  루트 파일)은 **삭제하지 않고** `_local/legacy/`로 옮긴다. `tasks/`와 `_local/`의 기존 파일은 그대로다.
- `CLAUDE.md`: 원본을 `_local/legacy/CLAUDE.md`에 보존하고, 새 파일은 관리 블록 + 원본에 있던 다른 마커
  블록(`<!-- knot:start -->` 같은 것)만으로 만든다. 그 밖의 본문(레거시 규칙 전문)은 옮기지 않으므로,
  **손으로 덧붙인 내용이 있었다면 `_local/legacy/CLAUDE.md`에서 직접 옮긴다**. `CLAUDE.local.md`는 건드리지 않는다.
- `.claude/settings.json`: `_shared/hooks/` 게이트 핸들러만 제거하고 다른 hook·`permissions` 등은 보존한다.
  `audit_gate.py` 배선이 있었으면 `_local/backends.override.json`에 `policy.completion.audit_roles`
  (`codex-critic`·`codex-main`)를 넣어 "done 전에 codex 감사 필수" 정책을 플러그인 완료 게이트로 잇는다.
- 설정 이월: 레거시 `_shared/backends.json`의 role 중 플러그인 기본에 **없는 커스텀 role만**
  `_local/backends.override.json`으로 자동 이월한다. 기본 role(gemini 핀·timeout 등)의 값 차이는 낡은 핀을
  딸려 보내지 않기 위해 **보고 표로만** 내므로, 필요한 것만 사용자가 override에 옮긴다.
  `_shared/learnings.md`는 `_local/learnings.md` 끝에 덧붙이고, `_shared/vault.config`는 `_local/vault.config`가
  스캐폴드 상태일 때만 이월한다. `.mcp.json`은 codex 서버만 있을 때 legacy로 옮긴다(v4는 codex를 CLI로 부른다).
  결과는 `mah config show`로 확인한다.
- **Codex 하네스와 같은 루트를 쓰는 동거 프로젝트**(`AGENTS.md` 또는 `.codex/`가 있음): `_shared/`·
  `_templates/`·`AGENTS.md`·`.codex/`·`.mcp.json`은 바이트 그대로 둔다(Codex 측이 계속 읽는다). 이 경우
  manifest가 `config_base: shared`가 되어 기존 `_shared/backends.json`이 플러그인 기본값 자리를 대신하므로,
  유효 설정은 역시 `mah config show`로 본다.
- 조상·후손에 다른 하네스가 있어도 거부하지 않고 `nested: true`로 표시만 한다(중첩 정리는 별개).
- 실행 후 `mah doctor`로 확인하고, 문제가 있으면 `mah rollback`.

## mah rollback — 되돌리기

```bash
mah rollback [--target D] [--backup <경로>] [--execute]
```

기본은 dry-run으로 어느 백업을 쓰고 무엇을 되돌릴지 보여 준다. 사용자가 확인하면 `--execute`.
가장 최근 백업(또는 `--backup`으로 지정한 백업)의 `backup.json`대로 이동한 것을 되돌리고 다시 쓴 파일을
복원하며 이전이 만든 파일(`.harness/manifest.json`, 스캐폴드 그대로인 `_local/` 파일)을 지운다.
이전 뒤 사용자가 바꾼 `_local/learnings.md`·override와 `tasks/`(이전 뒤 만든 task 포함)는 보존하고
보고한다. 백업의 원 루트가 대상과 다르면 거부하고, 백업 폴더 자체는 지우지 않는다.

## mah doctor — 점검

```bash
mah doctor [--target D] [--scan DIR] [--json]
```

- 기본(읽기 전용): manifest 유효성·관리 블록 정본 일치·`_local/` 스캐폴드·유효 설정 유효성·워커 CLI
  존재(`codex`·`agy` — 없으면 WARN, 실행은 하지 않는다)·레거시 배선 잔재(프로젝트 `.claude/settings.json`에
  `_shared/hooks/` 게이트가 남아 플러그인 hook과 이중 판정될 상태 → FAIL)·조상·후손 중첩(WARN)·플러그인
  `hooks/hooks.json`·`CLAUDE_CODE_SUBAGENT_MODEL` 유무(없으면 INFO)를 줄마다 `PASS|WARN|FAIL|INFO`로 낸다.
  FAIL이 있으면 exit 1이고 워커 호출이 조용히 실패하므로 해소 전에는 작업을 시작하지 않는다.
- `--scan DIR`: DIR 아래(깊이 6)의 v4 루트와 레거시 설치본을 찾아 경로·종류·동거 여부·레거시 버전·task 수·
  최근 task 수정일·중첩 부모를 표로 낸다. 이전 대상을 고를 때 쓴다.
- `--json`: 결과를 JSON 배열로.
- 세션 시작·플러그인 갱신 직후·백엔드 이상 시에 돌린다.

## 모델 핀 — 설정과 실측

문서 어디에도 모델 ID를 적지 않는다. 핀은 설정 한 곳에만 둔다.

- **Claude 워커(`mah:claude-main`)**: 사용자 `~/.claude/settings.json`의 `env.CLAUDE_CODE_SUBAGENT_MODEL`
  한 곳이 정한다. 에이전트 정의에는 `model:`이 없다. 원칙은 "그 시점의 최상위 모델".
  ```json
  { "env": { "CLAUDE_CODE_SUBAGENT_MODEL": "<전체 모델 ID>" } }
  ```
- **실측**: 설정값이 실제 실행 모델을 보장하지 않는다 — 별칭은 구세대로 해석될 수 있고, 전체 ID도 그
  환경의 allowlist에 없으면 경고 없이 부모 모델을 상속한다. 설치 직후 1회 실측한다:
  ```bash
  claude --model <id> -p hi --output-format json   # 응답 JSON의 modelUsage 키가 실제 과금된 모델
  ```
  **이 호출 1회는 유료다.** 실측 결과가 설정값과 다르면 그 환경에서 쓸 수 있는 최상위 모델로 낮추고
  사용자에게 보고한다.
- **codex 워커**: 사용자 `~/.codex/config.toml`의 `model`·`model_reasoning_effort`가 정본. 하네스에 핀하지 않는다.
- **gemini 워커**: 플러그인 기본값(`config/backends.json`)에 핀이 있다. 프로젝트별로 바꾸려면
  `_local/backends.override.json`의 `workers.gemini.model`로 덮는다. `agy models`로 가용 목록을 대조해
  최신 세대·최상위 티어인지 확인하고 `mah config validate`로 마무리한다.
- 점검 주기와 티어 판단 기준은 `mah:orchestrate`의 `references/model-policy.md`.

## 설치 직후 권장

1. `mah doctor` PASS
2. 모델 핀 설정 + 실측 1회(위)
3. 최상위 모델의 안전장치 오탐이 반복될 수 있는 도메인(생물의학·보안 등)이면 `safety-guide` 스킬이
   있을 때 함께 실행한다. 스킬이 없으면 그 사실만 보고한다 — 가이드 본문을 손으로 창작하지 않는다.
4. 사용자에게 `tasks/`·`_local/` 위치와 "`mah:orchestrate`가 로드돼야 워커를 부를 수 있다"는 점을 안내한다.

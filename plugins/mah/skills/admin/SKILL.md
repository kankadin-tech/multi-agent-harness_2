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
  `.harness/manifest.json`(루트 마커), `CLAUDE.md`에 관리 블록 삽입. 기존 `CLAUDE.md` 내용은 보존하고
  블록만 덧붙인다(마커 `<!-- mah:start … -->`/`<!-- mah:end -->`, 멱등).
- 조상이나 후손 폴더에 이미 하네스 루트가 있으면 거부한다. 루트가 겹치면 현재 폴더에서 위로 가장
  가까운 루트만 유효하기 때문에, 의도한 중첩일 때만 `--allow-nested`로 넘긴다.
- 설치 후: `mah doctor` → 아래 "모델 핀" 설정 → 워커 백엔드를 쓰는 프로젝트면 `mah config validate`.

## mah migrate — 레거시 풀 설치본 → 얇은 설치

```bash
mah migrate [--target D] [--execute]
```

- 기본은 dry-run. 무엇을 옮기고 무엇을 남길지 목록으로 보여 준다. 사용자가 확인하면 `--execute`.
- 실행 전 백업을 `~/.claude/multi-agent-harness/backups/`에 만든다.
- 레거시 시스템 파일(규칙 문서·어댑터·hooks·템플릿·에이전트 정의)은 **삭제하지 않고** `_local/legacy/`로
  옮긴다. `tasks/`와 `_local/`의 사용자 데이터는 그대로다.
- 레거시 `CLAUDE.md`의 규칙 본문은 관리 블록으로 교체된다. 사용자가 손으로 덧붙인 내용은 보존된다.
- 프로젝트 고유 설정(gemini 핀·timeout·커스텀 role 등 레거시 `backends.json`에서 바꿨던 값)은
  `_local/backends.override.json`으로 옮겨진다. 결과는 `mah config show`로 확인한다.
- **Codex 하네스와 같은 루트를 쓰는 동거 프로젝트**: `_shared/`·`_templates/`·`AGENTS.md`·`.codex/`는
  그대로 둔다(Codex 측이 계속 읽는다). 이 경우 기존 `_shared/backends.json`이 플러그인 기본값 자리를
  대신하므로, 유효 설정은 역시 `mah config show`로 본다.
- 실행 후 `mah doctor`로 확인하고, 문제가 있으면 `mah rollback`.

## mah rollback — 되돌리기

```bash
mah rollback [--target D]
```

가장 최근 백업(`~/.claude/multi-agent-harness/backups/`)으로 되돌린다. 되돌리기 전에 어느 백업을
쓸지 사용자에게 보여 준다. `migrate --execute` 이후 만든 `tasks/` 산출물은 백업에 없으므로, 되돌리기
전에 그 사실을 알린다.

## mah doctor — 점검

```bash
mah doctor [--target D] [--tasks] [--scan DIR]
```

- 기본: 루트 마커·관리 블록 정본 일치·`_local/` 스캐폴드·플러그인 버전·유효 설정 유효성·워커 CLI
  가용(codex·agy)·hook 배선을 본다. FAIL이 있으면 워커 호출이 조용히 실패하므로 해소 전에는 작업을
  시작하지 않는다.
- `--tasks`: `tasks/*/task.md`의 status↔log 불일치, `[VERIFICATION]` 없는 `done`, 예산 초과 흔적을 본다.
- `--scan DIR`: DIR 아래의 모든 하네스 루트(레거시 포함)를 찾아 상태를 표로 낸다. 이전 대상을 고를 때 쓴다.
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
- **gemini 워커**: `_local/backends.override.json`에 핀을 둔다. `agy models`로 가용 목록을 대조해
  최신 세대·최상위 티어인지 확인하고 `mah config validate`로 마무리한다.
- 점검 주기와 티어 판단 기준은 `mah:orchestrate`의 `references/model-policy.md`.

## 설치 직후 권장

1. `mah doctor` PASS
2. 모델 핀 설정 + 실측 1회(위)
3. 최상위 모델의 안전장치 오탐이 반복될 수 있는 도메인(생물의학·보안 등)이면 `safety-guide` 스킬이
   있을 때 함께 실행한다. 스킬이 없으면 그 사실만 보고한다 — 가이드 본문을 손으로 창작하지 않는다.
4. 사용자에게 `tasks/`·`_local/` 위치와 "`mah:orchestrate`가 로드돼야 워커를 부를 수 있다"는 점을 안내한다.

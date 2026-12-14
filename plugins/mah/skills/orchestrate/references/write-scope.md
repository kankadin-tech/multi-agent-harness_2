# 쓰기 정책 — 워커가 어디에 쓸 수 있나

## 기본 권한

| 워커 | 기본 쓰기 | 외부 repo 쓰기 |
|--------|------------|--------------|
| claude-main | 없음 — 반환 텍스트를 Orchestrator가 기록 | 없음 |
| codex-main | `tasks/<task>/` 내부 산출물·diff | 조건부(아래 4조건) |
| codex-critic | 없음 — Orchestrator 경유 | 없음 |
| gemini | 없음 — envelope를 Orchestrator가 기록 | 없음 |

외부 CLI 워커의 쓰기 경계는 문서가 아니라 sandbox + cwd가 집행한다(값은 `mah config show`).

## `write_scope` 값

- `none` — 쓰기 금지(codex-critic 등 read-only 기본값)
- `tasks-only` — `tasks/<task>/` 내부만(codex-main 기본 동작. 외부 repo는 건드리지 않는다)
- `"src/**, tests/**"` 같은 경로 패턴 — 외부 repo의 해당 경로만. 아래 4조건을 모두 충족할 때만 유효

## codex-main 외부 repo 쓰기 4조건 (모두 충족)

1. `brief.md`에 `target_repo: <절대 경로>` 명시
2. `brief.md`에 `write_scope: <허용 경로 패턴>` 명시(예: `src/**`, `tests/**`)
3. `task.md`의 `workers_approved`에 해당 워커 항목이 있고 `write_scope`도 함께 승인됨
4. `log.md`에 `[APPROVAL]` 태그로 외부 쓰기 승인을 별도 기록

하나라도 빠지면 `tasks/<task>/` 내부에만 산출한다(diff·patch 형태 권장, 사용자가 직접 적용).
4조건을 채웠을 때만 디스패처가 cwd를 `target_repo`로 바꾼다.

## 경계

- 직접 쓰기 가능한 워커도 `_local/`, 다른 작업 폴더에는 쓰지 않는다.
- `target_repo`/`write_scope`가 바뀌면 기존 승인은 무효다 — 새 승인 전에는 artifacts diff로 제한(reentry.md).
- `target_repo` 묻는 시점: engineer 워커가 `planned_workers`에 있거나 코드·문서·이미지를 만드는 작업이면
  task.md를 채우기 전에 짧게 묻는다. 분석·리뷰·요약·기획만 하는 작업이거나 사용자가 요청에 경로를
  이미 적었으면 묻지 않는다.

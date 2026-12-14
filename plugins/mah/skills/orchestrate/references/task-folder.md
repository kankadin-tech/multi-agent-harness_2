# Task 폴더 — 구조와 생성 절차

## 폴더 구조

```
tasks/<task-name>/
├── task.md              # 필수. 상태·승인·예산. 형식은 templates/task.md 그대로
├── context.md           # 필수. 현재 스냅샷, ≤ 1500자 한글 / 300단어 영문
├── log.md               # 필수. append-only
├── sources/             # 선택. 원본 자료(긴 문서, 참고 spec 등). 경로로만 참조
├── workers/             # 워커 호출 시 동적 생성
│   ├── .calls.log       # 호출 원장 — 게이트·디스패처가 자동 기록. 손으로 쓰지 않는다
│   └── <role>/          # claude-main | codex-main | codex-critic | gemini | (override로 추가한 role)
│       ├── brief.md     # templates/worker-brief.md. ≤ 1200자 한글 / 240단어 영문
│       ├── result.md    # templates/worker-result.md. 응답을 받은 뒤 생성
│       └── brief-fix.md / result-fix.md   # 재호출 시
└── artifacts/           # 선택. 워커 산출물 원본(생성 코드, 이미지 등). result.md에는 경로만
```

`task.md`는 `## 메타` yaml 펜스 + `## Goal` 구조를 유지한다(frontmatter `---` 금지). 외부 모니터
도구가 이 형식을 파싱하고, yaml 블록이 둘(메타 + Worker Plan)이라는 점도 파서가 전제한다.

## 생성 절차

### 1. 폴더 + 필수 파일

```bash
mah task new <task-name>     # templates에서 task.md · context.md · log.md 생성
```

새 폴더가 기존 작업의 후속·핸드오프·하위 단계라면 생성 전에 `reentry.md`의 "새 작업 폴더 생성
게이트"를 먼저 적용한다(사용자 확인 + parent/context/메모리 연결).

### 1.5. target_repo 확인 (외부 산출물 작업인 경우)

engineer 워커가 `planned_workers`에 있거나 코드·문서·이미지를 만드는 작업이면 task.md를 채우기 전에 짧게 묻는다:

> "이 작업의 산출물이 들어갈 외부 폴더(target_repo)가 있나요?
> (예: ~/projects/my-app. 없으면 tasks/<task>/artifacts/에 diff로 남깁니다)"

답을 task.md Notes 또는 후속 brief.md의 `target_repo` 필드에 기록한다.
묻지 않는 경우: 분석·리뷰·요약·기획만 하는 작업, 사용자가 요청에 이미 경로를 적은 경우.

### 2. task.md 채우기

- `status: pending` → 진행에 따라 갱신
- Goal · Constraints · Acceptance Criteria 작성
- `planned_workers`에 routing.md 참조해 최소 set만
- `workers_approved`는 비워 두고 승인 후 채움, `max_worker_calls`는 일괄 승인 시 함께 확정(approval.md)

### 3. context.md

- 현재 시점 스냅샷만(히스토리는 log.md). 한도는 `wc -m`/`wc -w`로 측정
- 긴 자료는 `sources/`에 두고 경로로 참조

### 4. 워커 호출 (승인 후)

```bash
ROLE=codex-main
mkdir -p tasks/<task>/workers/$ROLE
cp <plugin>/templates/worker-brief.md tasks/<task>/workers/$ROLE/brief.md   # 또는 templates 내용을 그대로 작성
wc -m tasks/<task>/workers/$ROLE/brief.md   # ≤ 1200 (한글)  /  wc -w ≤ 240 (영문)
```

- codex-main / codex-critic brief 상단에 `target_repo`·`write_scope` 필수(write-scope.md)
- 호출법은 workers.md — 네이티브(Agent `mah:claude-main`) 또는 `mah call <role> <brief>`
- `result.md`는 **응답을 받은 후** 생성한다(사전 빈 파일 생성 금지). 외부 CLI 워커가 직접 쓴 경우는
  형식만 worker-result.md에 맞게 정리

### 5. 검증 → 로그 → 완료

- `result.md`의 Verification Checklist 실행 → `log.md`에 `[VERIFICATION]`
- `task.md` `status: done`(hook이 `[VERIFICATION]` 존재를 확인한다) → `log.md` `[COMPLETE]`
- 교훈은 `_local/learnings.md`, 볼트 전송은 `mah export <task>`(vault-bridge.md)

## 명명 규칙

- 작업 폴더명: `kebab-case` 또는 `YYYYMMDD-keyword` 권장. 한글도 동작하지만 영문 권장(도구 호환성)

## 안티패턴

- 작업 폴더 안에 별도 `CLAUDE.md` 만들기(루트 관리 블록만 사용)
- `context.md`에 히스토리 누적(그건 `log.md` 역할)
- `brief.md`에 파일 내용 붙여넣기(경로로 전달. 격리 cwd 워커용 `@inline:` 마커는 예외)
- 사용 안 할 워커 폴더 미리 생성(동적 생성 원칙)
- 워커별 폴더 대신 `<role>_brief.md`처럼 납작하게 두기

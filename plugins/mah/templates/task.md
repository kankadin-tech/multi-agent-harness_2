# [작업명]

## 메타

```yaml
status: pending
# 가능한 값:
#   pending          작업 정의 완료, 시작 전
#   in_progress      orchestrator 작업 진행 중
#   waiting_<role>   특정 worker 응답 대기 (예: waiting_codex-main)
#   reviewing        worker 결과 검증 중 (사용자 확인 단계)
#   done             완료 — log.md에 [VERIFICATION]이 있어야 hook이 허용한다
created: <YYYY-MM-DD>
updated: <YYYY-MM-DD>
priority: medium  # high | medium | low
max_worker_calls: 6  # 이 작업의 worker 호출 총 예산. 초과 호출은 hook이 거부한다 — 사용자 확인 후 이 값을 올린다
# parent: <부모 task명>   # 기존 작업의 후속·핸드오프·하위 단계일 때만
```

## Goal

한 문장으로. 무엇을 완료 상태로 볼 것인가.

## Constraints

- 제약 1
- 제약 2

## Acceptance Criteria

- [ ] 기준 1
- [ ] 기준 2

## Worker Plan

```yaml
# 모든 worker는 사용 전 승인 필요. 비어 있으면 hook이 모든 워커 호출을 거부한다.
workers_approved: []
# 승인 예시:
# - worker: claude-main
#   approved_at: <YYYY-MM-DD>
#   purpose: 구체적 목적
#   approved_by: user

# mah:orchestrate의 references/routing.md 참조하여 최소 set만 명시. 기본은 모두 주석 처리.
planned_workers: []
# 예시 (필요한 것만 주석 해제):
# - role: claude-main
#   purpose:
# - role: codex-main
#   purpose:
# - role: codex-critic
#   purpose:
# - role: gemini
#   purpose:
```

## Context Snapshot

<!-- context.md에서 핵심만 요약. 1500자(한글)/300단어(영문) 이하. -->
<!-- 전체 배경은 sources/에 두고 경로로 참조: sources/background.md -->

## Notes

<!-- 기타 orchestrator 판단에 필요한 메모 (예: claude-main 호출 근거, 하위 티어 모델 사용 근거) -->

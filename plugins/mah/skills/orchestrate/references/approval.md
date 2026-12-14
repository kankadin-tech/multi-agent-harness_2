# 승인 — 절차 · 기록 형식 · 예산

## 원칙

모든 워커 호출은 작업별로 사용자 승인을 받는다(claude-main 포함 전체 풀). 승인은 `task.md`의
`workers_approved`에 기록되고, hook이 그 기록을 읽어 판정한다 — 문서 규약이 아니라 코드다. 거부되면
사유와 해소 방법이 함께 나오므로 그대로 해소한다. 우회 스위치 `MULTIAGENT_SKIP_APPROVAL_GATE=1`은
사용자만 쓴다(사용 시 경고가 남는다).

**승인 대상이 아닌 것**
- Orchestrator의 내부 추론 — 워커 호출이 아니다
- 호스트 네이티브 서브에이전트의 **read-only 탐색**(코드베이스 파악·검색) — 산출물을 만들지 않으므로
  brief·result 기록이 필요 없다. 산출물을 만드는 위임은 워커 풀(`mah:claude-main`·`mah call`)로만 한다.
  다른 서브에이전트로 우회하면 brief·result·원장이 비어 감사가 끊긴다.

## 승인 절차

1. Orchestrator가 워커 필요성을 판단한다(routing.md).
2. 사용자에게 승인을 요청한다 — 어떤 워커를, 무슨 목적으로, 예상 호출 횟수(쿼터 영향 포함).
   **일괄 승인을 받을 때 예산도 함께 확정한다**: `planned_workers` 기준 예상 호출 수 + 재시도 여유분으로
   `max_worker_calls`를 설정해 승인받는다. 그러면 예산 게이트는 계획을 벗어난 폭주에만 발동하고 정상
   진행 중에는 사용자를 중단시키지 않는다.
3. 승인 시 `task.md`의 `workers_approved`에 추가한다.
4. `log.md`에 `[APPROVAL]` 태그로 승인을 기록한다.
5. 이후 그 작업 안에서는 같은 워커 재승인이 필요 없다.

**승인 예외**
- 동일 작업 재호출: `workers_approved`에 이미 있으면 재승인 불필요
- 검증 실패 후 재시도: 승인된 워커 범위 안에서 자동 허용(예산은 소모한다)

## 호출 예산

- `task.md` 메타의 `max_worker_calls`(없으면 6)가 그 작업의 워커 호출 총 예산이다.
- 초과 호출은 hook이 거부한다. 해소 경로는 **사용자 확인 후 `task.md`의 `max_worker_calls`를 올리는
  것**이다 — 그 편집 자체가 감사 기록이 된다. 올린 사실은 `log.md`에 `[DECISION]`으로 남긴다.
- 자동 재시도(reentry.md 3단계의 1회 재시도)도 예산에 포함된다.
- 실제 소모량은 `tasks/<task>/workers/.calls.log`(게이트·디스패처 자동 기록)로 확인한다.
- 최상위 모델의 안전장치가 호출을 하위 모델로 폴백시켜도 그것은 실패가 아니다. 재호출로 예산을
  소모하지 않는다(model-policy.md).

## 승인 기록 형식 (`task.md`의 Worker Plan 블록)

```yaml
workers_approved:
  - worker: claude-main
    approved_at: <YYYY-MM-DD>      # date +%Y-%m-%d
    purpose: 설계·아키텍처 초안 (strategist) — 호출 근거: 독립 2차 패스
    approved_by: user
  - worker: codex-main
    approved_at: <YYYY-MM-DD>
    purpose: 설계 기반 대규모 구현·테스트 (engineer)
    approved_by: user
    write_scope: "src/**, tests/**"   # 외부 repo 쓰기를 함께 승인할 때만
  - worker: codex-critic
    approved_at: <YYYY-MM-DD>
    purpose: 산출물 리뷰·비평 (reviewer)
    approved_by: user
```

날짜만 쓴다(`HH:MM` 없음). 외부 repo 쓰기 승인은 `write_scope`를 항목에 함께 적고 `log.md`에
`[APPROVAL]`을 별도로 남긴다(write-scope.md 4조건).

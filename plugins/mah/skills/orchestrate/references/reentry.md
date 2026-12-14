# 재진입 프로토콜 — 기존 작업에 다시 들어갈 때

이미 `tasks/<task>/`가 있는 작업을 다시 만질 때(특히 맥락 0인 새 세션) 적용한다. 끝난 작업이라도
콜드 세션이 맨손으로 시작하지 않게 한다. 재진입 시에도 승인 게이트·외부 쓰기 4조건은 그대로 유효하다.

## 1단계 — 재정박 (re-anchor)

어떤 액션(편집·워커 호출) 전에도 먼저 읽는다:

1. `task.md` — goal · **status** · `workers_approved` · `max_worker_calls`
2. `context.md` — 현재 스냅샷, 채택(authoritative) result 경로
3. `log.md` 최근 항목 — 특히 마지막 `[WORKER_CALL]`/`[VERIFICATION]`
4. 관련 `workers/<role>/brief.md`·`result.md`(`-fix` 판 포함)
5. `tasks/<task>/workers/.calls.log` — 실제 나간 호출 수(예산 잔량 판단)

읽기 전에 행동하지 않는다.

## 2단계 — 분기 판단

`result.md` 유무만으로 판단하지 않는다 — status·log·brief를 함께 본다.

**status↔log 불일치 검사를 가장 먼저 한다.** 아래 분기들은 status를 신뢰해 판단하므로, 불일치면
log(append-only 정본)를 신뢰해 status를 실제에 맞게 정정하고 `[DECISION]`을 기록한 뒤, 정정된 status로
분기를 다시 적용한다. 불일치는 단독 종착 분기가 아니라 정규화 단계다.

| 분기 | 판정 | 행동 |
|---|---|---|
| 초기 실행 | brief·result 모두 없고 status `pending` | 정상 Lifecycle |
| 응답 대기/지연 | status `waiting_<role>`이거나 log에 `[WORKER_CALL]`만 있고 result 없음 | 초기 실행이 아니다. 워커 hang인지 늦게 도착할 응답인지 먼저 확인. hang이면 3단계 |
| 부분 재실행 | 특정 워커 result만 미흡·검증 미통과 | 그 워커만 재호출(routing.md "워커 추가 조건"). 다른 결과는 보존 |
| 기존 결과 개선 | 기존 result를 입력으로 개선 | 이전 result를 덮지 말고 `result-fix.md`로 버전 보존. **채택 result 경로를 `context.md`에 명시**(어느 것이 최신인지 모호하게 두지 않는다) |
| 새 입력 | 입력이 바뀜 | 이전 산출물 보존하고 새 result로. 범위가 다르면 새 작업 폴더(아래 분리 게이트). **`target_repo`/`write_scope`가 바뀌면 기존 승인은 무효** — 새 승인 없이는 외부 쓰기 없이 artifacts diff로 제한 |

### 새 작업 폴더 생성 게이트 (분리·핸드오프·후속 단계)

기존 작업의 *후속·제작·핸드오프·하위 단계*를 별도 폴더로 분리하려면(경로 불문 — `tasks/<new>/`가
기본이나 `tasks/` 밖·기존 폴더 재사용 포함) **먼저 사용자에게 폴더 구조(분리 여부·폴더명)를 확인받는다.**
done 처리된 작업의 핸드오프라도 자동 분리하지 않는다 — 사용자가 폴더를 직접 봐야 알게 되는 *우연
발견*은 추적 실패다.

분리가 일어나면(사용자가 먼저 분리를 지시한 경우에도) **즉시** 연결고리를 채운다:

1. 새 `task.md` 메타에 `parent: <부모 task>` 명시
2. 새 `context.md`에 부모의 *authoritative 산출물*(`result.md`/`result-fix.md`·`artifacts/` 경로)과
   log 핵심 구간을 '필독 입력'으로 **경로만** 명시
3. 메모리 인덱스를 쓰는 환경이면 그 인덱스(예 `MEMORY.md`)에 부모↔자식 포인터 1줄

사용자가 명시적으로 분리를 요청했으면 확인 절차는 면제되지만 ①~③ 연결고리는 면제되지 않는다.
예외: 사용자가 기존 작업과 *독립된* 신규 작업이라고 명시한 경우만 정상 Lifecycle.

## 3단계 — 에러 후 진행 (워커 실패·hang·상충)

- **실패/타임아웃** → 1회 재시도(예산에 포함된다). 재실패 시 진행을 통째로 멈추지 말고 누락을
  `result.md`·`log.md` `[ERROR]`에 명시하고 가능한 부분만 진행한다.
- **결과 상충**(병렬·재실행 간) → 삭제하지 않는다. 양쪽 출처 병기, 권위 우선순위·사실검증으로 해소,
  `log.md` `[DECISION]` 기록(routing.md Fan-in 규칙과 동일).
- 재개 시 `task.md`의 status를 `in_progress`로 되돌린다.

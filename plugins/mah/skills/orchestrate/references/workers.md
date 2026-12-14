# 워커 — 역할별 호출법과 실측 함정

슬롯 배정은 `capability-profile.md`, 모델은 `model-policy.md`, 쓰기 범위는 `write-scope.md`.
sandbox·cwd·timeout·모델 핀 같은 **실행 파라미터 값은 이 문서에 적지 않는다** — 유효 설정은
`mah config show`가 정본이다(플러그인 기본값 위에 `_local/backends.override.json`을 깊은 병합한 결과).

## 두 가지 호출 경로

| 경로 | 워커 | 호출 | 결과 |
|---|---|---|---|
| 네이티브 | claude-main | Agent 도구, `subagent_type: mah:claude-main` | 반환 텍스트를 Orchestrator가 `result.md`에 기록 |
| 디스패처 | codex-main · codex-critic · gemini (외부 CLI) | `mah call <role> tasks/<task>/workers/<role>/brief.md` | JSON envelope. `stdout`을 `result.md`에 기록 |

두 경로 모두 승인 게이트를 지난다 — Agent 호출은 PreToolUse hook이, `mah call`은 디스패처 진입부가
`task.md`의 `workers_approved`·`max_worker_calls`를 판정한다. 통과한 호출은 디스패처·게이트가
`tasks/<task>/workers/.calls.log`(호출 원장)에 자동 기록한다. 워커 CLI(codex·agy)를 셸에서 직접 치거나
codex MCP 도구(`mcp__codex__*`)를 직접 부르면 hook이 거부한다 — 원장·게이트를 건너뛰기 때문이다.
거부되면 `mah call`로 바꾼다.

## claude-main (strategist)

- **호출 조건**: 기본은 Orchestrator 직접 처리. 컨텍스트 격리(메인 컨텍스트를 쓰지 않고 대용량 자료
  소화) 또는 독립 2차 패스(결론을 백지에서 재도출)가 실제로 필요할 때만 부르고 근거를 `task.md`에 남긴다.
- **호출**: Agent 도구
  - `subagent_type`: `mah:claude-main` (플러그인 `agents/claude-main.md`)
  - `prompt`: brief.md 내용 그대로
  - `description`: 짧은 작업명(3~5 단어)
  - `isolation: worktree` — 대상 repo를 건드리는 작업에서 격리가 필요할 때. cwd가 git repo가 아니면
    worktree 생성이 실패하므로 그때는 격리 없이 호출한다.
  - `model`은 지정하지 않는다. 사용자 settings의 `CLAUDE_CODE_SUBAGENT_MODEL`이 정한다(model-policy.md).
- **권한**: 메인 세션의 권한 모드를 상속한다. 하네스 게이트(`workers_approved`, 외부 쓰기 4조건)는 별개로 유지.
- **파일 쓰기**: 직접 쓰지 않는다. 반환 텍스트를 Orchestrator가 `result.md`에 기록한다.
- **비용**: 별도 모델 호출이므로 승인·예산·쿼터 대상. Orchestrator의 내부 추론과 다르다.
- **함정 — 큰 코드 산출물**: 수백 줄 코드를 텍스트로 받으면 정체불명 오타 토큰이 섞일 수 있다.
  손으로 옮기지 말고 기계적으로 추출한 뒤 저장 전에 검증한다(알려진 garbage 토큰 부재, 괄호 균형,
  기대 키워드 grep, `node --check` 등). 재호출 산출물도 같은 파이프라인.

## codex-main (engineer · computer-use)

- **용도**: 대규모 구현·리팩토링, 코드베이스 분석, 테스트 작성·실행, diff 생성, 로컬 CLI 검증,
  브라우저 조작·도구 워크플로우 자동화, 이미지 생성(내장 이미지 도구).
- **호출**: `mah call codex-main tasks/<task>/workers/codex-main/brief.md`
- **brief 필수 필드**(Orchestrator가 사용자에게 `target_repo`를 먼저 묻고 채운다 — 분석·리뷰·요약 작업은 예외):
  ```yaml
  target_repo: /absolute/path/to/repo                   # 없으면 N/A
  write_scope: none | tasks-only | "src/**, tests/**"   # write-scope.md
  ```
- **안전 경계**: 승인정책이 아니라 **sandbox + cwd**다 — 워커는 헤드리스라 승인 프롬프트에 답할 채널이
  없다. 기본 cwd는 `tasks/<task>/`이고 외부 쓰기 4조건을 모두 충족할 때만 `target_repo`로 바뀐다.
  현재 값은 `mah config show`.
- **파일 쓰기**: 기본은 `tasks/<task>/` 내부 산출물·diff. 어느 경우에도 다른 작업 폴더·`_local/`은 쓰지 않는다.
- **함정 — 긴 호출**: 2~3분을 넘기면 첫 의심은 외부 도구 hang이지 모델이 아니다. codex 세션 로그
  (`~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`)의 이벤트 타임스탬프 간격으로 어느 호출에서 막혔는지
  바로 보인다.
- **함정 — 취소·거부 뒤 잔여 실행**: 호출을 중단해도 백엔드가 끝까지 돌아 파일·부수 효과가 남을 수 있다.
  중단한 직후 대상 디렉터리 상태를 확인한다.
- **함정 — 이미지 생성**: "seamless/tileable" 결과는 신뢰하지 않는다. multimodal 검수를 붙이거나
  균질 미세패턴으로 재생성 요청한다.

## codex-critic (reviewer)

- **용도**: 리뷰 대상 산출물을 실제 repo·파일·CLI 관점에서 리뷰·비평. 실현 가능성, 비용, 테스트
  커버리지, 사이드 이펙트. adversarial 리뷰가 역할이다 — 단순 확인용으로 격하하지 않는다.
- **선행 조건**: 리뷰 대상 산출물 경로가 존재한다 — 보통 선행 워커의 `result.md`, 또는 brief에 명시된
  기존 코드·문서·소스. 특정 워커 전용이 아니다.
- **호출**: `mah call codex-critic tasks/<task>/workers/codex-critic/brief.md`
  - brief에 "비평 모드" 명시, `target_repo` 명시(비평 대상 컨텍스트), `write_scope: none`
  - sandbox는 읽기 전용으로 고정돼 있다(`mah config show`로 확인) — codex-main과의 유일한 차등.
- **파일 쓰기**: 없음. Orchestrator 경유.
- **작업당 1회 원칙**. 재호출은 검증 실패 시에만.
- **비평을 받아들이는 법**: 맹신도 맹기각도 아니다. Orchestrator가 비평을 직접 재현한다(순수함수는
  단위테스트로, 구조 결함은 정적 grep으로). 재현된 것만 반영하고 2차 검수 호출을 아낀다.

## gemini (multimodal)

- **용도**: 이미지·스크린샷·다이어그램 분석, 50페이지+ 문서 스캔, 제3자 시각의 검토.
- **호출**: `mah call gemini tasks/<task>/workers/gemini/brief.md` → JSON envelope. 백엔드는 Antigravity
  `agy` CLI(헤드리스). MCP 브리지 경로는 없다.
- **격리 cwd**: gemini는 격리된 임시 폴더에서 돌므로 격리 밖 파일을 열면 권한 프롬프트 → 비대화 자동
  거부로 죽는다. 그래서 **필요한 자료는 brief에 인라인한다**:
  - 텍스트 파일: brief에 `@inline: /절대/경로` 한 줄(줄 시작). `mah call`이 전문을 프롬프트에 전개한다.
  - 이미지·PDF 1건: 분석 대상의 **절대경로를 brief 본문에 직접** 적는다. 단일 미디어는 정상 처리된다.
    격리 cwd에서 미디어 접근이 거부되면 Orchestrator 경유로 대체한다.
  - 소스 코드 검토: 디렉터리나 다수 파일 순회를 시키지 않는다 — 헤드리스 agy가 타임아웃으로 전멸한다.
    필요한 스니펫을 `@inline:`으로 넣고 "파일 열지 말 것"을 명시한다(인라인 호출은 수십 초에 끝난다).
- **agy를 손으로 부르지 않는다**. `--add-dir`·`--dangerously-skip-permissions`를 쓰지 않는다 —
  각각 stdin hang·auto-mode classifier 차단의 원인이며, 이를 "비전 구조적 불가"로 오진한 사례가 있다.
- **함정 — exit 0인데 stdout 빈 문자열**: stderr에 `a tool required the "<도구>" permission that headless
  mode cannot prompt for`가 있으면 권한 거부다. 성공으로 오판하기 쉽다. brief에 "웹 도구만 쓰고 셸은
  쓰지 말 것"을 명시하면 대부분 해소된다.
- **함정 — 플래그 사망**: CLI 버전업으로 플래그가 소리 없이 부러진다. 증상이 "응답은 오는데 내용 무관·
  사용량 0"이면 프롬프트 미전달을 의심하고 `agy --help`에서 플래그부터 확인한다. 스모크는 정본
  경로(`mah call`)로 1회 — 손 호출로 우회 진단하면 정본이 죽은 걸 놓친다.
- **폴백**: 모델 강등 폴백(같은 인증) 다음에 API 폴백(독립 인증, `GEMINI_API_KEY` 필요)이 있다. 키가
  없으면 디스패처가 호출 시작 시 경고하고 1차 실패 시 폴백 없이 실패한다(사유는 envelope
  `stderr_sanitized`). 시간 제한 작업에서 gemini에 의존하기 전 경량 스모크 1회로 가용성을 확인한다.
- **출력 검증**: 격리 모델이 낸 *시스템 사실 주장*·인용·수치는 권위문서·실측으로 교차검증 후에만
  채택한다(never-trust-upstream은 리뷰어 출력에도 적용).
- **파일 쓰기**: 없음. envelope를 Orchestrator가 기록.

## 공통

- **재호출(fix iteration)**: 별도 폴더를 만들지 말고 같은 워커 폴더에 `brief-fix.md`/`result-fix.md`로
  진행한다. 1차 산출물·승인 기록이 보존되고 이력이 드러난다. 채택 result 경로는 `context.md`에 명시.
- **brief는 그 워커의 그 작업용으로 재구성**한다. 앞 작업 요약을 그대로 넘기지 않는다.
- **brief에 "사용자에게 질문" 지시를 넣지 않는다**. 워커는 one-shot/headless다. 대신 가정 명시·표면화
  규약(템플릿 고정 블록)이 그 역할을 한다.
- 워커 결과는 검증 전에 채택하지 않는다. 워커의 자기평가도 검증 대상이다.

# 모델 정책 — 모든 워커는 그 시점의 최상위 모델을 쓴다

이 문서에는 모델 ID를 적지 않는다. ID는 환경이 소유하는 사실이고 문서에 구우면 세대마다 썩는다.
어떤 워커가 지금 무엇으로 도는지는 아래 "정본 위치"에서 읽는다.

## 원칙

워커는 one-shot으로 돌고 결과를 Orchestrator가 검증하므로, 모델 품질이 곧 산출물 품질이다.
비용 절감을 위해 하위 티어로 내리는 것은 기본값이 아니라 예외이며, 그 경우 `task.md` Notes에 근거를 남긴다.

**자동 추적은 불가능하다.** 별칭은 조용히 뒤처지고(상위 세대가 가용한데도 별칭이 구세대로 해석된
실측 사례가 있다) 핀은 낡는다. 따라서 **핀 + 주기 점검**이 유일한 방법이다. 점검은 하네스 작업
시작 전이나 분기 1회.

## 정본 위치 — 워커별로 누가 모델을 정하나

| 워커 | 정본 | 비고 |
|---|---|---|
| claude-main | 사용자 `~/.claude/settings.json`의 `env.CLAUDE_CODE_SUBAGENT_MODEL` | 에이전트 정의에 `model:`을 두지 않는다. 한 곳에서 정하고 프로젝트마다 복제하지 않기 위해서다 |
| codex-main · codex-critic | 사용자 `~/.codex/config.toml` 기본값 | 하네스에 핀하지 않는다 — 이중 관리하면 둘이 어긋난다. brief나 override로 바꾸는 것은 예외 |
| gemini | `_local/backends.override.json`의 모델 핀(없으면 플러그인 기본값) | agy는 별칭을 제공하지 않으므로 핀 + 점검이 유일한 방법 |

유효 설정은 `mah config show`, 유효성은 `mah config validate`.

## 점검 절차

- **claude-main**: `claude --model <설정값> -p hi --output-format json`의 `modelUsage` 키가 **실제 과금된
  모델**이다. 이것이 유일한 진실원천이다(호출 1회가 유료). 새 세대가 보이면 settings의 env 값을 갱신한다.
  - 전체 모델 ID는 그 환경의 availableModels allowlist 검증을 거친다 — **allowlist에 없으면 경고 없이
    부모 모델을 상속**한다. 접근권이 없는 환경에서는 조용히 다른 모델로 돈다. 설치 직후 1회 점검이
    필요한 이유다. 접근권이 없으면 그 환경에서 쓸 수 있는 최상위 모델로 낮추고 `log.md`에 근거를 남긴다.
  - `result.md`에는 실제 실행 모델이 기록되지 않으므로 로그만으로는 구분되지 않는다.
  - 추론 강도(effort): 에이전트 정의에 `effort`가 없으면 세션 `/effort` 값을 상속한다. 최상위 모델을
    쓰는 취지상 세션 effort를 낮게 두지 않는다.
- **codex**: `~/.codex/config.toml`의 `model`이 그 시점 최상위인지, `model_reasoning_effort`가 `high`인지
  확인한다. 하네스에서 강제할 수단은 없다 — 사용자 config에서 지켜져야 한다.
- **gemini**: `agy models`로 가용 목록을 뽑아 핀이 여전히 최신 세대·최상위 티어인지 대조한다.
  새 세대나 동세대 상위 티어가 보이면 override의 핀을 갱신하고 `mah config validate`를 돌린다.

**티어 판단**: 같은 세대면 flagship 티어 > 경량 티어. 세대와 티어가 엇갈리면(신세대 경량 vs 구세대
flagship) **최신 세대를 우선**한다.

## 언제 실측하나

- **모델을 확정해야 하는 작업**(재현성 요구 산출물, 모델 비교·벤치마크)이면 실측하고 결과를 `log.md`에
  `[DECISION]`으로 기록한다.
- **일반 작업**이면 설정값을 신뢰하고 진행한다. 매 호출을 검증하는 것은 과설계다.

## 안전장치 폴백은 수용한다

최상위 티어 모델은 광범위한 안전장치가 일상 작업을 오탐 플래그해 하위 모델로 자동 전환시킬 수
있다(차단이 아니라 모델 폴백, 산출물 품질 손해 없음). 폴백을 실패로 읽고 같은 작업을 다시 부르지
않는다 — 재호출은 `max_worker_calls`만 소모한다. 오탐 표면을 줄이는 요령은 전역 원칙(민감·dense
콘텐츠는 파일로, 작업 성격을 한 줄로 명시)을 따른다. codex·gemini는 별개 폴백 체인을 가진다
(`mah config show`의 `fallbacks`).

## strategist 슬롯과 모델 동일성

워커 모델이 Orchestrator와 같은 동안 claude-main 호출로 얻는 것은 모델 다양성이 아니라 컨텍스트
격리와 독립 2차 패스뿐이다. 그래서 strategist 기본은 Orchestrator 직접 처리다. 모델이 달라지면
(새 세대 출시로 한쪽만 갱신되는 경우 포함) 다양성이 회복되므로 `capability-profile.md`에서 재판정한다.

# Worker Routing Rules

## 2층 라우팅 — 안정층/가변층

이 파일의 decision tree는 **작업 유형 → 능력 슬롯**을 정한다(안정층 — 모델 세대가 바뀌어도 유효).
**슬롯 → 담당 배정**의 정본은 `_shared/capability-profile.md`(가변층)다.
신모델 출시·판정 변경 시 **프로필만 갱신**한다 — 이 파일의 슬롯 정의는 손대지 않는다.
아래 트리의 담당명은 현 프로필 배정의 병기(편의 사본)다 — 프로필과 어긋나면 **프로필이 이긴다**.

## Decision Tree

```
작업 성격 파악 → 능력 슬롯 → 담당 (배정 정본: capability-profile.md)
│
├── [engineer·computer-use] 현재 Codex Orchestrator가 직접 처리 가능한
│   구현 · 테스트 · 로컬 검증 · 브라우저 조작 단일 작업?
│   └── worker 호출 없이 진행 (두 슬롯의 기본 담당 = Orchestrator 자신)
│
├── [engineer] 구현 / 코드 분석 / 테스트 / diff / 로컬 검증 / 이미지 생성이 크고 분리 가능?
│   └── codex-main
│
├── [strategist] 설계 · UI/UX 디자인 · 전략 · 문체가 중요한 산출물?
│   └── Orchestrator가 생성 → 완성 후 claude-critic 품질 게이트 권장
│      (critic은 리뷰 대상 산출물이 먼저 있어야 함 — 최초 생성에 직접 라우팅 금지)
│
├── [reviewer] 산출물의 독립 리뷰 / 비판적 검증?
│   └── claude-critic
│
├── [multimodal] 이미지 · 스크린샷 분석 / 50페이지+ 문서 / 제3자 시각의 검토?
│   └── gemini
│
└── 판단 어려움?
    └── Orchestrator가 먼저 범위를 좁히고, 필요한 worker만 사용자 승인 후 추가
```

## 복합 작업 우선순위

1. **Orchestrator 우선**: 별도 worker 호출 전에 현재 Codex 세션의 추론·로컬 도구로 해결 가능한지 판단한다.
2. **최소 worker set**: 필요한 worker만 고른다. 모든 worker를 기본 호출하지 않는다.
3. **선행 의존성 우선**: `claude-critic`은 리뷰 대상 산출물 경로가 먼저 있어야 한다.
4. **검증은 한 번만**: `claude-critic`은 작업당 1회 원칙. 재호출은 검증 실패나 입력 변경 시만.
5. **gemini는 명시적 트리거 시만**: 멀티모달, 긴 문서, 또는 제3자 관점 필요가 명확할 때만.

## 토폴로지 패턴

| 패턴 | 언제 | 이 시스템에서 |
|------|------|---------------|
| Pipeline (순차) | 앞 결과가 뒤 입력 | codex-main -> claude-critic -> Orchestrator 반영 |
| Fan-out/Fan-in (병렬→통합) | 서로 독립된 산출물 여럿을 통합 | codex-main(코드) ∥ gemini(이미지). 통합은 Orchestrator |
| Expert Pool (전문가 선택) | 작업 성격에 맞는 worker만 | decision tree + 최소 worker set |
| Producer-Reviewer (생성+게이트) | 산출물 품질 검증 필요 | codex-main 또는 Orchestrator 생성 -> claude-critic |

**금지**: 같은 입력에 같은 종류 worker 동시 호출.
**배제**: 별도 long-lived supervisor worker나 worker가 worker를 부르는 재귀 위임 계층은 쓰지 않는다. 단일 Orchestrator, worker간 무통신, file-as-memory 원칙과 충돌한다.

### Fan-in 규칙

1. 각 worker 원문을 `result.md`에 그대로 보존한다.
2. 결과가 충돌하면 삭제하지 말고 양쪽 출처를 병기한 뒤, 권위 우선순위와 사실검증으로 해소한다.
3. 통합 결론 한 줄을 `context.md`에 기록하고, 근거를 `log.md` `[DECISION]`에 남긴다.

## Worker 역할 상세

### codex-main

- **슬롯**: engineer (크고 분리 가능한 작업 — 기본 담당은 Orchestrator 자신)
- **용도**: 크고 분리 가능한 구현, 코드베이스 분석, 리팩토링, 테스트 작성, diff 생성, 로컬 CLI 검증, 이미지 생성.
- **결과물**: 코드, diff, 테스트 결과, CLI 출력, 이미지 파일.
- **호출 방식**: 현재 Codex 환경에서 제공되는 sub-agent/worker 기능을 사용한다. 외부 `codex` CLI나 별도 Codex bridge를 직접 실행해야 한다면 먼저 사용자 승인을 받는다.
- **brief 필수 필드**:

```yaml
target_repo: /absolute/path/to/repo
write_scope: none | tasks-only | "src/**, tests/**"
```

- **기본 쓰기**: `tasks/<task>/` 내부 산출물·diff.
- **외부 repo 쓰기**: `AGENTS.md`의 4조건을 모두 충족할 때만.
- **금지**: `_shared/`, `_templates/`, 다른 작업 폴더 수정.

### claude-critic

- **슬롯**: reviewer (+ strategist 품질 게이트 — 산출은 Orchestrator, 판단만 게이트)
- **용도**: Codex Orchestrator 또는 `codex-main` 산출물의 독립 리뷰·비평. 실현 가능성, 테스트 커버리지, 사이드 이펙트, 누락 요구사항을 adversarial하게 점검한다.
- **선행 조건**: 리뷰 대상 산출물 경로가 존재해야 한다. 대상은 `codex-main result.md`, Orchestrator 작성 문서, 기존 코드·문서·소스 등 brief에 명시된 파일일 수 있다.
- **결과물**: 중요도별 비평 리스트, 수정 제안, 수락/보류 판단 근거.
- **호출 방식**: 승인된 Claude CLI/MCP/agent bridge만 사용한다. 실제 호출 전 도구·모델·비용 가능성을 사용자에게 알리고 승인받는다.
- **쓰기 권한**: 없음. Orchestrator가 응답을 `result.md`에 기록한다.
- **brief 필수 필드**: `target_repo` 또는 리뷰 대상 경로, `write_scope: none`, "비평 모드" 명시.

### gemini

- **슬롯**: multimodal
- **용도**: 이미지/스크린샷/다이어그램 분석, 50페이지 이상 문서 스캔, 제3자 시각의 검토.
- **결과물**: 분석 텍스트, 요약, 검토 의견.
- **호출 방식**: `_shared/backends.json`의 `gemini`가 정본 — 백엔드 = Antigravity `agy` CLI, 디스패처 `bash _shared/adapters/call_worker.sh gemini <brief-file>`(결과 JSON envelope). 체인 = `gemini-3.6-flash-high`(1차) → `gemini-3.6-flash-low`(폴백A, 모델 강등) → `api`(폴백B). 옛 `mcp__gemini-pro__*` 프록시 브리지 폐기.
- **brief에 파일 전문이 필요하면 `@inline:` 마커**: gemini는 `cwd_policy: isolated_tmp`라 격리 밖 파일 read_file이 권한 프롬프트→비대화 자동 거부로 죽는다(온디바이스 실측 2026-08-23). brief에 `@inline: /절대/경로` 줄을 넣으면 디스패처(`expand_brief.sh`)가 전문을 프롬프트에 전개한다.
- **소스·다중파일 검토는 인라인 필수**: 소스 코드 발굴·검토를 시킬 땐 **디렉토리나 다수 파일 순회를 시키지 말 것** — agy 헤드리스가 300s 타임아웃(exit 124)으로 실패한다(2026-07-04 실측). 필요한 스니펫을 orchestrator가 brief 본문에 **인라인**하고 "파일 열지 말 것"을 명시하라(인라인 재호출 실측 = 27s exit 0). 단일 이미지/PDF 경로 참조는 예외. 시간 제한 작업에서 gemini에 의존하기 전 경량 스모크 1회로 가용성부터 확인.
- **폴백 조건**: api 폴백은 `GEMINI_API_KEY` 필요 — 미설정이면 디스패처가 호출 시작 시 경고를 내고, primary 실패 시 폴백 없이 실패한다(실패 사유는 envelope `stderr_sanitized`에 남음).
- **쓰기 권한**: 없음. Orchestrator가 응답을 `result.md`에 기록한다.

## 모델 정책

**원칙 — 모든 워커는 그 시점의 최상위 모델을 쓴다.** 워커는 one-shot이고 결과를 Orchestrator가 검증하므로 모델 품질이 곧 산출물 품질이다. 하위 티어로 내리는 것은 예외이며 `task.md`에 근거를 남긴다. **자동 추적 수단이 없다** — 별칭은 조용히 뒤처지고 핀은 낡으므로, 아래 점검 절차를 주기적으로 수행한다.

- **Codex Orchestrator**: 현재 Codex 세션의 모델과 reasoning 설정을 따른다.
- **codex-main**: 현재 Codex 환경(`~/.codex/config.toml`) 설정을 상속한다. **repo에 버전을 핀하지 않는다** — config.toml이 정본이고 이중 관리하면 어긋난다.
  - **점검 절차**: `~/.codex/config.toml`의 `model`이 그 시점 최상위 gpt인지, `model_reasoning_effort`가 `high`인지 확인. 최상위 원칙은 이 파일에서 지켜져야 하며 여기서 강제할 수단이 없다.
- **claude-critic**: `backends.json`이 **`--model`로 전체 모델 ID를 명시 핀**한다(별칭 금지 — `opus` 별칭이 구세대로 해석된 실측 사례가 있다). validate C15가 이 형태를 강제한다.
  - **점검 절차**: `claude --model <핀> -p hi --output-format json`의 `modelUsage` 키가 실제 과금된 모델이다. **핀이 그 환경 allowlist에 없으면 경고 없이 다른 모델로 도니** 설치 직후 1회 확인하고, 접근권이 없으면 쓸 수 있는 최상위로 낮춘 뒤 `log.md`에 근거를 남긴다.
- **gemini**: 백엔드 = Antigravity `agy` CLI(`backends.json` 정본). 체인 = `gemini-3.6-flash-high` → `gemini-3.6-flash-low` → `api`. 최신 세대(3.6)에는 flash 티어만 있으므로(pro는 구세대 `3.1-pro-high`까지) flash-high가 현 시점 최상위다. **per-call 핀 가능** — `--model <id>` 플래그로 호출별 지정(과거 "전역·계정단위라 per-call 불가" 기록은 무효, 2026-07-26 교정). `agy`는 별칭이 없으므로 `agy models`로 주기 점검해 핀을 갱신한다. 옛 `mcp__gemini-pro__*` 브리지 폐기.

## 최소 Worker Set

| 작업 유형 | 권장 최소 set |
|-----------|---------------|
| 작고 명확한 구현/문서 | worker 없음, Orchestrator 직접 처리 |
| 분리 가능한 구현/검증 | codex-main |
| 구현 + 독립 비평 | codex-main -> claude-critic |
| Orchestrator 산출물 리뷰 | claude-critic |
| 대용량 문서/이미지 분석 | gemini |
| 전체 검토 | claude-critic, 필요 시 gemini |

## Worker 추가 조건

- 기존 결과로 해결 가능하면 추가 호출 금지.
- 이전 결과가 검증 미통과이거나 입력이 바뀐 경우에만 동일 worker 재호출.
- `claude-critic`과 `gemini`는 외부/유료 모델이므로 매 호출 전 승인 경계를 분명히 한다.

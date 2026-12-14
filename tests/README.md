# tests/ — v2 자동화 테스트

`docs/ACCEPTANCE.md`의 검증 항목 중 **외부·유료 모델 호출 없이 결정적으로 돌릴 수 있는 것**만
자동화한다. 매 빌드/PR에서 회귀 검사로 안전하게 실행 가능.

## 실행

```bash
bash tests/run.sh          # 전체
python3 tests/test_generate.py        # 개별
bash   tests/dispatcher/test_fallback.sh
```

종료코드 0 = 전부 PASS, 비0 = 하나라도 FAIL.

## 의존성

`python3`, `bash`, `jq`. 워커 CLI(`agy`/`claude`/`codex`)는 **설치 불필요** —
디스패처 테스트는 PATH에 가짜 바이너리를 주입해 동작만 검사한다.

## 구성

| 파일 | 커버 | 비고 |
|------|------|------|
| `test_generate.py` | 3 flavor 생성 → validate 전부 PASS (L1/A2) | validate 체크 개수는 하드코딩 안 함(F4 등으로 늘어도 안 깨짐) |
| `test_update_preserve.py` | update 모드 `tasks/`·`_local/` 보존 (S9) | 순수 파일시스템 |
| `dispatcher/_lib.sh` | 공용 assert·가짜 bin·디스패처 호출 헬퍼 | |
| `dispatcher/test_fallback.sh` | primary 실패 → fallback (S5) | 가짜 `agy`(exit1)+`claude`(exit0) |
| `dispatcher/test_timeout.sh` | timeout → 124 (S6) | 가짜 `agy` sleep |
| `dispatcher/test_guards.sh` | usage/`..` 성분/role/allowlist 차단 (A6) | `v1..2-plan` 같은 폴더명은 통과 |
| `test_gate_hook.py` | 승인 게이트: 경로 탐지(한글·공백·따옴표)·허용 시 무출력·파서 3형식·워커 CLI 직접 호출 차단·예산(기본 6, 원장)·codex cwd | 실제 PreToolUse 페이로드를 stdin으로 |
| `test_backends_effective.py` | `_local/backends.override.json` 깊은 병합 + 정본 backends.json 기본값(codex `--skip-git-repo-check`, timeout 900) | |
| `test_export_vault.py` | 다른 하네스 루트의 같은 task명 분리 저장, vault.config 부재 메시지 | 임시 볼트 |
| `test_invariants_negative.py` | check-invariants.sh 음성 대조 — 문서 삭제·거수기 게이트 사본에서 FAIL | |
| `dispatcher/test_tmp_cleanup.sh` | 호출당 작업 디렉터리 정리(정상·TERM·INT) | |
| `dispatcher/test_empty_output.sh` | exit 0 + 빈 stdout → error(empty_output) → 폴백 | |
| `dispatcher/test_override.sh` | 로컬 오버라이드가 디스패처에 적용(핀 교체·role 삭제·커스텀 role) | |
| `dispatcher/test_gate_wiring.sh` | 게이트 부재 경고, 거부/허용, 호출 원장 `workers/.calls.log`, 원장 기반 예산 소진 | |
| `dispatcher/test_inline.sh` | `@inline` 전개 + 하네스 루트 밖·심링크 거부, `MULTIAGENT_INLINE_ALLOW` 예외 | |

## 자동화되지 않는 것 (수동 — `docs/ACCEPTANCE.md` 참조)

오케스트레이터 행동(승인 게이트 S3, write_scope S4, 지침 준수), 실제 워커 호출(A4/S1/S2),
컨텍스트 운영(S7), 재진입(S8), antigravity 실설치. LLM 판단·실벤더가 필요해 결정적 단언 불가.

## 새 테스트 추가

- 파이썬: `tests/test_*.py`, 종료코드로 성패 보고.
- 디스패처 bash: `tests/dispatcher/test_*.sh`, 첫 줄에서 `. "$(dirname "$0")/_lib.sh"` 후
  `assert_eq`/`assert_contains` 사용, 마지막에 `finish`.
- `run.sh`가 위 두 패턴을 자동 발견한다.

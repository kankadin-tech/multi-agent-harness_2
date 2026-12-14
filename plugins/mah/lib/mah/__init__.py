"""mah — Claude 전용 멀티에이전트 하네스 플러그인의 런타임 계층.

규칙·코드는 이 플러그인 1벌에만 있고, 프로젝트(하네스 루트)에는 `tasks/`·`_local/`·
`.harness/manifest.json`·CLAUDE.md 관리 블록만 있다. 진입점:

  hook.py      PreToolUse/SessionStart hook (hooks/pretool.sh가 exec)
  cli.py       `mah` 하위명령 (bin/mah가 exec)
  gate.py      승인 판정 — hook 모드 외에 디스패처가 `--role --brief`로 직접 부른다
  ledger.py    호출 원장 기록기 — 디스패처가 `record`로 직접 부른다

표준 라이브러리만 쓰고 python 3.9(macOS 기본)에서 돈다.
"""

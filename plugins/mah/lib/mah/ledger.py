"""호출 원장 — `tasks/<task>/workers/.calls.log`의 단일 기록기.

1줄 = `ISO시각\trole\t출처(hook|dispatcher)\t키`. 키는 hook이면 `tool_use_id`(없으면
`sha1(session_id + json(tool_input))` 앞 16자), 디스패처면 호출마다 새 uuid다. 같은 키가 이미
있으면 기록하지 않는다(hook 재실행·중복 배선 대비). native(Agent)·MCP 호출은 hook이,
CLI 호출은 디스패처가 기록한다 — 한 호출을 두 경로가 이중 기록하지 않는다.

예산 집계는 max(원장 줄 수, log.md 줄머리 [WORKER_CALL] 수) — gate.calls_so_far().

디스패처 진입:
    ledger.py record --task-dir <tasks/x> --role <r> [--origin dispatcher] [--key <k>]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import sys
import uuid
from pathlib import Path

if __package__ in (None, ""):  # 스크립트로 직접 실행될 때(python3 -I)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

LEDGER_REL = Path("workers") / ".calls.log"


def key_for(tool_use_id: str | None, session_id: str | None, tool_input) -> str:
    if tool_use_id:
        return str(tool_use_id)
    blob = (session_id or "") + json.dumps(tool_input, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


def _lines(task_dir: Path) -> list[str]:
    p = task_dir / LEDGER_REL
    if not p.is_file():
        return []
    try:
        return [l for l in p.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    except OSError:
        return []


def count(task_dir: Path) -> int:
    return len(_lines(task_dir))


def has_key(task_dir: Path, key: str) -> bool:
    for line in _lines(task_dir):
        parts = line.split("\t")
        if len(parts) >= 4 and parts[3] == key:
            return True
    return False


def record(task_dir: Path, role: str, origin: str, key: str) -> bool:
    """원장에 1줄 append. 같은 키가 있으면 False. 실패해도 예외를 내지 않는다(원장은 보조 집계)."""
    try:
        if has_key(task_dir, key):
            return False
        p = task_dir / LEDGER_REL
        p.parent.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with p.open("a", encoding="utf-8") as f:
            f.write(f"{stamp}\t{role}\t{origin}\t{key}\n")
        return True
    except OSError as e:
        print(f"ledger: 경고 — 원장 기록 실패: {e}", file=sys.stderr)
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="mah 호출 원장")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--task-dir", required=True)
    r.add_argument("--role", required=True)
    r.add_argument("--origin", default="dispatcher")
    r.add_argument("--key", default="")
    a = ap.parse_args()
    key = a.key or uuid.uuid4().hex[:16]
    record(Path(a.task_dir), a.role, a.origin, key)
    return 0


if __name__ == "__main__":
    sys.exit(main())

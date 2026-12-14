"""hook 진입점 — `hook.py approval|taskfile|session`. hooks/pretool.sh가 exec한다.

stdin의 `cwd`로 루트를 다시 판정한다(셸 프리필터는 "있을 수 있음"만 본다). 루트가 아니면
무출력 0. 출력 규약: 무출력 exit 0 = 판정 없음, 거부 = exit 0 + stdout deny JSON.
`allow`는 내보내지 않는다(권한 프롬프트를 건너뛰게 되므로).

예외 정책: approval·taskfile 모드에서 **워커 호출/대상 파일로 식별된 뒤** 난 예외는 deny
(사유에 예외 요지), 식별 전 예외는 stderr 1줄 + exit 0(비워커 호출을 막지 않는다).
manifest 스키마 불일치·손상: 워커 호출만 deny("플러그인 갱신 필요"), 그 외 통과.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mah import completion  # noqa: E402
from mah import config as configmod  # noqa: E402
from mah import gate  # noqa: E402
from mah import root as rootmod  # noqa: E402

PLUGIN_ROOT = Path(__file__).resolve().parents[2]


def _deny(prefix: str, reason: str) -> None:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": f"[{prefix}] {reason}",
        }
    }, ensure_ascii=False))


def _warn(msg: str) -> None:
    print(msg, file=sys.stderr)


def _read_payload() -> dict | None:
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _root_from(payload: dict | None) -> Path | None:
    cwd = (payload or {}).get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    return rootmod.find_root(Path(str(cwd)))


def _approval(payload: dict, root: Path) -> int:
    prefix = "mah 승인 게이트"
    tool_name = str(payload.get("tool_name", ""))
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    try:
        coarse = gate.is_worker_shaped(tool_name, tool_input)
    except Exception as e:  # noqa: BLE001 — 식별 전: 비워커 호출을 막지 않는다
        _warn(f"{prefix}: 식별 단계 예외로 판정 생략: {e!r}")
        return 0
    problem = rootmod.manifest_problem(root)
    if problem:
        if coarse:
            _deny(prefix, f"{problem}. 워커 호출을 보류합니다 — 플러그인/설치본을 갱신한 뒤 다시 시도하세요.")
        return 0
    try:
        cfg = configmod.effective(root)
    except (OSError, ValueError) as e:
        if coarse:
            _deny(prefix, f"유효 설정을 읽지 못했습니다({e}). `mah config validate`로 해소한 뒤 다시 시도하세요.")
        else:
            _warn(f"{prefix}: 설정 로드 실패로 판정 생략: {e}")
        return 0
    try:
        role = gate.role_from_tool(cfg, tool_name, tool_input)
    except Exception as e:  # noqa: BLE001
        if coarse:
            _deny(prefix, f"워커 식별 중 예외: {e!r}")
        else:
            _warn(f"{prefix}: 식별 단계 예외로 판정 생략: {e!r}")
        return 0
    identified = coarse or role is not None
    try:
        reason, warn = gate.judge_hook(root, cfg, payload)
    except Exception as e:  # noqa: BLE001
        if identified:
            _deny(prefix, f"판정 중 예외: {e!r}. task.md·log.md를 점검하세요.")
        else:
            _warn(f"{prefix}: 판정 중 예외로 생략: {e!r}")
        return 0
    if warn:
        _warn(warn)
    if reason:
        _deny(prefix, reason)
    return 0


def _taskfile(payload: dict, root: Path) -> int:
    prefix = "mah 완료 게이트"
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return 0
    try:
        cwd = Path(payload.get("cwd") or os.getcwd())
        hit = completion.target_in_tasks(root, tool_input, cwd)
    except Exception as e:  # noqa: BLE001
        _warn(f"{prefix}: 대상 식별 예외로 판정 생략: {e!r}")
        return 0
    if hit is None or hit[2] not in ("task.md", "log.md"):
        return 0
    if rootmod.manifest_problem(root):
        return 0  # 정책: manifest 문제는 워커 호출만 막는다
    try:
        cfg = configmod.effective(root)
    except (OSError, ValueError):
        cfg = {}
    try:
        reason, warn = completion.judge_hook(root, cfg, payload)
    except Exception as e:  # noqa: BLE001
        _deny(prefix, f"{hit[0].name}/{hit[2]} 판정 중 예외: {e!r}")
        return 0
    if warn:
        _warn(warn)
    if reason:
        _deny(prefix, reason)
    return 0


def _session(payload: dict | None, root: Path) -> int:
    print(f"mah 하네스 루트: {root}")
    problem = rootmod.manifest_problem(root)
    if problem:
        print(f"mah 경고: {problem} — 워커 호출이 거부됩니다.")
    else:
        print("멀티에이전트 작업 전 `mah:orchestrate` 스킬을 로드하세요.")
    print(f"mah CLI: {PLUGIN_ROOT / 'bin' / 'mah'}")
    return 0


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) > 1 else ""
    if mode not in ("approval", "taskfile", "session"):
        _warn(f"hook.py: 알 수 없는 모드 {mode!r}")
        return 0
    payload = _read_payload()
    if mode != "session" and payload is None:
        _warn("mah hook: stdin JSON을 읽지 못해 판정하지 않습니다.")
        return 0
    root = _root_from(payload)
    if root is None:
        return 0
    if mode == "approval":
        return _approval(payload, root)
    if mode == "taskfile":
        return _taskfile(payload, root)
    return _session(payload, root)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

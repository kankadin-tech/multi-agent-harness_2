"""mah 런타임 테스트 공용 헬퍼. 각 test_*.py가 `from _lib import *` 한다.

실제 claude/codex/agy는 절대 호출하지 않는다 — 가짜 바이너리(PATH 앞)와 가짜 PreToolUse 페이로드만.
임시 파일은 전부 TemporaryDirectory 안에만 만들고, 각 테스트 말미에 시스템 임시폴더 잔재를 센다.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "plugins" / "mah"
LIB = PLUGIN / "lib"
PRETOOL = PLUGIN / "hooks" / "pretool.sh"
HOOK_PY = LIB / "mah" / "hook.py"
GATE_PY = LIB / "mah" / "gate.py"
CLI_PY = LIB / "mah" / "cli.py"
MAH_BIN = PLUGIN / "bin" / "mah"
DISPATCHER = PLUGIN / "libexec" / "call_worker.sh"

sys.path.insert(0, str(LIB))

FAILS: list[str] = []
PASSES = 0


def check(desc: str, ok: bool, extra: str = "") -> None:
    global PASSES
    if ok:
        PASSES += 1
        print(f"  PASS: {desc}")
    else:
        FAILS.append(desc)
        print(f"  FAIL: {desc} {extra}")


def finish() -> int:
    print(f"  ({PASSES} pass / {len(FAILS)} fail)")
    return 1 if FAILS else 0


def tmp_count() -> int:
    return len(os.listdir(tempfile.gettempdir()))


MANIFEST = {"schema": 1, "flavor": "claude", "installed_at": "2026-12-14", "plugin_version": "4.0.0",
            "config_base": "plugin", "cotenant": False, "nested": False}


def make_root(base: Path, rel: str = "root", manifest: dict | str | None = None) -> Path:
    root = base / rel
    (root / ".harness").mkdir(parents=True, exist_ok=True)
    m = MANIFEST if manifest is None else manifest
    text = m if isinstance(m, str) else json.dumps(m, ensure_ascii=False)
    (root / ".harness" / "manifest.json").write_text(text, encoding="utf-8")
    return root


APPROVED = "workers_approved:\n  - worker: gemini\n  - worker: claude-main\n  - worker: codex-main\nmax_worker_calls: 6\n"
UNAPPROVED = "workers_approved: []\nmax_worker_calls: 6\n"


def make_task(root: Path, name: str, task_md: str = APPROVED, roles=("gemini",)) -> Path:
    d = root / "tasks" / name
    for r in roles:
        (d / "workers" / r).mkdir(parents=True, exist_ok=True)
        (d / "workers" / r / "brief.md").write_text("brief\n", encoding="utf-8")
    (d / "task.md").write_text(task_md, encoding="utf-8")
    return d


def clean_env(extra: dict | None = None, drop: tuple = ()) -> dict:
    e = dict(os.environ)
    for k in ("MULTIAGENT_SKIP_APPROVAL_GATE", "MULTIAGENT_ROOT", "CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT",
              "KNOT_VAULT", "TARGET_REPO", "MULTIAGENT_INLINE_ALLOW", "MULTIAGENT_CODEX_SKIP_GIT") + tuple(drop):
        e.pop(k, None)
    if extra:
        e.update(extra)
    return e


def hook_sh(mode: str, payload: dict | str, cwd: Path, env: dict | None = None,
            plugin_root: bool = True) -> subprocess.CompletedProcess:
    """hooks/pretool.sh <mode> 를 실제 hook처럼: stdin=JSON, PWD=cwd. 루트 밖이면 python 미실행."""
    e = clean_env(env)
    if plugin_root:
        e["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN)
    data = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return subprocess.run(["sh", str(PRETOOL), mode], input=data, capture_output=True, text=True,
                          env=e, cwd=str(cwd))


def hook_py(mode: str, payload: dict | str, env: dict | None = None) -> subprocess.CompletedProcess:
    data = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return subprocess.run([sys.executable, "-I", str(HOOK_PY), mode], input=data, capture_output=True,
                          text=True, env=clean_env(env))


def approval(root: Path, payload: dict, env: dict | None = None) -> subprocess.CompletedProcess:
    """approval hook을 셸 프리필터부터 끝까지. PWD는 payload cwd(없으면 root)."""
    cwd = Path(payload.get("cwd", str(root)))
    if not cwd.is_dir():
        cwd = root
    return hook_sh("approval", payload, cwd, env)


def taskfile(root: Path, payload: dict, env: dict | None = None) -> subprocess.CompletedProcess:
    payload = dict(payload)
    payload.setdefault("cwd", str(root))
    return hook_sh("taskfile", payload, Path(payload["cwd"]), env)


def bash(cmd: str, cwd: Path | None, **extra) -> dict:
    p = {"tool_name": "Bash", "tool_input": {"command": cmd}, "session_id": "s", **extra}
    if cwd is not None:
        p["cwd"] = str(cwd)
    return p


def agent(sub: str, prompt: str, cwd: Path, **extra) -> dict:
    return {"tool_name": "Agent", "tool_input": {"subagent_type": sub, "prompt": prompt, "description": "d"},
            "cwd": str(cwd), "session_id": "s", **extra}


def is_deny(r: subprocess.CompletedProcess, needle: str = "") -> bool:
    try:
        out = json.loads(r.stdout)["hookSpecificOutput"]
    except (ValueError, KeyError, TypeError):
        return False
    return out.get("permissionDecision") == "deny" and needle in out.get("permissionDecisionReason", "")


def is_silent(r: subprocess.CompletedProcess) -> bool:
    return r.returncode == 0 and r.stdout == ""


def mah(args: list[str], cwd: Path, env: dict | None = None, path_prefix: Path | None = None,
        exe: Path | None = None) -> subprocess.CompletedProcess:
    e = clean_env(env)
    if path_prefix is not None:
        e["PATH"] = f"{path_prefix}:{e.get('PATH', '')}"
    return subprocess.run([str(exe or MAH_BIN), *args], capture_output=True, text=True, env=e, cwd=str(cwd))


def fake_bin(d: Path, name: str, body: str) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
    p.chmod(0o755)
    return p


def envelope(r: subprocess.CompletedProcess) -> dict:
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {}

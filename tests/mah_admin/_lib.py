"""mah 관리 명령(init·migrate·rollback·doctor) 테스트 공용 헬퍼. 각 test_*.py가 `from _lib import *` 한다.

- 모든 픽스처는 TemporaryDirectory 안에만 만든다. 레거시 설치본은 레거시 템플릿(읽기 전용 참고)을 복사해 만든다.
- 실제 홈(~/.claude/**)에는 절대 쓰지 않는다: `mah()`는 `use_backup_dir()`로 임시 백업 경로를 지정하기 전에는
  즉시 실패하고, 호출 환경에는 MAH_BACKUP_DIR 과 가짜 HOME 을 함께 넣는다.
- 실제 claude/codex/agy 는 호출하지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "plugins" / "mah"
LIB = PLUGIN / "lib"
MAH_BIN = PLUGIN / "bin" / "mah"
PRETOOL = PLUGIN / "hooks" / "pretool.sh"
TEMPLATE = REPO / "plugins" / "multi-agent-starter" / "skills" / "configure-multiagent" / "generator" / "templates" / "claude"
BLOCK = PLUGIN / "block" / "managed-block.md"

sys.path.insert(0, str(LIB))

FAILS: list[str] = []
PASSES = 0
_BACKUP: Path | None = None
_HOME: Path | None = None


def check(desc: str, ok: bool, extra: str = "") -> None:
    global PASSES
    if ok:
        PASSES += 1
        print(f"  PASS: {desc}")
    else:
        FAILS.append(desc)
        print(f"  FAIL: {desc} {extra[:600]}")


def finish() -> int:
    print(f"  ({PASSES} pass / {len(FAILS)} fail)")
    return 1 if FAILS else 0


def tmp_count() -> int:
    """시스템 임시폴더의 python 임시항목(tmp*) 수 — 다른 프로세스(텔레메트리 등)의 파일에 흔들리지 않게 접두로 센다."""
    return sum(1 for n in os.listdir(tempfile.gettempdir()) if n.startswith("tmp"))


def use_backup_dir(tmp: Path) -> Path:
    """테스트 전용 백업 위치·가짜 HOME 을 임시 폴더 아래로 고정한다. 모든 테스트가 가장 먼저 부른다."""
    global _BACKUP, _HOME
    _BACKUP = tmp / "backups"
    _HOME = tmp / "home"
    _HOME.mkdir(exist_ok=True)
    return _BACKUP


def env_for(extra: dict | None = None) -> dict:
    if _BACKUP is None or _HOME is None:
        raise RuntimeError("use_backup_dir(tmp) 를 먼저 호출해야 한다 — 실제 홈에 백업을 쓰는 사고 방지 가드")
    e = dict(os.environ)
    for k in ("MULTIAGENT_SKIP_APPROVAL_GATE", "MULTIAGENT_ROOT", "CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT",
              "CLAUDE_CODE_SUBAGENT_MODEL", "KNOT_VAULT"):
        e.pop(k, None)
    e["MAH_BACKUP_DIR"] = str(_BACKUP)
    e["HOME"] = str(_HOME)
    if extra:
        e.update(extra)
    return e


def mah(args: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([str(MAH_BIN), *args], capture_output=True, text=True, env=env_for(env), cwd=str(cwd))


def approval_hook(root: Path, command: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """hooks/pretool.sh approval 을 실제 hook처럼(stdin JSON, PWD=cwd)."""
    cwd = cwd or root
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd), "session_id": "s"}, ensure_ascii=False)
    e = env_for({"CLAUDE_PLUGIN_ROOT": str(PLUGIN)})
    return subprocess.run(["sh", str(PRETOOL), "approval"], input=payload, capture_output=True, text=True, env=e, cwd=str(cwd))


def is_deny(r: subprocess.CompletedProcess, needle: str = "") -> bool:
    try:
        out = json.loads(r.stdout)["hookSpecificOutput"]
    except (ValueError, KeyError, TypeError):
        return False
    return out.get("permissionDecision") == "deny" and needle in out.get("permissionDecisionReason", "")


# ── 트리 해시 ─────────────────────────────────────────────────────────────────

def tree_hash(d: Path, exclude: tuple[str, ...] = ()) -> dict[str, str]:
    """상대경로 → sha256(파일) / 'link:<대상>'(심링크). exclude 접두의 상대경로는 뺀다."""
    out: dict[str, str] = {}
    for p in sorted(d.rglob("*")):
        rel = p.relative_to(d).as_posix()
        if any(rel == x or rel.startswith(x + "/") for x in exclude):
            continue
        if p.is_symlink():
            out[rel] = "link:" + os.readlink(p)
        elif p.is_file():
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def diff_trees(a: dict, b: dict) -> str:
    return "only-before=" + str(sorted(set(a) - set(b))[:8]) + " only-after=" + str(sorted(set(b) - set(a))[:8]) \
        + " changed=" + str(sorted(k for k in set(a) & set(b) if a[k] != b[k])[:8])


def content_set(h: dict) -> set[str]:
    return set(h.values())


# ── 픽스처 ────────────────────────────────────────────────────────────────────

KNOT_BLOCK = "<!-- knot:start -->\n## knot — 지식 vault (선택)\n$KNOT_VAULT 가 있으면 참고한다.\n<!-- knot:end -->\n"
HAND_TEXT = "\n## 손으로 덧붙인 운영 규약\n이 프로젝트는 금요일에 배포한다.\n"
AUDIT_HANDLER = {"type": "command", "command": "sh -c 'python3 \"${CLAUDE_PROJECT_DIR:-.}/_shared/hooks/audit_gate.py\" --hook'"}
OTHER_HOOK = {"matcher": "Write", "hooks": [{"type": "command", "command": "echo post-write"}]}
PERMISSIONS = {"allow": ["Bash(ls:*)"], "deny": []}


def legacy_fixture(base: Path, variant: str, name: str | None = None) -> Path:
    """레거시 템플릿을 복사해 레거시 설치본을 만든다. variant: a|b|c|d|e|f|g (스펙 참조)."""
    if variant == "f":
        name = name or "R&D 한글 's' & — proj"
    root = base / (name or f"legacy-{variant}")
    shutil.copytree(TEMPLATE, root, symlinks=True)
    if variant == "e":
        inner = root / "sub" / "inner"
        shutil.copytree(TEMPLATE, inner, symlinks=True)
    if variant == "b":
        cfg = json.loads((root / "_shared" / "backends.json").read_text(encoding="utf-8"))
        cfg["workers"]["codex-astra"] = {"model": "literal-astra", "call_type": "cli", "brief_mode": "stdin", "timeout": 2700,
                                         "cli": {"command": "codex", "args_template": ["exec", "-m", "@model", "-"]}}
        cfg["workers"]["gemini"]["timeout"] = 1234
        (root / "_shared" / "backends.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        cl = root / "CLAUDE.md"
        cl.write_text(cl.read_text(encoding="utf-8") + HAND_TEXT + "\n" + KNOT_BLOCK, encoding="utf-8")
        (root / "_local" / "preflight.sh").write_text("#!/bin/sh\necho preflight\n", encoding="utf-8")
        (root / ".mcp.json").write_text(json.dumps({"mcpServers": {"codex": {"command": "codex", "args": ["mcp-server"]},
                                                                     "other": {"command": "other-mcp"}}}, indent=2) + "\n", encoding="utf-8")
        (root / "CLAUDE.local.md").write_text("# 로컬 규약\n건드리지 말 것\n", encoding="utf-8")
        (root / "_shared" / "learnings.md").write_text((root / "_shared" / "learnings.md").read_text(encoding="utf-8")
                                                        + "\n## [2026-01-01] [테스트] 레거시 교훈 한 줄\n", encoding="utf-8")
        (root / "_shared" / "vault.config").write_text("vault=~/vaults/test-vault\ndomain=testdom\n", encoding="utf-8")
    if variant in ("c", "d"):
        (root / "AGENTS.md").write_text("# Codex 하네스 지침(동거)\n", encoding="utf-8")
        (root / ".codex").mkdir()
        (root / ".codex" / "hooks.json").write_text('{"hooks": {}}\n', encoding="utf-8")
    if variant == "d":
        s = json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))
        s["hooks"]["PreToolUse"][0]["hooks"].append(AUDIT_HANDLER)
        s["hooks"]["PostToolUse"] = [OTHER_HOOK]
        s["permissions"] = PERMISSIONS
        (root / ".claude" / "settings.json").write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if variant == "g":
        (root / ".claude" / "settings.json").write_text('{ "hooks": [ broken\n', encoding="utf-8")
    # 사용자 데이터: task 하나
    t = root / "tasks" / "20260101-sample"
    (t / "workers" / "gemini").mkdir(parents=True)
    (t / "task.md").write_text("# sample\n\n```yaml\nstatus: pending\nworkers_approved: []\nmax_worker_calls: 6\n```\n", encoding="utf-8")
    (t / "workers" / "gemini" / "brief.md").write_text("brief\n", encoding="utf-8")
    return root


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def manifest_of(root: Path) -> dict:
    return json.loads(read(root / ".harness" / "manifest.json"))

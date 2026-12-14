#!/usr/bin/env python3
"""H: hook.py 예외 정책, manifest 정책, session 출력, hooks.json 배선 불변조건, 'allow' 미출력."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import *  # noqa: E402,F401,F403
from _lib import (PLUGIN, agent, approval, bash, check, finish, hook_py, hook_sh, is_deny, is_silent,  # noqa: E402
                  make_root, make_task, taskfile, tmp_count)


def test_exceptions(tmp: Path) -> None:
    print("H1 예외 정책 — 식별 전 예외는 통과, 식별 후 예외는 deny")
    root = make_root(tmp, "h1")
    make_task(root, "t1")
    r = hook_sh("approval", "{not json", root)
    check("깨진 stdin JSON → stderr 1줄 + exit 0 무출력", r.returncode == 0 and r.stdout == "" and r.stderr.strip() != "")
    r = hook_sh("approval", "[1,2]", root)
    check("객체 아닌 JSON → 통과", r.returncode == 0 and r.stdout == "")
    r = hook_sh("approval", {"cwd": str(root), "tool_name": "Bash", "tool_input": "문자열"}, root)
    check("tool_input이 객체가 아님 → 비워커로 통과", is_silent(r), r.stdout + r.stderr)
    r = hook_sh("bogus", {"cwd": str(root)}, root)
    check("알 수 없는 모드 → stderr + exit 0", r.returncode == 0 and r.stdout == "")
    # 워커 식별 후 내부 예외: task.md를 UTF-8이 아닌 바이트로 → read_text 디코딩 예외 → deny
    (root / "tasks" / "t1" / "task.md").write_bytes(b"workers_approved:\n  - worker: gemini\n\xff\xfe\n")
    r = approval(root, bash("mah call gemini tasks/t1/workers/gemini/brief.md", root))
    check("워커 식별 후 task.md 읽기 예외 → deny(예외 요지 포함)", is_deny(r, "예외"), r.stdout + r.stderr)
    r = approval(root, agent("mah:claude-main", "tasks/t1/x", root))
    check("Agent 경로도 같은 정책 → deny", is_deny(r, "예외"), r.stdout)
    r = approval(root, bash("ls", root))
    check("같은 상태에서 비워커 호출은 영향 없음", is_silent(r), r.stdout + r.stderr)
    # taskfile: 대상 파일 식별 후 예외 — tasks/t1/log.md 를 읽을 수 없게(권한 0) 만들어 읽기 예외 유도
    root2 = make_root(tmp, "h1b")
    t = make_task(root2, "t1")
    (t / "log.md").write_text("# Log\n", encoding="utf-8")
    (t / "log.md").chmod(0)
    try:
        r = taskfile(root2, {"tool_name": "Write", "tool_input": {"file_path": str(t / "log.md"), "content": "# Log\nx\n"}})
        check("taskfile: 대상 식별 후 예외(log.md 읽기 권한 없음) → deny", is_deny(r, "예외"), r.stdout + r.stderr)
    finally:
        (t / "log.md").chmod(0o644)
    r = taskfile(root2, {"tool_name": "Write", "tool_input": {"file_path": 123, "content": "x"}})
    check("taskfile: file_path 형태 이상 → 무판정", is_silent(r), r.stdout)


def test_manifest_policy(tmp: Path) -> None:
    print("H2 manifest 손상·schema 초과 — 워커 호출만 deny, 그 외 통과")
    for name, m in (("broken", "{오류"), ("future", {"schema": 2, "flavor": "claude"})):
        root = make_root(tmp, name, m)
        make_task(root, "t1")
        r = approval(root, bash("mah call gemini tasks/t1/workers/gemini/brief.md", root))
        check(f"{name}: mah call → deny(갱신/손상 사유)", is_deny(r) and ("갱신" in r.stdout or "손상" in r.stdout), r.stdout)
        r = approval(root, agent("mah:claude-main", "tasks/t1/x", root))
        check(f"{name}: Agent mah:* → deny", is_deny(r), r.stdout)
        r = approval(root, bash("ls -la && git status", root))
        check(f"{name}: 비워커 Bash → 통과", is_silent(r), r.stdout + r.stderr)
        r = approval(root, agent("Explore", "x", root))
        check(f"{name}: 비워커 Agent → 통과", is_silent(r), r.stdout)
        r = taskfile(root, {"tool_name": "Write", "tool_input": {"file_path": str(root / "tasks/t1/task.md"), "content": "status: done\n"}})
        check(f"{name}: taskfile 판정은 생략(통과)", is_silent(r), r.stdout)
        r = hook_sh("session", {"cwd": str(root)}, root)
        check(f"{name}: session 안내에 사실 1줄", r.returncode == 0 and "mah 경고" in r.stdout and len(r.stdout.strip().splitlines()) <= 3, r.stdout)
    root = make_root(tmp, "cfgbroken")
    make_task(root, "t1")
    (root / "_local").mkdir()
    (root / "_local" / "backends.override.json").write_text("{broken", encoding="utf-8")
    r = approval(root, bash("mah call gemini tasks/t1/workers/gemini/brief.md", root))
    check("설정 로드 실패 + 워커형 호출 → deny(mah config validate 안내)", is_deny(r, "config validate"), r.stdout)
    r = approval(root, bash("echo hi", root))
    check("설정 로드 실패 + 비워커 → 통과(stderr 안내)", is_silent(r) and "설정" in r.stderr, r.stderr)


def test_session(tmp: Path) -> None:
    print("H3 session 출력")
    root = make_root(tmp, "s1")
    r = hook_sh("session", {"cwd": str(root)}, root)
    lines = r.stdout.strip().splitlines()
    check("루트: 3줄 이하", r.returncode == 0 and 1 <= len(lines) <= 3, r.stdout)
    check("루트 경로·orchestrate 안내·mah 절대경로", str(root.resolve()) in r.stdout and "mah:orchestrate" in r.stdout and str(PLUGIN / "bin" / "mah") in r.stdout, r.stdout)
    r = hook_sh("session", {"cwd": str(tmp)}, tmp)
    check("루트 아님 → 무출력", is_silent(r))
    r = hook_sh("session", "", root)
    check("stdin 비어도(세션 hook) cwd(PWD)로 안내", r.returncode == 0 and "mah 하네스 루트" in r.stdout, r.stdout + r.stderr)


def test_wiring() -> None:
    print("H4 hooks.json 배선 불변조건")
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    pre = hooks["PreToolUse"]
    check("PreToolUse 핸들러 3개", len(pre) == 3)
    matchers = {h["matcher"] for h in pre}
    check("matcher: Bash|Agent|Task · ^mcp__ · Write|Edit|MultiEdit", matchers == {"Bash|Agent|Task", "^mcp__", "Write|Edit|MultiEdit"}, str(matchers))
    for h in pre:
        for cmd in h["hooks"]:
            check(f"{h['matcher']}: onFailure=block", cmd.get("onFailure") == "block")
            check(f"{h['matcher']}: timeout ≤ 10", isinstance(cmd.get("timeout"), int) and cmd["timeout"] <= 10)
    all_cmds = [c for grp in hooks.values() for h in grp for c in h["hooks"]]
    for c in all_cmds:
        m = re.search(r'\$\{CLAUDE_PLUGIN_ROOT\}/([^"\s]+)', c["command"])
        f = PLUGIN / m.group(1) if m else None
        check(f"command가 가리키는 파일 존재·실행 가능: {c['command']}", f is not None and f.is_file() and os.access(f, os.X_OK), str(f))
        check(f"command는 ${{CLAUDE_PLUGIN_ROOT}} 절대경로만 쓴다: {c['command']}", c["command"].startswith('sh "${CLAUDE_PLUGIN_ROOT}/'))
        check("hook 타입 command", c["type"] == "command")
    modes = {re.search(r"pretool\.sh\" (\w+)", c["command"]).group(1) for c in all_cmds}
    check("모드 approval·taskfile·session 전부 배선", modes == {"approval", "taskfile", "session"}, str(modes))
    ss = hooks["SessionStart"]
    check("SessionStart matcher startup|resume|clear|compact", ss[0]["matcher"] == "startup|resume|clear|compact")
    check("SessionStart는 onFailure 없음(세션을 막지 않음)", all("onFailure" not in c for c in ss[0]["hooks"]))
    taskfile_m = next(h for h in pre if h["matcher"].startswith("Write"))
    check("Write|Edit|MultiEdit는 taskfile 모드", "taskfile" in taskfile_m["hooks"][0]["command"])

    print("H5 'allow'를 permissionDecision 값으로 쓰지 않는다")
    bad = []
    for f in list((PLUGIN / "lib").rglob("*.py")) + list((PLUGIN / "hooks").iterdir()):
        if not f.is_file():
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if re.search(r'permissionDecision"?\s*[:=]\s*"allow"|"allow"\s+if|"allow"\s*,', text):
            bad.append(str(f.relative_to(PLUGIN)))
        for m in re.finditer(r'"allow"', text):
            line = text[:m.start()].count("\n") + 1
            bad.append(f"{f.relative_to(PLUGIN)}:{line}")
    check("lib/·hooks/ 어디에도 \"allow\" 리터럴 없음", not bad, str(bad))
    check("deny 리터럴은 hook.py에 있음(검사가 공허하지 않음)", '"deny"' in (PLUGIN / "lib/mah/hook.py").read_text(encoding="utf-8"))
    plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    check("plugin.json name=mah version=4.0.0", plugin["name"] == "mah" and plugin["version"] == "4.0.0")
    mk = json.loads((PLUGIN.parents[1] / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    names = [p["name"] for p in mk["plugins"]]
    check("marketplace.json에 mah 항목(source ./plugins/mah), 기존 항목 유지", "mah" in names and "multi-agent-starter" in names
          and next(p for p in mk["plugins"] if p["name"] == "mah")["source"] == "./plugins/mah")
    check("bin/mah·pretool.sh 실행 비트", os.access(PLUGIN / "bin" / "mah", os.X_OK) and os.access(PLUGIN / "hooks" / "pretool.sh", os.X_OK))
    pretool = (PLUGIN / "hooks" / "pretool.sh").read_text(encoding="utf-8")
    check("pretool.sh에 set -e 없음", not re.search(r"^\s*set\s+-[a-z]*e", pretool, re.M))
    check("pretool.sh는 python3 외 외부 명령을 쓰지 않음(루트 분기 전)", not re.search(r"\b(grep|sed|awk|cat|readlink|dirname|basename|realpath|find)\b", pretool.split("found=0")[0].split("# has_root")[1]))


def main() -> int:
    before = tmp_count()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        test_exceptions(tmp)
        test_manifest_policy(tmp)
        test_session(tmp)
    test_wiring()
    check("시스템 임시폴더 잔재 없음", tmp_count() == before)
    return finish()


if __name__ == "__main__":
    sys.exit(main())

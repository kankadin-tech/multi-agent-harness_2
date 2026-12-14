"""`mah call <role> <brief>` — 루트를 brief 경로에서 구해 libexec/call_worker.sh를 exec한다.

환경으로 `MULTIAGENT_ROOT`(루트)와 `MAH_PLUGIN_ROOT`(플러그인)를 넘긴다. 승인 게이트·원장 기록은
디스패처가 한다.
"""
from __future__ import annotations

import os
import sys

from mah.commands import EXIT_NO_ROOT, LIBEXEC, PLUGIN_ROOT, pop_option, require_root

HELP = "외부 CLI 워커 호출: mah call <role> <brief.md> → JSON envelope"


def run(argv: list[str]) -> int:
    argv, explicit = pop_option(argv, "--root")
    if len(argv) != 2:
        print("사용: mah call <role> <brief-file> [--root R]", file=sys.stderr)
        return 64
    role, brief = argv
    root = require_root(explicit, brief)
    if root is None:
        return EXIT_NO_ROOT
    env = dict(os.environ)
    env["MULTIAGENT_ROOT"] = str(root)
    env["MAH_PLUGIN_ROOT"] = str(PLUGIN_ROOT)
    script = str(LIBEXEC / "call_worker.sh")
    sys.stdout.flush()
    os.execvpe("bash", ["bash", script, role, brief], env)
    return 1  # exec 실패 시에만 도달

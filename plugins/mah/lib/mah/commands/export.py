"""`mah export <task> [옵션…]` — libexec/export_to_vault.sh로 전달(옵션은 그대로 통과)."""
from __future__ import annotations

import os
import sys

from mah.commands import EXIT_NO_ROOT, LIBEXEC, PLUGIN_ROOT, pop_option, require_root

HELP = "task 산출물을 볼트 inbox로 전송: mah export <task>|--all [--dry-run --domain d --media copy …]"


def run(argv: list[str]) -> int:
    argv, explicit = pop_option(argv, "--root")
    root = require_root(explicit)
    if root is None:
        return EXIT_NO_ROOT
    env = dict(os.environ)
    env["MULTIAGENT_ROOT"] = str(root)
    env["MAH_PLUGIN_ROOT"] = str(PLUGIN_ROOT)
    sys.stdout.flush()
    os.execvpe("bash", ["bash", str(LIBEXEC / "export_to_vault.sh"), *argv], env)
    return 1

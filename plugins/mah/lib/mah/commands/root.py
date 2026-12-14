"""`mah root [--start P]` — 하네스 루트 경로를 출력한다. 없으면 exit 3."""
from __future__ import annotations

from mah.commands import EXIT_NO_ROOT, pop_option, require_root

HELP = "하네스 루트 경로 출력 (--start <경로>: 그 경로 기준)"


def run(argv: list[str]) -> int:
    argv, start = pop_option(argv, "--start")
    argv, explicit = pop_option(argv, "--root")
    if argv:
        print(f"mah root: 알 수 없는 인자 {argv}", file=__import__('sys').stderr)
        return 2
    root = require_root(explicit, start)
    if root is None:
        return EXIT_NO_ROOT
    print(root)
    return 0

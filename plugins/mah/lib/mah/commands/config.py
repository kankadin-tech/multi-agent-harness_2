"""`mah config show|validate [--root R]` — 유효 설정 출력 / 스키마 검사."""
from __future__ import annotations

import json
import sys

from mah import config as configmod
from mah.commands import EXIT_NO_ROOT, pop_option, require_root

HELP = "유효 설정: show(JSON 출력) | validate(스키마 검사, 위반 시 비0)"


def run(argv: list[str]) -> int:
    argv, explicit = pop_option(argv, "--root")
    sub = argv[0] if argv else ""
    if sub not in ("show", "validate") or len(argv) != 1:
        print("사용: mah config show|validate [--root R]", file=sys.stderr)
        return 2
    root = require_root(explicit)
    if root is None:
        return EXIT_NO_ROOT
    try:
        cfg = configmod.effective(root)
    except (OSError, ValueError) as e:
        print(f"mah config: 유효 설정을 만들지 못했습니다: {e}", file=sys.stderr)
        return 1
    if sub == "show":
        json.dump(cfg, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return 0
    errors = configmod.validate(cfg)
    if errors:
        for e in errors:
            print(f"FAIL {e}")
        print(f"mah config validate: 위반 {len(errors)}건 (기본 {configmod.base_path(root)})")
        return 1
    print(f"OK mah config validate: 워커 {len(cfg['workers'])}개, 기본 {configmod.base_path(root)}")
    return 0

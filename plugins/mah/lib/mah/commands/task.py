"""`mah task new <task명> [--root R]` — templates/의 task.md·context.md·log.md를 tasks/<task명>/에 복사."""
from __future__ import annotations

import shutil
import sys

from mah.commands import EXIT_NO_ROOT, PLUGIN_ROOT, pop_option, require_root

HELP = "작업 폴더 생성: mah task new <task명>"
TEMPLATES = PLUGIN_ROOT / "templates"
FILES = ("task.md", "context.md", "log.md")


def run(argv: list[str]) -> int:
    argv, explicit = pop_option(argv, "--root")
    if len(argv) != 2 or argv[0] != "new":
        print("사용: mah task new <task명> [--root R]", file=sys.stderr)
        return 2
    name = argv[1]
    if not name or "/" in name or ".." in name or name.startswith(".") or "\\" in name or any(c.isspace() for c in name):
        print(f"mah task: 부적합한 task명 '{name}' — '/'·'..'·공백·선행 '.' 금지(한글은 허용)", file=sys.stderr)
        return 2
    root = require_root(explicit)
    if root is None:
        return EXIT_NO_ROOT
    missing = [f for f in FILES if not (TEMPLATES / f).is_file()]
    if missing:
        print(f"mah task: 플러그인 템플릿이 없습니다: {TEMPLATES} ({', '.join(missing)})", file=sys.stderr)
        return 1
    dest = root / "tasks" / name
    if dest.exists():
        print(f"mah task: 이미 존재합니다: {dest}", file=sys.stderr)
        return 1
    (dest / "workers").mkdir(parents=True)
    for f in FILES:
        shutil.copy(TEMPLATES / f, dest / f)
    print(dest)
    return 0

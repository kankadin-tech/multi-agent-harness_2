"""`mah` 명령 모듈 공용 헬퍼. 각 명령은 `HELP`와 `run(argv) -> int`를 노출한다."""
from __future__ import annotations

import sys
from pathlib import Path

from mah import root as rootmod

EXIT_NO_ROOT = 3
PLUGIN_ROOT = Path(__file__).resolve().parents[3]
LIBEXEC = PLUGIN_ROOT / "libexec"


def require_root(explicit: str | None = None, target: str | None = None) -> Path | None:
    """루트를 구하고, 없으면 안내 + None(호출자는 EXIT_NO_ROOT로 끝낸다)."""
    root = rootmod.resolve_root(explicit, target)
    if root is None:
        where = explicit or target or str(Path.cwd())
        print(f"mah: 하네스 루트가 아님({where}) — .harness/manifest.json 없음. `mah init`으로 설치하세요.",
              file=sys.stderr)
        return None
    outer = rootmod.outer_root(root)
    if outer is not None:
        print(f"mah: 참고 — 상위에도 하네스 루트가 있습니다: {outer} (현재 루트 {root})", file=sys.stderr)
    return root


def pop_option(argv: list[str], name: str) -> tuple[list[str], str | None]:
    """`--name V` / `--name=V` 하나를 뽑아 (나머지, 값)."""
    out, val, i = [], None, 0
    while i < len(argv):
        a = argv[i]
        if a == name and i + 1 < len(argv):
            val = argv[i + 1]
            i += 2
            continue
        if a.startswith(name + "="):
            val = a[len(name) + 1:]
            i += 1
            continue
        out.append(a)
        i += 1
    return out, val

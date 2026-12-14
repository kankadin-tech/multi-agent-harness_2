"""`mah` 하위명령 진입점. bin/mah가 `python3 -I <plugin>/lib/mah/cli.py "$@"`로 exec한다.

명령 등록 규약: `lib/mah/commands/<name>.py`를 동적으로 찾아 등록한다. 모듈은
    HELP: str                      한 줄 설명
    def run(argv: list[str]) -> int   그 명령의 인자(명령명 제외)를 받아 종료코드 반환
를 노출한다. 파일을 추가하면 명령이 생긴다(`_`로 시작하는 파일은 제외). 루트가 없을 때의
종료코드는 commands/__init__.py의 EXIT_NO_ROOT(3)로 통일한다.
"""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
COMMANDS_DIR = Path(__file__).resolve().parent / "commands"


def version() -> str:
    try:
        return str(json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")).get("version", "?"))
    except (OSError, ValueError):
        return "?"


def discover() -> dict[str, object]:
    cmds = {}
    for p in sorted(COMMANDS_DIR.glob("*.py")):
        if p.name.startswith("_"):
            continue
        mod = importlib.import_module(f"mah.commands.{p.stem}")
        if callable(getattr(mod, "run", None)):
            cmds[p.stem] = mod
    return cmds


def usage(cmds: dict[str, object]) -> str:
    lines = [f"mah {version()} — 멀티에이전트 하네스 CLI", "", "사용: mah <명령> [인자…]", ""]
    for name, mod in cmds.items():
        lines.append(f"  {name:<10} {getattr(mod, 'HELP', '')}")
    lines += ["  help       이 도움말", "  --version  버전"]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    cmds = discover()
    if not argv or argv[0] in ("help", "-h", "--help"):
        print(usage(cmds))
        return 0 if not argv or argv[0] != "help" or len(argv) == 1 else 0
    if argv[0] == "--version":
        print(version())
        return 0
    mod = cmds.get(argv[0])
    if mod is None:
        print(f"mah: 알 수 없는 명령 '{argv[0]}'\n\n{usage(cmds)}", file=sys.stderr)
        return 2
    return int(mod.run(argv[1:]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

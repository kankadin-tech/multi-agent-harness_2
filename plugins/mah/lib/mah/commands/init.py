"""`mah init [--target D] [--allow-nested] [--dry-run]` — 얇은 설치.

대상에 `tasks/`, `_local/`(스캐폴드 3종), `.harness/manifest.json`, `CLAUDE.md` 관리 블록을 만든다.
이미 있는 파일은 덮어쓰지 않는다(멱등). 레거시 설치본이면 거부하고 `mah migrate`를 안내한다.
"""
from __future__ import annotations

import sys
from pathlib import Path

from mah import block, install
from mah import root as rootmod
from mah.commands import pop_option

HELP = "얇은 설치: mah init [--target D] [--allow-nested] [--dry-run]"
NESTED_DEPTH = 4


def plan(target: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """[(조치, 설명)], 건너뛸 것 — 조치는 'mkdir'|'create'|'claude'."""
    actions, skipped = [], []
    if (target / "tasks").is_dir():
        skipped.append("tasks/ (있음)")
    else:
        actions.append(("mkdir", "tasks/"))
    for rel in install.SCAFFOLD:
        if (target / rel).exists():
            skipped.append(f"{rel} (있음)")
        else:
            actions.append(("create", rel))
    cl = target / "CLAUDE.md"
    text = cl.read_text(encoding="utf-8") if cl.is_file() else None
    st = block.status(text)  # 손상이면 Damaged
    if st == "missing":
        actions.append(("claude", "CLAUDE.md 관리 블록 " + ("덧붙임(기존 내용 보존)" if text is not None else "생성")))
    elif st == "stale":
        actions.append(("claude", "CLAUDE.md 관리 블록 정본으로 교체"))
    else:
        skipped.append("CLAUDE.md 관리 블록 (정본과 동일)")
    if rootmod.is_root(target):
        skipped.append(f"{rootmod.MANIFEST_REL} (있음)")
    else:
        actions.append(("create", str(rootmod.MANIFEST_REL)))
    return actions, skipped


def run(argv: list[str]) -> int:
    argv, target_opt = pop_option(argv, "--target")
    allow_nested = "--allow-nested" in argv
    dry = "--dry-run" in argv
    rest = [a for a in argv if a not in ("--allow-nested", "--dry-run")]
    if rest:
        print(f"mah init: 알 수 없는 인자 {rest}\n사용: {HELP}", file=sys.stderr)
        return 2
    target = Path(target_opt or Path.cwd()).resolve()
    if not target.is_dir():
        print(f"mah init: 대상 폴더가 없습니다: {target}", file=sys.stderr)
        return 1
    already = rootmod.is_root(target)
    if not already and install.is_legacy(target):
        print(f"mah init: 레거시 설치본입니다({target / install.LEGACY_MARK}). `mah migrate --target {target}`로 이전하세요.",
              file=sys.stderr)
        return 1
    outer = install.ancestor_roots(target) if not already else []
    inner = install.descendant_roots(target, NESTED_DEPTH) if not already else []
    nested = bool(outer or inner)
    if nested and not allow_nested:
        for p in outer:
            print(f"mah init: 거부 — 조상에 하네스가 있습니다({install.kind(p)}): {p}", file=sys.stderr)
        for p in inner:
            print(f"mah init: 거부 — 후손에 하네스가 있습니다({install.kind(p)}): {p}", file=sys.stderr)
        print("mah init: 의도한 중첩이면 --allow-nested 로 진행합니다(루트가 겹치면 가장 가까운 루트만 유효).", file=sys.stderr)
        return 1
    try:
        actions, skipped = plan(target)
    except block.Damaged as e:
        print(f"mah init: CLAUDE.md 관리 블록 손상 — 건드리지 않습니다: {e}", file=sys.stderr)
        return 1

    print(f"mah init — 대상: {target}" + (" [dry-run]" if dry else ""))
    for kind_, desc in actions:
        print(f"  만듦   {desc}")
    for s in skipped:
        print(f"  건너뜀 {s}")
    if nested:
        print("  경고   중첩 설치(manifest nested: true): " + ", ".join(str(p) for p in outer + inner))
    if not actions:
        print("mah init: 변경 없음 — 이미 설치돼 있습니다.")
        return 0
    if dry:
        return 0

    for kind_, desc in actions:
        if kind_ == "mkdir":
            (target / desc).mkdir(parents=True)
        elif kind_ == "claude":
            cl = target / "CLAUDE.md"
            text = cl.read_text(encoding="utf-8") if cl.is_file() else None
            cl.write_text(block.apply(text), encoding="utf-8")
        elif desc in install.SCAFFOLD:
            p = target / desc
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(install.SCAFFOLD[desc], encoding="utf-8")
        else:  # manifest
            p = target / rootmod.MANIFEST_REL
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(install.dumps(install.manifest("plugin", False, nested)), encoding="utf-8")
    print(f"mah init: 완료 — {len(actions)}건 생성. 다음: `mah doctor --target {target}`")
    return 0

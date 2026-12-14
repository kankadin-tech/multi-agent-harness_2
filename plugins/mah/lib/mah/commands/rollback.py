"""`mah rollback [--target D] [--backup <경로>] [--execute]` — migrate 백업대로 원상 복구(기본 dry-run).

backup.json의 항목별로: moved → 되돌림, rewritten → 백업본 복원, created → 제거. 단 `_local/`의
사용자 파일(preserve_if_changed)은 이전 뒤 바뀌었으면 보존하고 보고한다. `tasks/`는 건드리지 않는다.
복구 뒤 `_local/legacy/`·`.harness/`가 비면 제거. 백업 폴더 자체는 지우지 않는다.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from mah import install
from mah.commands import pop_option

HELP = "migrate 되돌리기: mah rollback [--target D] [--backup 경로] [--execute] (기본 dry-run)"


def plan(root: Path, backup: Path, meta: dict) -> tuple[list[tuple[str, str, str, str]], list[str]]:
    """[(조치, 상대경로, 인자, 설명)], 보존 보고. 조치: restore-move(인자=이동본) | restore-file | remove | skip."""
    actions, kept = [], []
    for it in meta.get("items", []):
        rel, act = it["path"], it["action"]
        cur = root / rel
        if act == "moved":
            dest = root / it["dest"]
            if dest.exists():
                actions.append(("restore-move", rel, it["dest"], f"← {it['dest']}"))
            elif cur.exists():
                actions.append(("skip", rel, "", "이미 제자리"))
            else:
                kept.append(f"{rel}: 이동본({it['dest']})도 원위치도 없음 — 백업본은 {backup / it['backup']}")
        elif act in ("rewritten", "created"):
            changed = cur.is_file() and install.sha256(cur) != it.get("after_sha256")
            if it.get("preserve_if_changed") and changed:
                kept.append(f"{rel}: 이전 뒤 수정됨 — 보존(원본은 {backup / it['backup']})" if act == "rewritten"
                            else f"{rel}: 이전 뒤 수정됨 — 보존")
                continue
            if act == "rewritten":
                actions.append(("restore-file", rel, "", f"← 백업 {it['backup']}"))
            elif cur.exists():
                actions.append(("remove", rel, "", "이전이 만든 파일"))
            else:
                actions.append(("skip", rel, "", "이미 없음"))
    return actions, kept


def run(argv: list[str]) -> int:
    argv, target_opt = pop_option(argv, "--target")
    argv, backup_opt = pop_option(argv, "--backup")
    execute = "--execute" in argv
    rest = [a for a in argv if a != "--execute"]
    if rest:
        print(f"mah rollback: 알 수 없는 인자 {rest}\n사용: {HELP}", file=sys.stderr)
        return 2
    root = Path(target_opt or Path.cwd()).resolve()
    if backup_opt:
        backup = Path(backup_opt).expanduser().resolve()
        if not (backup / "backup.json").is_file():
            print(f"mah rollback: 백업이 아닙니다(backup.json 없음): {backup}", file=sys.stderr)
            return 1
    else:
        found = install.backups_for(root)
        if not found:
            print(f"mah rollback: 이 루트의 백업이 없습니다({install.backup_base()} 아래, root={root})", file=sys.stderr)
            return 1
        backup = found[0]
    try:
        meta = install.read_json(backup / "backup.json")
    except (OSError, ValueError) as e:
        print(f"mah rollback: backup.json 손상: {e}", file=sys.stderr)
        return 1
    if meta.get("root") != str(root):
        print(f"mah rollback: 거부 — 백업의 원 루트({meta.get('root')})가 대상({root})과 다릅니다.", file=sys.stderr)
        return 1
    if meta.get("status") != "complete":
        print(f"mah rollback: 거부 — 완료된 이전의 백업이 아닙니다(status={meta.get('status')}).", file=sys.stderr)
        return 1

    actions, kept = plan(root, backup, meta)
    print(f"mah rollback — 대상: {root}\n  백업: {backup} ({meta.get('created_at')}, 플러그인 {meta.get('plugin_version')})")
    for act, rel, _, desc in actions:
        label = {"restore-move": "되돌림", "restore-file": "복원", "remove": "제거", "skip": "건너뜀"}[act]
        print(f"  {label:<4} {rel:<34} {desc}")
    for k in kept:
        print(f"  보존   {k}")
    print("  tasks/ 는 건드리지 않습니다(이전 뒤 만든 task 포함).")
    if not execute:
        print("dry-run — 실제로 되돌리려면 --execute 를 붙이세요.")
        return 0
    for act, rel, arg, _ in actions:
        cur = root / rel
        if act == "restore-move":
            src = root / arg
            cur.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(cur))
        elif act == "restore-file":
            cur.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup / rel, cur)
        elif act == "remove":
            cur.unlink()
    legacy = root / install.LEGACY_DIR
    if legacy.is_dir():
        for d in sorted((p for p in legacy.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            try:
                d.rmdir()
            except OSError:
                pass
        try:
            legacy.rmdir()
        except OSError:
            print(f"  _local/legacy/ 가 비지 않아 남겨 둡니다: {legacy}")
    for d in meta.get("created_dirs", []):
        try:
            (root / d).rmdir()
        except OSError:
            pass
    print(f"mah rollback: 완료 — {sum(1 for a in actions if a[0] != 'skip')}건. 백업은 남겨 둡니다: {backup}")
    return 0

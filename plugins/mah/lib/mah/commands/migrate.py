"""`mah migrate [--target D] [--execute]` — 레거시 풀 설치본 → 얇은 v4 설치(기본 dry-run).

조치 계획을 먼저 세우고(plan), 실행 시에는 건드릴 파일 전부를 백업한 뒤 순서대로 적용한다.
중간에 실패하면 이미 한 조치를 역순으로 되돌리고 비0으로 끝낸다(반쯤 이전된 상태를 남기지 않는다).

동거 루트(`AGENTS.md`/`.codex/` — Codex 하네스가 같은 `_shared/`를 읽음)에서는 `_shared/`·`_templates/`·
`AGENTS.md`·`.codex/`·`.mcp.json`을 바이트 불변으로 두고 공통 조치만 한다(config_base: shared).
"""
from __future__ import annotations

import datetime as _dt
import json
import shutil
import sys
from pathlib import Path

from mah import block
from mah import config as configmod
from mah import install
from mah import root as rootmod
from mah.commands import pop_option

HELP = "레거시 설치본 → 얇은 설치로 이전: mah migrate [--target D] [--execute] (기본 dry-run)"
DIFF_KEYS = ("call_type", "model", "timeout", "args_template", "fallbacks")
USER_FILES = {"_local/learnings.md", "_local/backends.override.json", "_local/vault.config"}


class Op:
    """원시 조치 하나. kind: move(src→dst) | write(rel, data)."""

    def __init__(self, kind: str, rel: str, dst: str | None = None, data: bytes | None = None, note: str = ""):
        self.kind, self.rel, self.dst, self.data, self.note = kind, rel, dst, data, note


def _summ(spec: dict, key: str):
    if key == "args_template":
        sub = spec.get(spec.get("call_type") or "", {})
        return sub.get("args_template") if isinstance(sub, dict) else None
    if key == "fallbacks":
        return [f"{fb.get('call_type')}:{fb.get('model')}" for fb in spec.get("fallbacks") or [] if isinstance(fb, dict)]
    return spec.get(key)


def role_carryover(legacy_cfg: dict, default_cfg: dict) -> tuple[dict, list[tuple[str, str, str, str]]]:
    """(이월할 커스텀 role, 기본 role 값 차이 [(role, 키, 레거시, 기본)])."""
    lw = legacy_cfg.get("workers") or {}
    dw = default_cfg.get("workers") or {}
    custom = {r: s for r, s in lw.items() if r not in dw and isinstance(s, dict)}
    diffs = []
    for r, s in lw.items():
        if r not in dw or not isinstance(s, dict):
            continue
        for k in DIFF_KEYS:
            a, b = _summ(s, k), _summ(dw[r], k)
            if a != b:
                diffs.append((r, k, json.dumps(a, ensure_ascii=False), json.dumps(b, ensure_ascii=False)))
    return custom, diffs


def build(root: Path) -> dict:
    """조치 계획. 반환: ops·보고용 정보. 실패(손상 등)는 notes에 적고 계속한다."""
    cotenant = install.is_cotenant(root)
    ops: list[Op] = []
    notes: list[str] = []
    legacy = install.LEGACY_DIR

    def exists(rel: str) -> bool:
        return (root / rel).exists()

    def write(rel: str, text: str, note: str = "") -> None:
        ops.append(Op("write", rel, data=text.encode("utf-8"), note=note))

    def move(rel: str, note: str = "") -> None:
        ops.append(Op("move", rel, dst=str(legacy / rel), note=note))

    # CLAUDE.md — 원본은 _local/legacy/에 보존, 새 본문 = 관리 블록 + 다른 마커 블록
    cl = root / "CLAUDE.md"
    kept_blocks: list[str] = []
    if cl.is_file():
        text = cl.read_text(encoding="utf-8")
        others = block.other_blocks(text)
        kept_blocks = [n for n, _ in others]
        new = block.canonical() + "".join("\n" + b for _, b in others)
        write(str(legacy / "CLAUDE.md"), text, "원본 보존")
        write("CLAUDE.md", new, "관리 블록으로 교체" + (f" (유지한 마커 블록: {', '.join(kept_blocks)})" if kept_blocks else ""))
    else:
        write("CLAUDE.md", block.canonical(), "관리 블록 생성")

    # .claude/agents/claude-main.md
    if exists(str(install.AGENT_REL)):
        move(str(install.AGENT_REL))

    # .claude/settings.json — 게이트 핸들러만 제거
    had_audit = False
    srel = str(install.SETTINGS_REL)
    if exists(srel):
        try:
            settings = install.read_json(root / srel)
            if not isinstance(settings, dict):
                raise ValueError("최상위가 객체가 아님")
        except (OSError, ValueError) as e:
            notes.append(f"{srel}: JSON 파싱 실패({e}) — 건드리지 않음. 게이트 hook 배선을 손으로 제거하세요.")
        else:
            handlers = install.gate_handlers(settings)
            if handlers:
                had_audit = any(install.AUDIT_SCRIPT in str(h.get("command", "")) for h in handlers)
                stripped = install.strip_gate_handlers(settings)
                if not any(not k.startswith("_") for k in stripped):  # `_comment` 같은 주석 키만 남으면 빈 파일로 본다
                    move(srel, f"게이트 핸들러 {len(handlers)}개 제거 후 빈 파일 → legacy로 이동")
                else:
                    write(srel, install.dumps(stripped), f"게이트 핸들러 {len(handlers)}개 제거(그 외 키·핸들러 보존)")
            else:
                notes.append(f"{srel}: 게이트 핸들러 없음 — 그대로 둠")

    custom: dict = {}
    diffs: list = []
    legacy_learnings = legacy_vault = None
    if not cotenant:
        # 설정 이월 판단(이동 전에 읽는다)
        try:
            legacy_cfg = install.read_json(root / install.LEGACY_MARK)
            default_cfg = install.read_json(configmod.DEFAULT_CONFIG)
            custom, diffs = role_carryover(legacy_cfg, default_cfg)
        except (OSError, ValueError) as e:
            notes.append(f"_shared/backends.json 읽기 실패({e}) — 설정 이월 생략")
        ll = root / "_shared" / "learnings.md"
        if ll.is_file():
            legacy_learnings = ll.read_text(encoding="utf-8")
        lv = root / "_shared" / "vault.config"
        if lv.is_file():
            legacy_vault = lv.read_text(encoding="utf-8")

    # _local/ — 기존 보존, 없는 것만 스캐폴드(+ 병합·이월)
    lrel = "_local/learnings.md"
    base = (root / lrel).read_text(encoding="utf-8") if exists(lrel) else install.SCAFFOLD[lrel]
    if legacy_learnings is not None and legacy_learnings.strip():
        sep = "" if base.endswith("\n") else "\n"
        write(lrel, base + sep + install.LEGACY_LEARNINGS_HEADER + legacy_learnings, "레거시 _shared/learnings.md 덧붙임")
    elif not exists(lrel):
        write(lrel, base, "스캐폴드")
    vrel = "_local/vault.config"
    if legacy_vault is not None and install.is_scaffold(root, vrel):
        write(vrel, legacy_vault, "레거시 _shared/vault.config 이월")
    elif not exists(vrel):
        write(vrel, install.SCAFFOLD[vrel], "스캐폴드")
    orel = "_local/backends.override.json"
    override: dict = {}
    if exists(orel):
        try:
            override = install.read_json(root / orel)
            if not isinstance(override, dict):
                raise ValueError("최상위가 객체가 아님")
        except (OSError, ValueError) as e:
            notes.append(f"{orel}: JSON 파싱 실패({e}) — 설정 이월·감사 정책을 넣지 못함")
            override = None
    if override is not None:
        merged = override
        onotes = []
        if custom:
            merged = configmod.deep_merge(merged, {"workers": custom})
            onotes.append(f"커스텀 role 이월: {', '.join(custom)}")
        if had_audit:
            merged = configmod.deep_merge(merged, install.AUDIT_POLICY)
            onotes.append("audit_gate 배선이 있었음 → policy.completion.audit_roles=[codex-critic, codex-main]")
        if not exists(orel):
            write(orel, install.dumps(merged) if merged else install.SCAFFOLD[orel], "; ".join(onotes) or "스캐폴드")
        elif merged != override:
            write(orel, install.dumps(merged), "; ".join(onotes))

    if not cotenant:
        move("_shared")
        if exists("_templates"):
            move("_templates")
        mrel = str(install.MCP_REL)
        if exists(mrel):
            try:
                mcp = install.read_json(root / mrel)
                servers = mcp.get("mcpServers") if isinstance(mcp, dict) else None
                if isinstance(servers, dict) and set(servers) == {"codex"}:
                    move(mrel, "codex 서버만 → legacy(v4는 codex를 CLI로 부른다)")
                else:
                    notes.append(f"{mrel}: codex 외 서버가 있어 그대로 둠({', '.join(servers or [])})")
            except (OSError, ValueError) as e:
                notes.append(f"{mrel}: JSON 파싱 실패({e}) — 그대로 둠")
        sysfiles, kept = install.legacy_root_files(root)
        for rel in sysfiles:
            move(rel, "레거시 시스템 파일")
        for rel in kept:
            notes.append(f"{rel}: 레거시 시스템 파일 이름이지만 서명 불일치 — 사용자 파일로 보고 보존")

    nested = install.ancestor_roots(root) + install.descendant_roots(root, 4)
    m = install.manifest("shared" if cotenant else "plugin", cotenant, bool(nested),
                         migrated_from=install.legacy_version(root))
    write(str(rootmod.MANIFEST_REL), install.dumps(m), "v4 루트 마커")

    collisions = [op.dst for op in ops if op.kind == "move" and (root / op.dst).exists()]
    collisions += [op.rel for op in ops if op.kind == "write" and op.rel.startswith(str(legacy)) and (root / op.rel).exists()]
    return {"ops": ops, "notes": notes, "cotenant": cotenant, "custom": custom, "diffs": diffs,
            "nested": nested, "had_audit": had_audit, "collisions": collisions, "kept_blocks": kept_blocks}


def report(root: Path, p: dict, backup_dir: Path | None) -> None:
    print(f"mah migrate — 대상: {root}")
    print(f"  종류: 레거시 설치본(버전 {install.legacy_version(root)}) · 동거: {'예(config_base: shared)' if p['cotenant'] else '아니오'}")
    print(f"  백업: {backup_dir or install.new_backup_dir(root)}")
    print("조치:")
    for op in p["ops"]:
        if op.kind == "move":
            print(f"  {op.rel:<34} → 이동 → {op.dst}" + (f"  ({op.note})" if op.note else ""))
        else:
            verb = "다시 씀" if (root / op.rel).exists() else "생성"
            print(f"  {op.rel:<34} → {verb}" + (f"  ({op.note})" if op.note else ""))
    for n in p["notes"]:
        print(f"  참고: {n}")
    if p["diffs"]:
        print("기본 role 값 차이(자동 이월하지 않음 — 필요한 것만 _local/backends.override.json 에 옮기세요):")
        print(f"  {'role':<14}{'키':<16}{'레거시':<40}플러그인 기본")
        for r, k, a, b in p["diffs"]:
            print(f"  {r:<14}{k:<16}{a[:38]:<40}{b[:60]}")
    if p["nested"]:
        print("경고: 조상·후손에 다른 하네스가 있습니다(manifest nested: true) — 이전과 별개로 정리하세요:")
        for n in p["nested"]:
            print(f"  {install.kind(n)}: {n}")
    if p["collisions"]:
        print("거부: 목적지가 이미 있습니다(이전 흔적?) — 정리한 뒤 다시 실행하세요:")
        for c in p["collisions"]:
            print(f"  {c}")


def execute(root: Path, p: dict, backup_dir: Path) -> int:
    """백업 → 조치 적용. 실패 시 역순 되돌리기 후 비0."""
    ops: list[Op] = p["ops"]
    pre_dirs = {d: (root / d).exists() for d in ("_local", str(install.LEGACY_DIR), ".harness")}
    items = []
    backup_dir.mkdir(parents=True, exist_ok=False)
    for op in ops:
        src = root / op.rel
        if op.kind == "move":
            install.copy_any(src, backup_dir / op.rel)
            items.append({"path": op.rel, "action": "moved", "dest": op.dst, "backup": op.rel})
        elif src.exists():
            install.copy_any(src, backup_dir / op.rel)
            items.append({"path": op.rel, "action": "rewritten", "backup": op.rel,
                          "after_sha256": install.sha256_bytes(op.data), "preserve_if_changed": op.rel in USER_FILES})
        else:
            items.append({"path": op.rel, "action": "created", "after_sha256": install.sha256_bytes(op.data),
                          "preserve_if_changed": op.rel in USER_FILES})
    meta = {"schema": 1, "root": str(root), "created_at": _dt.datetime.now().isoformat(timespec="seconds"),
            "plugin_version": install.plugin_version(), "cotenant": p["cotenant"], "status": "in_progress",
            "created_dirs": [d for d, was in pre_dirs.items() if not was], "items": items}
    (backup_dir / "backup.json").write_text(install.dumps(meta), encoding="utf-8")

    done: list[Op] = []
    try:
        for op in ops:
            src = root / op.rel
            if op.kind == "move":
                dst = root / op.dst
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
            else:
                src.parent.mkdir(parents=True, exist_ok=True)
                src.write_bytes(op.data)
            done.append(op)
    except Exception as e:  # noqa: BLE001 — 어떤 실패든 되돌린다
        print(f"mah migrate: 실패 — {e!r}. 이미 적용한 {len(done)}건을 되돌립니다.", file=sys.stderr)
        for op in reversed(done):
            src = root / op.rel
            if op.kind == "move":
                shutil.move(str(root / op.dst), str(src))
            elif (backup_dir / op.rel).exists():
                shutil.copy2(backup_dir / op.rel, src)
            else:
                src.unlink()
        for d, was in pre_dirs.items():
            if not was:
                shutil.rmtree(root / d, ignore_errors=True)
        meta["status"] = "aborted"
        (backup_dir / "backup.json").write_text(install.dumps(meta), encoding="utf-8")
        print(f"mah migrate: 되돌림 완료(백업 보관: {backup_dir})", file=sys.stderr)
        return 1
    meta["status"] = "complete"
    (backup_dir / "backup.json").write_text(install.dumps(meta), encoding="utf-8")
    return 0


def run(argv: list[str]) -> int:
    argv, target_opt = pop_option(argv, "--target")
    execute_ = "--execute" in argv
    rest = [a for a in argv if a != "--execute"]
    if rest:
        print(f"mah migrate: 알 수 없는 인자 {rest}\n사용: {HELP}", file=sys.stderr)
        return 2
    root = Path(target_opt or Path.cwd()).resolve()
    if rootmod.is_root(root):
        print(f"mah migrate: 이미 이전됨(v4 루트): {root}", file=sys.stderr)
        return 0
    if not install.is_legacy(root):
        print(f"mah migrate: 레거시 설치본이 아닙니다({root / install.LEGACY_MARK} 없음): {root}", file=sys.stderr)
        return 1
    try:
        p = build(root)
    except block.Damaged as e:
        print(f"mah migrate: CLAUDE.md 마커 손상 — 건드리지 않습니다: {e}", file=sys.stderr)
        return 1
    backup_dir = install.new_backup_dir(root) if execute_ else None
    report(root, p, backup_dir)
    if p["collisions"]:
        return 1
    if not execute_:
        print("dry-run — 실제로 적용하려면 --execute 를 붙이세요.")
        return 0
    rc = execute(root, p, backup_dir)
    if rc:
        return rc
    print(f"mah migrate: 완료 — {len(p['ops'])}건 적용. 백업: {backup_dir}")
    print("  손으로 덧붙인 CLAUDE.md 내용이 있었다면 _local/legacy/CLAUDE.md 에서 직접 옮기세요(마커 블록만 자동 보존).")
    if p["had_audit"]:
        print("  audit_gate 배선이 있었으므로 _local/backends.override.json 에 policy.completion.audit_roles 를 넣었습니다.")
    try:
        errors = configmod.validate(configmod.effective(root))
    except (OSError, ValueError) as e:
        errors = [f"유효 설정을 읽지 못함: {e}"]
    if errors:
        print("경고: 유효 설정 검사 실패 — 워커 호출 전에 해소하세요(되돌리려면 `mah rollback --execute`):")
        for e in errors:
            print(f"  FAIL {e}")
    else:
        print("  유효 설정 검사: OK. 다음: `mah doctor --target " + str(root) + "`")
    return 0

"""`mah doctor [--target D] [--scan DIR] [--json]` — 설치 점검(읽기 전용).

기본: 대상 루트의 manifest·관리 블록·_local 스캐폴드·유효 설정·워커 CLI 존재·레거시 배선 잔재·중첩·
플러그인 hooks.json·CLAUDE_CODE_SUBAGENT_MODEL 을 줄마다 PASS|WARN|FAIL|INFO 로. FAIL이 있으면 exit 1.
`--scan DIR`: DIR 아래의 v4 루트·레거시 설치본을 표로(또는 `--json` 배열).
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from mah import block
from mah import config as configmod
from mah import install
from mah import root as rootmod
from mah.commands import PLUGIN_ROOT, pop_option

HELP = "설치 점검: mah doctor [--target D] [--scan DIR] [--json]"
SCAN_DEPTH = 6
REQUIRED_MANIFEST = ("schema", "flavor", "installed_at", "plugin_version", "config_base", "cotenant", "nested")


def checks(root: Path) -> list[tuple[str, str, str]]:
    """[(수준, 항목, 상세)]."""
    out: list[tuple[str, str, str]] = []

    def add(level: str, name: str, detail: str) -> None:
        out.append((level, name, detail))

    # manifest
    problem = rootmod.manifest_problem(root)
    if problem:
        add("FAIL", "manifest", problem)
        m = {}
    else:
        m = rootmod.read_manifest(root)
        missing = [k for k in REQUIRED_MANIFEST if k not in m]
        if missing:
            add("FAIL", "manifest", f"필수 키 없음: {', '.join(missing)}")
        elif m.get("config_base") not in ("plugin", "shared"):
            add("FAIL", "manifest", f"config_base 값 부적합: {m.get('config_base')!r}")
        else:
            add("PASS", "manifest", f"schema {m['schema']}, config_base {m['config_base']}, 설치 플러그인 {m['plugin_version']}")

    # 관리 블록
    cl = root / "CLAUDE.md"
    try:
        st = block.status(cl.read_text(encoding="utf-8") if cl.is_file() else None)
    except block.Damaged as e:
        add("FAIL", "관리 블록", f"CLAUDE.md 마커 손상: {e}")
    else:
        if st == "canonical":
            add("PASS", "관리 블록", "CLAUDE.md 관리 블록이 정본과 일치")
        elif st == "stale":
            add("FAIL", "관리 블록", "CLAUDE.md 관리 블록이 정본과 다름 — `mah init`으로 교체")
        else:
            add("FAIL", "관리 블록", "CLAUDE.md에 관리 블록 없음 — `mah init`")

    # _local 스캐폴드·tasks
    missing = [rel for rel in install.SCAFFOLD if not (root / rel).is_file()]
    if missing:
        add("WARN", "_local", f"없음: {', '.join(missing)} — `mah init`이 채움")
    else:
        add("PASS", "_local", "backends.override.json · learnings.md · vault.config 있음")
    if not (root / "tasks").is_dir():
        add("WARN", "tasks", "tasks/ 없음 — `mah init` 또는 `mah task new`")

    # 유효 설정
    cfg = None
    try:
        cfg = configmod.effective(root)
        errors = configmod.validate(cfg)
    except (OSError, ValueError) as e:
        add("FAIL", "설정", f"유효 설정을 읽지 못함: {e}")
    else:
        if errors:
            add("FAIL", "설정", "config validate 위반: " + "; ".join(errors))
        else:
            add("PASS", "설정", f"워커 {len(cfg['workers'])}개, 기본 {configmod.base_path(root)}")
        for cmd in sorted(configmod.cli_commands(cfg)):
            if shutil.which(cmd):
                add("PASS", "워커 CLI", f"{cmd}: {shutil.which(cmd)}")
            else:
                add("WARN", "워커 CLI", f"{cmd}: PATH에 없음 — 그 role 호출은 폴백·실패로 간다")

    # 레거시 배선 잔재
    s = root / install.SETTINGS_REL
    if s.is_file():
        try:
            settings = install.read_json(s)
            n = len(install.gate_handlers(settings)) if isinstance(settings, dict) else 0
        except (OSError, ValueError) as e:
            add("WARN", "레거시 배선", f"{install.SETTINGS_REL} JSON 파싱 실패({e}) — 게이트 잔재 여부 판정 불가")
        else:
            if n:
                add("FAIL", "레거시 배선", f"{install.SETTINGS_REL}에 _shared/hooks/ 게이트 핸들러 {n}개 — 플러그인 hook과 이중 판정. `mah migrate` 또는 손으로 제거")
            else:
                add("PASS", "레거시 배선", f"{install.SETTINGS_REL}에 게이트 핸들러 없음")
    else:
        add("PASS", "레거시 배선", "프로젝트 settings.json 없음")

    # 중첩
    outer = install.ancestor_roots(root)
    inner = install.descendant_roots(root, 4)
    if outer or inner:
        add("WARN", "중첩", "다른 하네스: " + ", ".join(f"{install.kind(p)} {p}" for p in outer + inner)
            + " — 현재 폴더에서 위로 가장 가까운 루트만 유효")
    else:
        add("PASS", "중첩", "조상·후손에 다른 하네스 없음")

    # 플러그인 hooks.json
    hp = PLUGIN_ROOT / "hooks" / "hooks.json"
    try:
        h = install.read_json(hp)
        hooks = h["hooks"]
        bad = [c for groups in hooks.values() for g in groups for c in g["hooks"] if not isinstance(c.get("command"), str)]
        if bad or "PreToolUse" not in hooks:
            raise ValueError("PreToolUse 없음 또는 command 없는 핸들러")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        add("FAIL", "플러그인 hook", f"{hp}: {e}")
    else:
        add("PASS", "플러그인 hook", f"hooks.json 유효({', '.join(hooks)})")

    if os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL"):
        add("PASS", "워커 모델", "CLAUDE_CODE_SUBAGENT_MODEL 설정됨")
    else:
        add("INFO", "워커 모델", "CLAUDE_CODE_SUBAGENT_MODEL 없음 — Claude 워커는 부모 모델을 상속")
    return out


def scan(base: Path) -> list[dict]:
    """base 아래(깊이 SCAN_DEPTH, 심링크 미추적)의 v4·레거시 루트."""
    roots = ([base] if install.kind(base) else []) + install.descendant_roots(base, SCAN_DEPTH)
    rows = []
    for r in roots:
        n, latest = install.task_stats(r)
        parent = next((p for p in r.parents if p in roots or install.kind(p)), None)
        rows.append({"path": str(r), "kind": install.kind(r), "cotenant": install.is_cotenant(r),
                     "legacy_version": install.legacy_version(r) if install.kind(r) == "legacy" else None,
                     "tasks": n, "last_task": latest, "nested_parent": str(parent) if parent else None})
    return rows


def run(argv: list[str]) -> int:
    argv, target_opt = pop_option(argv, "--target")
    argv, scan_opt = pop_option(argv, "--scan")
    as_json = "--json" in argv
    rest = [a for a in argv if a != "--json"]
    if rest:
        print(f"mah doctor: 알 수 없는 인자 {rest}\n사용: {HELP}", file=sys.stderr)
        return 2
    if scan_opt:
        base = Path(scan_opt).expanduser().resolve()
        if not base.is_dir():
            print(f"mah doctor: 폴더가 없습니다: {base}", file=sys.stderr)
            return 1
        rows = scan(base)
        if as_json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        print(f"mah doctor --scan {base}: 하네스 {len(rows)}개")
        print(f"  {'종류':<7}{'동거':<5}{'버전':<9}{'task':>5}  {'최근':<11}경로  (중첩 부모)")
        for r in rows:
            nest = f"  (안: {r['nested_parent']})" if r["nested_parent"] else ""
            print(f"  {r['kind']:<7}{'예' if r['cotenant'] else '-':<5}{(r['legacy_version'] or '-'):<9}{r['tasks']:>5}  {r['last_task']:<11}{r['path']}{nest}")
        return 0

    target = Path(target_opt or Path.cwd()).resolve()
    root = rootmod.find_root(target)
    if root is None:
        if install.is_legacy(target):
            print(f"mah doctor: 레거시 설치본입니다 — `mah migrate --target {target}`", file=sys.stderr)
        else:
            print(f"mah doctor: 하네스 루트가 아님({target}) — `mah init`", file=sys.stderr)
        return 1
    lines = checks(root)
    if as_json:
        print(json.dumps([{"level": l, "check": n, "detail": d} for l, n, d in lines], ensure_ascii=False, indent=2))
    else:
        print(f"mah doctor — 루트: {root} (플러그인 {install.plugin_version()})")
        for level, name, detail in lines:
            print(f"  {level:<4} {name}: {detail}")
    fails = sum(1 for l, _, _ in lines if l == "FAIL")
    if not as_json:
        print(f"  FAIL {fails} / WARN {sum(1 for l, _, _ in lines if l == 'WARN')}")
    return 1 if fails else 0

"""설치·이전·되돌리기·점검(init/migrate/rollback/doctor)이 함께 쓰는 공용 로직.

- 종류 판정: v4 루트(`.harness/manifest.json`) / 레거시 설치본(`_shared/backends.json`만) / 동거
  (`AGENTS.md` 또는 `.codex/` — Codex 하네스가 같은 `_shared/`를 쓴다).
- `_local/` 스캐폴드 정본(SCAFFOLD) — "스캐폴드 상태"는 이 내용과 바이트 동일한 것.
- 백업 위치: 환경변수 `MAH_BACKUP_DIR`(기본 `~/.claude/multi-agent-harness/backups`).
- 레거시 시스템 파일 목록(LEGACY_ROOT_FILES): 레거시 생성기 init.py가 템플릿에서 깔던 루트 직속
  파일. 이름이 흔한 것(README·LICENSE 등)은 서명 문자열이 본문에 있을 때만 시스템 파일로 본다.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
from pathlib import Path

from mah import root as rootmod

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
LEGACY_MARK = Path("_shared") / "backends.json"
SETTINGS_REL = Path(".claude") / "settings.json"
AGENT_REL = Path(".claude") / "agents" / "claude-main.md"
MCP_REL = Path(".mcp.json")
LEGACY_DIR = Path("_local") / "legacy"
GATE_SCRIPTS = ("_shared/hooks/approval_gate.py", "_shared/hooks/audit_gate.py")
AUDIT_SCRIPT = "_shared/hooks/audit_gate.py"
AUDIT_POLICY = {"policy": {"completion": {"audit_roles": ["codex-critic", "codex-main"]}}}
BACKUP_ENV = "MAH_BACKUP_DIR"
DEFAULT_BACKUP = Path("~") / ".claude" / "multi-agent-harness" / "backups"

SCAFFOLD = {
    "_local/backends.override.json": "{}\n",
    "_local/learnings.md": "# 프로젝트 교훈 — 재사용 가능한 것만 append: `## [날짜] [작업명]` + 교훈·근거·worker\n",
    "_local/vault.config": (
        "# 볼트 브리지 설정 — `mah export`(libexec/export_to_vault.sh)가 읽는다. 쓰려면 주석을 풀어 값을 넣는다.\n"
        "# vault=~/vaults/knot             # 볼트 경로. 우선순위: --vault > $KNOT_VAULT > 이 값 > $HOME/vaults/knot\n"
        "# domain=<도메인>                  # 기본 도메인 → inbox/notes/<도메인> (export 시 --domain 이 우선)\n"
        "# inbox_dir=inbox/notes/<도메인>   # (고급) 목적지 하위경로 직접 지정. domain 보다 우선\n"
    ),
}
LEGACY_LEARNINGS_HEADER = "\n## 레거시 _shared/learnings.md에서 이전\n\n"

# 루트 직속 레거시 시스템 파일: (상대경로, 서명 문자열 | None=이름만으로 확정)
LEGACY_ROOT_FILES = (
    ("VERSION", None),
    (".multiagent-flavor", None),
    ("assets/brand/harness-multiagent-banner.png", None),
    ("README.md", "MultiAgent"),
    ("CHANGELOG.md", "MultiAgent"),
    ("KNOWN_ISSUES.md", "알려진 이슈"),
    ("NOTICE", "Operating Principles"),
    ("LICENSE", "netwaif"),
)
SCAN_EXCLUDE = {"node_modules", ".git", "Library", "_local", "tasks", "__pycache__", ".Trash", ".harness"}


# ── 종류 판정 ────────────────────────────────────────────────────────────────

def is_legacy(d: Path) -> bool:
    """`_shared/backends.json`만 있는 폴더. migrate 백업 폴더(backup.json 동반)는 설치본이 아니다."""
    return (d / LEGACY_MARK).is_file() and not rootmod.is_root(d) and not (d / "backup.json").is_file()


def kind(d: Path) -> str | None:
    if rootmod.is_root(d):
        return "v4"
    if is_legacy(d):
        return "legacy"
    return None


def is_cotenant(d: Path) -> bool:
    return (d / "AGENTS.md").is_file() or (d / ".codex").is_dir()


def legacy_version(d: Path) -> str:
    v = d / "VERSION"
    if v.is_file():
        s = v.read_text(encoding="utf-8", errors="replace").strip()
        if s:
            return s
    ch = d / "CHANGELOG.md"
    if ch.is_file():
        m = re.search(r"^## \[([^\]]+)\]", ch.read_text(encoding="utf-8", errors="replace"), re.M)
        if m:
            return m.group(1)
    return "unknown"


def ancestor_roots(d: Path) -> list[Path]:
    """d 위쪽의 v4·레거시 루트(가까운 순)."""
    return [p for p in Path(d).resolve().parents if kind(p)]


def descendant_roots(d: Path, depth: int) -> list[Path]:
    """d 아래(깊이 depth까지, 심링크 미추적, SCAN_EXCLUDE 제외)의 v4·레거시 루트. d 자신은 제외."""
    found: list[Path] = []
    base = Path(d)

    def walk(p: Path, level: int) -> None:
        try:
            entries = sorted(p.iterdir())
        except OSError:
            return
        for e in entries:
            if e.name in SCAN_EXCLUDE or e.is_symlink() or not e.is_dir():
                continue
            if kind(e):
                found.append(e)
            if level < depth:
                walk(e, level + 1)

    walk(base, 1)
    return found


def task_stats(d: Path) -> tuple[int, str]:
    """(task 수, 최근 task.md 수정일 또는 '-')."""
    tasks = d / "tasks"
    if not tasks.is_dir():
        return 0, "-"
    n, latest = 0, 0.0
    for t in tasks.iterdir():
        f = t / "task.md"
        if t.is_dir() and f.is_file():
            n += 1
            latest = max(latest, f.stat().st_mtime)
    return n, (_dt.datetime.fromtimestamp(latest).strftime("%Y-%m-%d") if latest else "-")


# ── 파일 유틸 ────────────────────────────────────────────────────────────────

def plugin_version() -> str:
    try:
        return str(json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")).get("version", "?"))
    except (OSError, ValueError):
        return "?"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def dumps(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def manifest(config_base: str, cotenant: bool, nested: bool, **extra) -> dict:
    m = {"schema": rootmod.SCHEMA, "flavor": "claude",
         "installed_at": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "plugin_version": plugin_version(), "config_base": config_base, "cotenant": cotenant, "nested": nested}
    m.update(extra)
    return m


def is_scaffold(root: Path, rel: str) -> bool:
    """파일이 없거나 스캐폴드 정본과 바이트 동일하면 True."""
    p = root / rel
    return (not p.exists()) or p.read_bytes() == SCAFFOLD[rel].encode("utf-8")


# ── 백업 위치 ────────────────────────────────────────────────────────────────

def backup_base() -> Path:
    env = os.environ.get(BACKUP_ENV)
    return Path(env).expanduser() if env else DEFAULT_BACKUP.expanduser()


def slug(path: Path) -> str:
    s = re.sub(r"[^\w.-]+", "-", str(path), flags=re.U).strip("-")
    return s[-80:] or "root"


def new_backup_dir(root: Path) -> Path:
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    base = backup_base() / f"{slug(root)}-{stamp}"
    d, i = base, 1
    while d.exists():
        d = Path(f"{base}-{i}")
        i += 1
    return d


def backups_for(root: Path) -> list[Path]:
    """이 루트의 완료된 백업 폴더(최신 먼저). backup.json의 root 절대경로로 대조한다."""
    base = backup_base()
    if not base.is_dir():
        return []
    out = []
    for d in base.iterdir():
        meta = d / "backup.json"
        if not meta.is_file():
            continue
        try:
            m = read_json(meta)
        except (OSError, ValueError):
            continue
        if m.get("root") == str(root) and m.get("status") == "complete":
            out.append(d)
    return sorted(out, key=lambda p: p.name, reverse=True)


# ── 레거시 settings.json 게이트 배선 ───────────────────────────────────────────

def _is_gate_handler(h) -> bool:
    return isinstance(h, dict) and any(s in str(h.get("command", "")) for s in GATE_SCRIPTS)


def gate_handlers(settings) -> list[dict]:
    """settings의 hooks.*[].hooks[] 중 레거시 게이트 핸들러 전부."""
    out: list[dict] = []
    hooks = settings.get("hooks") if isinstance(settings, dict) else None
    if not isinstance(hooks, dict):
        return out
    for groups in hooks.values():
        if not isinstance(groups, list):
            continue
        for g in groups:
            if isinstance(g, dict) and isinstance(g.get("hooks"), list):
                out.extend(h for h in g["hooks"] if _is_gate_handler(h))
    return out


def strip_gate_handlers(settings: dict) -> dict:
    """게이트 핸들러만 뺀 새 settings. 빈 matcher 그룹·빈 이벤트 배열·빈 hooks 객체는 정리."""
    new = dict(settings)
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return new
    new_hooks = {}
    for event, groups in hooks.items():
        if not isinstance(groups, list):
            new_hooks[event] = groups
            continue
        kept_groups = []
        for g in groups:
            if isinstance(g, dict) and isinstance(g.get("hooks"), list):
                g2 = dict(g)
                g2["hooks"] = [h for h in g["hooks"] if not _is_gate_handler(h)]
                if g2["hooks"]:
                    kept_groups.append(g2)
            else:
                kept_groups.append(g)
        if kept_groups:
            new_hooks[event] = kept_groups
    if new_hooks:
        new["hooks"] = new_hooks
    else:
        new.pop("hooks", None)
    return new


# ── 레거시 루트 직속 시스템 파일 ───────────────────────────────────────────────

def legacy_root_files(root: Path) -> tuple[list[str], list[str]]:
    """(옮길 상대경로, 이름은 목록에 있으나 서명 불일치로 보존하는 상대경로)."""
    move, keep = [], []
    for rel, sig in LEGACY_ROOT_FILES:
        p = root / rel
        if not p.is_file():
            continue
        if sig is None or sig in p.read_text(encoding="utf-8", errors="replace"):
            move.append(rel)
        else:
            keep.append(rel)
    return move, keep


def copy_any(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy2(src, dst)


def remove_empty_parents(path: Path, stop: Path) -> None:
    """path부터 stop 직전까지 빈 디렉터리를 지운다."""
    p = path
    while p != stop and stop in p.parents:
        try:
            p.rmdir()
        except OSError:
            return
        p = p.parent

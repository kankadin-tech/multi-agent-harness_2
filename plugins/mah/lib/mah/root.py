"""하네스 루트 탐지 — 단일 정본.

v4의 하네스 루트는 `.harness/manifest.json`이 있는 디렉터리다. 레거시 설치본
(`_shared/backends.json`만 있는 폴더)은 루트로 치지 않는다 — 플러그인은 레거시 폴더에서
완전한 no-op이고, 레거시는 자기 배선(`.claude/settings.json`)으로 계속 동작한다.

manifest 읽기 계약(생성은 `mah init` 몫):
    {"schema": 1, "flavor": "claude", "installed_at": …, "plugin_version": …,
     "config_base": "plugin" | "shared", "cotenant": bool, "nested": bool, …}
`schema`가 이 코드가 아는 값(SCHEMA)보다 크거나 JSON이 깨졌으면 `manifest_problem()`이
사유를 돌려주고, 호출자(hook)는 워커 호출만 거부하고 나머지는 통과시킨다.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

MANIFEST_REL = Path(".harness") / "manifest.json"
SCHEMA = 1
ROOT_ENV = "MULTIAGENT_ROOT"


def is_root(d: Path) -> bool:
    return (d / MANIFEST_REL).is_file()


def find_root(start: Path) -> Path | None:
    """start(파일이면 부모)의 실경로에서 위로 올라가 가장 가까운 루트. 없으면 None."""
    p = Path(start).resolve()
    if p.is_file():
        p = p.parent
    for d in (p, *p.parents):
        if is_root(d):
            return d
    return None


def resolve_root(explicit: str | None = None, target: str | None = None,
                 cwd: str | None = None) -> Path | None:
    """우선순위: 명시 --root > 환경변수 MULTIAGENT_ROOT(manifest가 있을 때만) >
    대상 경로(brief·task 경로를 받는 명령은 그 경로 기준) > cwd."""
    if explicit:
        p = Path(explicit).resolve()
        return p if is_root(p) else None
    env = os.environ.get(ROOT_ENV)
    if env:
        p = Path(env).resolve()
        if is_root(p):
            return p
    if target:
        r = find_root(Path(target))
        if r is not None:
            return r
    return find_root(Path(cwd) if cwd else Path.cwd())


def outer_root(root: Path) -> Path | None:
    """root 위쪽에 또 다른 루트가 있으면 그 경로(중첩 경고용). 없으면 None."""
    for d in root.parents:
        if is_root(d):
            return d
    return None


def read_manifest(root: Path) -> dict:
    """깨진 JSON·객체가 아닌 최상위는 ValueError."""
    data = json.loads((root / MANIFEST_REL).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("manifest 최상위가 객체가 아님")
    return data


def manifest_problem(root: Path) -> str | None:
    """manifest를 이 코드가 다룰 수 없으면 사유 문자열, 정상이면 None."""
    try:
        m = read_manifest(root)
    except (OSError, ValueError) as e:
        return f"manifest 손상({root / MANIFEST_REL}): {e}"
    schema = m.get("schema", SCHEMA)
    if not isinstance(schema, int) or isinstance(schema, bool):
        return f"manifest schema 값이 정수가 아님: {schema!r}"
    if schema > SCHEMA:
        return f"플러그인 갱신 필요 — manifest schema {schema} > 이 플러그인이 아는 {SCHEMA}"
    return None

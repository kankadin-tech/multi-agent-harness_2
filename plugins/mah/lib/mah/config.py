"""유효 backends 설정.

기본값 = manifest `config_base`가 "shared"면 `<root>/_shared/backends.json`(Codex 하네스와 같은
루트를 쓰는 동거 프로젝트 — 그 파일은 Codex도 읽으므로 절대 쓰지 않는다), 아니면 플러그인
`config/backends.json`. 그 위에 `<root>/_local/backends.override.json`을 JSON merge-patch
(RFC 7396: 객체 재귀, 배열·스칼라 교체, null=키 삭제)한다. 병합 로직은 여기 한 곳뿐이다.

`policy` 블록은 기본값(DEFAULT_POLICY)이 항상 채워진 채 돌아온다 — 동거 루트의 레거시
파일에는 그 키가 없기 때문이다.
"""
from __future__ import annotations

import json
from pathlib import Path

from mah import root as rootmod

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PLUGIN_ROOT / "config" / "backends.json"
SHARED_REL = Path("_shared") / "backends.json"
OVERRIDE_REL = Path("_local") / "backends.override.json"

DEFAULT_POLICY = {
    "budget": {"default_max_worker_calls": 6},
    "completion": {"require_verification": True, "audit_roles": []},
    "gate": {"blocked_mcp_prefixes": ["mcp__codex__"]},
}
CALL_TYPES = ("native", "mcp", "cli", "api")


def deep_merge(base, override):
    """base 위에 override를 얹은 새 값을 돌려준다(입력은 바꾸지 않음)."""
    if not isinstance(base, dict) or not isinstance(override, dict):
        return override
    merged = dict(base)
    for key, val in override.items():
        if val is None:
            merged.pop(key, None)
        elif isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], val)
        else:
            merged[key] = val
    return merged


def base_path(root: Path) -> Path:
    """manifest의 config_base에 따른 기본 설정 파일 경로."""
    try:
        base = rootmod.read_manifest(root).get("config_base", "plugin")
    except (OSError, ValueError):
        base = "plugin"
    return root / SHARED_REL if base == "shared" else DEFAULT_CONFIG


def _load_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: 최상위가 객체가 아님")
    return data


def effective(root: Path) -> dict:
    """루트 기준 유효 설정. 기본 파일이 없거나 깨졌으면 예외(OSError/ValueError)."""
    cfg = _load_json(base_path(root))
    override = root / OVERRIDE_REL
    if override.is_file():
        cfg = deep_merge(cfg, _load_json(override))
    cfg["policy"] = deep_merge(DEFAULT_POLICY, cfg.get("policy") or {})
    return cfg


def policy(cfg: dict) -> dict:
    return deep_merge(DEFAULT_POLICY, cfg.get("policy") or {})


# ── 스키마 검사 ──────────────────────────────────────────────────────────────

def _validate_backend(where: str, spec, errors: list[str], allow_fallbacks: bool) -> None:
    if not isinstance(spec, dict):
        errors.append(f"{where}: 객체가 아님")
        return
    ct = spec.get("call_type")
    if ct not in CALL_TYPES:
        errors.append(f"{where}: call_type은 {'|'.join(CALL_TYPES)} 중 하나여야 함 (현재 {ct!r})")
        return
    if "model" in spec and not isinstance(spec["model"], str):
        errors.append(f"{where}: model은 문자열이어야 함")
    if "timeout" in spec and (isinstance(spec["timeout"], bool)
                              or not isinstance(spec["timeout"], (int, float)) or spec["timeout"] <= 0):
        errors.append(f"{where}: timeout은 양수여야 함")
    sub = spec.get(ct)
    if ct == "native":
        if not isinstance(sub, dict) or not isinstance(sub.get("subagent_type"), str):
            errors.append(f"{where}: native.subagent_type(문자열) 필요")
    elif ct == "mcp":
        if not isinstance(sub, dict) or not isinstance(sub.get("tool"), str):
            errors.append(f"{where}: mcp.tool(문자열) 필요")
    elif ct == "cli":
        if not isinstance(sub, dict) or not isinstance(sub.get("command"), str):
            errors.append(f"{where}: cli.command(문자열) 필요")
        elif not isinstance(sub.get("args_template"), list) or not all(isinstance(a, str) for a in sub["args_template"]):
            errors.append(f"{where}: cli.args_template는 문자열 배열이어야 함")
        elif "@model" in sub["args_template"] and not isinstance(spec.get("model"), str):
            errors.append(f"{where}: args_template에 @model이 있는데 model 키가 없음")
    elif ct == "api":
        if not isinstance(sub, dict) or not isinstance(sub.get("ref"), str):
            errors.append(f"{where}: api.ref(문자열) 필요")
        elif "required_env" in sub and (not isinstance(sub["required_env"], list)
                                        or not all(isinstance(e, str) for e in sub["required_env"])):
            errors.append(f"{where}: api.required_env는 문자열 배열이어야 함")
    if "fallbacks" in spec:
        if not allow_fallbacks:
            errors.append(f"{where}: 폴백 안에 fallbacks 중첩 불가")
        elif not isinstance(spec["fallbacks"], list):
            errors.append(f"{where}: fallbacks는 배열이어야 함")
        else:
            for i, fb in enumerate(spec["fallbacks"]):
                _validate_backend(f"{where}.fallbacks[{i}]", fb, errors, allow_fallbacks=False)


def validate(cfg: dict) -> list[str]:
    """위반 목록(빈 목록 = 정상)."""
    errors: list[str] = []
    workers = cfg.get("workers")
    if not isinstance(workers, dict) or not workers:
        return ["workers: 비어 있지 않은 객체여야 함"]
    for role, spec in workers.items():
        if not isinstance(role, str) or not role or "/" in role or any(c.isspace() for c in role):
            errors.append(f"workers: role 이름 부적합 {role!r}")
        _validate_backend(f"workers.{role}", spec, errors, allow_fallbacks=True)
    pol = cfg.get("policy", {})
    if not isinstance(pol, dict):
        errors.append("policy: 객체여야 함")
        return errors
    budget = pol.get("budget", {})
    if not isinstance(budget, dict):
        errors.append("policy.budget: 객체여야 함")
    else:
        n = budget.get("default_max_worker_calls", 6)
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            errors.append("policy.budget.default_max_worker_calls: 0 이상 정수여야 함")
    comp = pol.get("completion", {})
    if not isinstance(comp, dict):
        errors.append("policy.completion: 객체여야 함")
    else:
        if not isinstance(comp.get("require_verification", True), bool):
            errors.append("policy.completion.require_verification: bool이어야 함")
        roles = comp.get("audit_roles", [])
        if not isinstance(roles, list) or not all(isinstance(r, str) for r in roles):
            errors.append("policy.completion.audit_roles: 문자열 배열이어야 함")
    gate = pol.get("gate", {})
    if not isinstance(gate, dict):
        errors.append("policy.gate: 객체여야 함")
    else:
        prefixes = gate.get("blocked_mcp_prefixes", [])
        if not isinstance(prefixes, list) or not all(isinstance(p, str) and p for p in prefixes):
            errors.append("policy.gate.blocked_mcp_prefixes: 비어 있지 않은 문자열의 배열이어야 함")
    return errors


# ── 게이트·hook이 쓰는 파생 정보 ────────────────────────────────────────────

def worker_roles(cfg: dict) -> tuple[str, ...]:
    return tuple((cfg.get("workers") or {}).keys())


def _backends(spec: dict):
    yield spec
    for fb in spec.get("fallbacks") or []:
        if isinstance(fb, dict):
            yield fb


def mcp_tool_roles(cfg: dict) -> dict[str, list[str]]:
    """MCP 도구명 → 그 도구를 1차로 쓰는 role 목록."""
    out: dict[str, list[str]] = {}
    for role, spec in (cfg.get("workers") or {}).items():
        if isinstance(spec, dict) and spec.get("call_type") == "mcp":
            tool = (spec.get("mcp") or {}).get("tool")
            if isinstance(tool, str):
                out.setdefault(tool, []).append(role)
    return out


def native_subagent_roles(cfg: dict) -> dict[str, str]:
    """native.subagent_type(`mah:` 접두 제거) → role."""
    out: dict[str, str] = {}
    for role, spec in (cfg.get("workers") or {}).items():
        if isinstance(spec, dict) and spec.get("call_type") == "native":
            sub = (spec.get("native") or {}).get("subagent_type")
            if isinstance(sub, str):
                out[strip_plugin_prefix(sub)] = role
    return out


def cli_commands(cfg: dict) -> set[str]:
    """설정에 등장하는 워커 CLI 명령명 전부(1차 + 폴백)."""
    names: set[str] = set()
    for spec in (cfg.get("workers") or {}).values():
        if not isinstance(spec, dict):
            continue
        for b in _backends(spec):
            if b.get("call_type") == "cli":
                cmd = (b.get("cli") or {}).get("command")
                if isinstance(cmd, str):
                    names.add(cmd)
    return names


def strip_plugin_prefix(name: str) -> str:
    return name[4:] if name.startswith("mah:") else name

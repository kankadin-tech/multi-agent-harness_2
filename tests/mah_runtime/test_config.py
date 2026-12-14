#!/usr/bin/env python3
"""K: 유효 설정 — merge-patch(재귀·배열 교체·null 삭제), config_base shared, validate 음성, @model 치환,
플러그인 기본 설정 불변조건, 현장 스키마 특징을 가진 합성 픽스처 호환."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import *  # noqa: E402,F401,F403
from _lib import DISPATCHER, PLUGIN, check, clean_env, envelope, fake_bin, finish, mah, make_root, make_task, tmp_count  # noqa: E402

import subprocess  # noqa: E402

from mah import config as configmod  # noqa: E402

# 현장 설정 3종의 스키마 특징(커스텀 role, 추가 키, 리터럴 모델명, 레거시 api.ref 표기, mcp 1차+cli 폴백,
# retired_workers·role_note·폴백 속 cli.timeout 등 미지 키)을 가진 합성 픽스처. 실제 값은 복사하지 않았다.
FIELD_LIKE = {
    "schema_version": "1", "flavor": "claude", "multiagent_root_env": "MULTIAGENT_ROOT",
    "workers": {
        "claude-main": {"model": "host-default", "call_type": "native",
                        "native": {"subagent_type": "claude-main", "prompt_source": "brief", "model_alias": "x-alias"},
                        "approval_class": "worker", "result_capture": "orchestrator"},
        "codex-main": {"model": "codex-default", "call_type": "mcp",
                       "mcp": {"tool": "mcp__codex__codex", "args_template": {"prompt": "@brief_content", "sandbox": "workspace-write",
                                                                             "config": {"sandbox_workspace_write": {"network_access": True}}}},
                       "brief_mode": "content", "cwd_policy": "task_dir", "timeout": 300,
                       "fallbacks": [{"model": "codex-default", "call_type": "cli", "brief_mode": "stdin", "timeout": 2700, "cwd_policy": "task_dir",
                                      "cli": {"command": "codex", "args_template": ["exec", "-m", "literal-model", "--skip-git-repo-check", "--sandbox", "workspace-write", "-c", "k=v", "-"],
                                              "non_interactive": {"stdin": "brief"}}}]},
        "codex-fix": {"model": "codex-default", "call_type": "mcp", "mcp": {"tool": "mcp__codex__codex", "args_template": {}},
                      "cwd_policy": "target",
                      "fallbacks": [{"model": "codex-default", "call_type": "cli", "brief_mode": "stdin", "timeout": 10, "cwd_policy": "target",
                                     "cli": {"command": "codex", "args_template": ["exec", "--skip-git-repo-check", "-"]}}]},
        "codex-critic": {"model": "codex-default", "call_type": "cli", "brief_mode": "stdin", "timeout": 1800, "cwd_policy": "task_dir",
                         "cli": {"command": "codex", "args_template": ["exec", "--skip-git-repo-check", "--sandbox", "read-only", "-"]}, "fallbacks": []},
        "gemini-finder": {"model": "literal-gemini-high", "call_type": "cli", "brief_mode": "content",
                          "cli": {"command": "agy", "args_template": ["--model", "literal-gemini-high", "--print-timeout", "15m", "--prompt", "@brief_content"],
                                  "timeout": 900},
                          "cwd_policy": "isolated_tmp", "write_policy": "none", "timeout": 900,
                          "role_note": "포인터 전용 모드",
                          "fallbacks": [{"model": "literal-gemini-low", "call_type": "cli", "brief_mode": "content", "timeout": 900,
                                         "cli": {"command": "agy", "args_template": ["--model", "literal-gemini-low", "--prompt", "@brief_content"], "timeout": 900}},
                                        {"model": "gemini-api-flash-latest", "call_type": "api", "timeout": 900,
                                         "api": {"ref": "adapters/gemini_api.sh", "required_env": ["GEMINI_API_KEY"], "brief_pass": "arg1"},
                                         "cli": {"timeout": 900}}]},
        "codex-astra": {"model": "literal-astra", "call_type": "cli", "brief_mode": "stdin", "timeout": 2700, "cwd_policy": "task_dir",
                        "cli": {"command": "codex", "args_template": ["exec", "-m", "literal-astra", "--skip-git-repo-check", "-"]}},
    },
    "retired_workers": {"gemini": {"retired_at": "2026-09-20", "reason": "…", "config": {"call_type": "cli"}}},
}


def test_merge() -> None:
    print("K1 merge-patch 규칙(RFC 7396)")
    base = {"a": {"x": 1, "y": [1, 2], "z": {"k": "v"}}, "b": "s", "c": 3}
    over = {"a": {"x": 2, "y": [9], "z": {"k2": "v2"}}, "c": None, "d": True}
    out = configmod.deep_merge(base, over)
    check("객체는 재귀 병합", out["a"]["z"] == {"k": "v", "k2": "v2"})
    check("스칼라 교체", out["a"]["x"] == 2)
    check("배열 교체(이어붙이지 않음)", out["a"]["y"] == [9])
    check("null → 키 삭제", "c" not in out)
    check("새 키 추가", out["d"] is True)
    check("무관 키 보존", out["b"] == "s")
    check("입력 불변", base["a"]["x"] == 1 and base["c"] == 3)
    check("객체 위에 스칼라 → 교체", configmod.deep_merge({"a": {"x": 1}}, {"a": 5})["a"] == 5)


def test_effective(tmp: Path) -> None:
    print("K2 effective — 플러그인 기본 / config_base shared / 오버라이드 / policy 기본값")
    root = make_root(tmp, "plugin-base")
    eff = configmod.effective(root)
    check("기본 = 플러그인 config/backends.json", configmod.base_path(root) == PLUGIN / "config" / "backends.json")
    check("기본 설정에 gemini·codex-main·codex-critic·claude-main", set(eff["workers"]) >= {"gemini", "codex-main", "codex-critic", "claude-main"})
    check("policy 기본값 채워짐", eff["policy"]["budget"]["default_max_worker_calls"] == 6 and eff["policy"]["completion"]["require_verification"] is True)
    (root / "_local").mkdir()
    (root / "_local" / "backends.override.json").write_text(json.dumps(
        {"workers": {"gemini": {"model": "new-pin", "timeout": 1234}, "codex-critic": None, "custom": {"call_type": "cli", "model": "c", "cli": {"command": "agy", "args_template": ["@brief"]}}},
         "policy": {"completion": {"audit_roles": ["codex-critic"]}}}), encoding="utf-8")
    eff = configmod.effective(root)
    g = eff["workers"]["gemini"]
    check("오버라이드: 핀·timeout 교체, 나머지 키 보존(cwd_policy)", g["model"] == "new-pin" and g["timeout"] == 1234 and g["cwd_policy"] == "isolated_tmp")
    check("오버라이드: role 삭제(null)·커스텀 role 추가", "codex-critic" not in eff["workers"] and eff["workers"]["custom"]["model"] == "c")
    check("policy 부분 오버라이드 + 나머지 기본", eff["policy"]["completion"]["audit_roles"] == ["codex-critic"] and eff["policy"]["budget"]["default_max_worker_calls"] == 6)
    check("validate: 오버라이드 결과 정상", configmod.validate(eff) == [], str(configmod.validate(eff)))

    shared = make_root(tmp, "shared-base", {**MANIFEST_SHARED})
    (shared / "_shared").mkdir()
    (shared / "_shared" / "backends.json").write_text(json.dumps(FIELD_LIKE, ensure_ascii=False), encoding="utf-8")
    before = (shared / "_shared" / "backends.json").read_bytes()
    eff = configmod.effective(shared)
    check("config_base=shared → <root>/_shared/backends.json 이 기본", configmod.base_path(shared) == shared / "_shared" / "backends.json")
    check("shared 기본에 policy 키 없어도 기본값 채움", eff["policy"]["budget"]["default_max_worker_calls"] == 6)
    check("현장 스키마 특징 픽스처 validate 통과(커스텀 role·추가 키·리터럴 모델·레거시 api.ref)", configmod.validate(eff) == [], str(configmod.validate(eff)))
    check("MCP 도구명 → role 매핑(설정에서)", configmod.mcp_tool_roles(eff)["mcp__codex__codex"] == ["codex-main", "codex-fix"])
    check("cli 명령명 집합(1차+폴백)", configmod.cli_commands(eff) == {"codex", "agy"})
    check("native subagent_type(접두 없음)도 매핑", configmod.native_subagent_roles(eff) == {"claude-main": "claude-main"})
    r = mah(["config", "show"], shared)
    check("mah config show(shared) exit 0·JSON", r.returncode == 0 and json.loads(r.stdout)["workers"]["gemini-finder"]["role_note"] == "포인터 전용 모드")
    r = mah(["config", "validate"], shared)
    check("mah config validate(shared) exit 0", r.returncode == 0 and r.stdout.startswith("OK"), r.stdout + r.stderr)
    check("_shared/backends.json은 절대 쓰지 않는다(바이트 동일)", (shared / "_shared" / "backends.json").read_bytes() == before)
    (shared / "_shared" / "backends.json").unlink()
    r = mah(["config", "show"], shared)
    check("shared 기본 파일 없음 → 명확한 실패(exit 1)", r.returncode == 1 and "유효 설정" in r.stderr)


MANIFEST_SHARED = {"schema": 1, "flavor": "claude", "config_base": "shared", "cotenant": True}


def test_validate_negative(tmp: Path) -> None:
    print("K3 validate 음성 케이스 — 각 위반이 잡힌다")
    base = json.loads((PLUGIN / "config" / "backends.json").read_text(encoding="utf-8"))
    check("플러그인 기본 설정 자체는 validate 통과", configmod.validate(base) == [], str(configmod.validate(base)))
    cases = {
        "workers 비어 있음": {"workers": {}},
        "call_type 미지": {"workers": {"x": {"call_type": "ssh"}}},
        "cli.command 없음": {"workers": {"x": {"call_type": "cli", "cli": {"args_template": ["a"]}}}},
        "args_template 문자열 아님": {"workers": {"x": {"call_type": "cli", "cli": {"command": "agy", "args_template": [1]}}}},
        "@model인데 model 없음": {"workers": {"x": {"call_type": "cli", "cli": {"command": "agy", "args_template": ["--model", "@model"]}}}},
        "mcp.tool 없음": {"workers": {"x": {"call_type": "mcp", "mcp": {}}}},
        "native.subagent_type 없음": {"workers": {"x": {"call_type": "native", "native": {}}}},
        "api.ref 없음": {"workers": {"x": {"call_type": "api", "api": {"required_env": ["K"]}}}},
        "timeout 음수": {"workers": {"x": {"call_type": "cli", "timeout": -1, "cli": {"command": "agy", "args_template": []}}}},
        "fallbacks 배열 아님": {"workers": {"x": {"call_type": "cli", "cli": {"command": "agy", "args_template": []}, "fallbacks": {}}}},
        "폴백 속 폴백 중첩": {"workers": {"x": {"call_type": "cli", "cli": {"command": "agy", "args_template": []},
                                             "fallbacks": [{"call_type": "cli", "cli": {"command": "agy", "args_template": []}, "fallbacks": []}]}}},
        "role 이름에 공백": {"workers": {"bad role": {"call_type": "cli", "cli": {"command": "agy", "args_template": []}}}},
        "policy 예산 문자열": {**base, "policy": {"budget": {"default_max_worker_calls": "6"}}},
        "policy require_verification 문자열": {**base, "policy": {"completion": {"require_verification": "yes"}}},
        "policy audit_roles 문자열": {**base, "policy": {"completion": {"audit_roles": "codex-critic"}}},
    }
    for name, cfg in cases.items():
        errs = configmod.validate(cfg)
        check(f"위반 탐지: {name}", bool(errs), str(errs))
    root = make_root(tmp, "k3")
    (root / "_local").mkdir()
    (root / "_local" / "backends.override.json").write_text(json.dumps({"workers": {"gemini": {"cli": {"args_template": "nope"}}}}), encoding="utf-8")
    r = mah(["config", "validate"], root)
    check("mah config validate 위반 → exit 1 + FAIL 줄", r.returncode == 1 and "FAIL" in r.stdout, r.stdout)
    (root / "_local" / "backends.override.json").write_text("{broken", encoding="utf-8")
    r = mah(["config", "show"], root)
    check("깨진 오버라이드 → show exit 1 + 사유", r.returncode == 1 and "유효 설정" in r.stderr)
    (root / "_local" / "backends.override.json").write_text("[1]", encoding="utf-8")
    r = mah(["config", "validate"], root)
    check("최상위가 객체 아닌 오버라이드 → exit 1", r.returncode == 1)


def test_model_placeholder(tmp: Path) -> None:
    print("K4 @model 자리표시 치환(디스패처) — 1차·폴백 각자, 리터럴은 그대로")
    root = make_root(tmp, "k4")
    bin_ = tmp / "k4bin"
    fake_bin(bin_, "agy", 'echo "ARGS: $*"\n')
    make_task(root, "t1", "workers_approved:\n  - worker: gemini\n  - worker: lit\n  - worker: fb\nmax_worker_calls: 9\n", roles=("gemini", "lit", "fb"))
    (root / "_local").mkdir()
    (root / "_local" / "backends.override.json").write_text(json.dumps({"workers": {
        "lit": {"call_type": "cli", "model": "m-lit", "cli": {"command": "agy", "args_template": ["--model", "literal-name", "--prompt", "@brief_content"]}},
        "fb": {"call_type": "cli", "model": "m-primary", "cli": {"command": "claude", "args_template": ["--model", "@model", "-p", "@brief_content"]},
               "fallbacks": [{"call_type": "cli", "model": "m-fallback", "cli": {"command": "agy", "args_template": ["--model", "@model", "--prompt", "@brief_content"]}}]},
    }}), encoding="utf-8")
    fake_bin(bin_, "claude", "exit 1\n")
    r = mah(["call", "gemini", "tasks/t1/workers/gemini/brief.md"], root, path_prefix=bin_)
    e = envelope(r)
    check("gemini(기본 설정) @model → model 키 값으로 치환", r.returncode == 0 and "--model gemini-4-neon-xhigh" in e.get("stdout", ""), r.stdout + r.stderr)
    check("치환 후 envelope.model도 같은 값", e.get("model") == "gemini-4-neon-xhigh")
    r = mah(["call", "lit", "tasks/t1/workers/lit/brief.md"], root, path_prefix=bin_)
    check("리터럴 모델명 args_template은 그대로", "--model literal-name" in envelope(r).get("stdout", ""), r.stdout + r.stderr)
    r = mah(["call", "fb", "tasks/t1/workers/fb/brief.md"], root, path_prefix=bin_)
    e = envelope(r)
    check("폴백 항목은 자기 model로 치환", r.returncode == 0 and e.get("fallback_used") is True and "--model m-fallback" in e.get("stdout", ""), r.stdout + r.stderr)
    (root / "_local" / "backends.override.json").write_text(json.dumps({"workers": {
        "lit": {"call_type": "cli", "cli": {"command": "agy", "args_template": ["--model", "@model"]}, "model": None}}}), encoding="utf-8")
    r = mah(["call", "lit", "tasks/t1/workers/lit/brief.md"], root, path_prefix=bin_)
    check("@model인데 model 없음 → 실행하지 않고 error envelope", r.returncode != 0 and "@model" in envelope(r).get("stderr_sanitized", ""), r.stdout)


def main() -> int:
    before = tmp_count()
    test_merge()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        test_effective(tmp)
        test_validate_negative(tmp)
        test_model_placeholder(tmp)
    check("시스템 임시폴더 잔재 없음", tmp_count() == before)
    return finish()


if __name__ == "__main__":
    sys.exit(main())

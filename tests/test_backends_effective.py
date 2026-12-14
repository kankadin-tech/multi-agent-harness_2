#!/usr/bin/env python3
"""B4·B5: 유효 backends 설정(backends_effective.py) 병합 규칙 + 정본 backends.json 기본값."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EFF = REPO / "_shared/adapters/backends_effective.py"
sys.path.insert(0, str(EFF.parent))
import backends_effective as be  # noqa: E402

FAILS: list[str] = []
PASSES = 0


def check(desc: str, ok: bool, extra: str = "") -> None:
    global PASSES
    if ok:
        PASSES += 1
        print(f"  PASS: {desc}")
    else:
        FAILS.append(desc)
        print(f"  FAIL: {desc} {extra}")


def test_merge() -> None:
    print("B5 깊은 병합 규칙")
    base = {"a": {"x": 1, "y": [1, 2], "z": {"k": "v"}}, "b": "s", "c": 3}
    over = {"a": {"x": 2, "y": [9], "z": {"k2": "v2"}}, "c": None, "d": True}
    out = be.deep_merge(base, over)
    check("객체는 재귀 병합", out["a"]["z"] == {"k": "v", "k2": "v2"})
    check("스칼라 교체", out["a"]["x"] == 2)
    check("배열 교체(이어붙이지 않음)", out["a"]["y"] == [9])
    check("null → 키 삭제", "c" not in out)
    check("새 키 추가", out["d"] is True)
    check("무관 키 보존", out["b"] == "s")
    check("입력 불변", base["a"]["x"] == 1 and base["c"] == 3)


def test_cli(tmp: Path) -> None:
    print("B5 CLI --root")
    root = tmp / "r"
    (root / "_shared").mkdir(parents=True)
    (root / "_local").mkdir()
    base = {"schema_version": "1", "workers": {"gemini": {"model": "old", "timeout": 300, "cli": {"args_template": ["--model", "old"]}}, "x": {"model": "m"}}}
    (root / "_shared/backends.json").write_text(json.dumps(base), encoding="utf-8")
    r = subprocess.run([sys.executable, str(EFF), "--root", str(root)], capture_output=True, text=True)
    check("오버라이드 없음 → 기본 그대로, exit 0", r.returncode == 0 and json.loads(r.stdout) == base)
    (root / "_local/backends.override.json").write_text(json.dumps(
        {"workers": {"gemini": {"model": "new", "timeout": 900, "cli": {"args_template": ["--model", "new"]}}, "x": None, "custom": {"model": "c"}}}), encoding="utf-8")
    r = subprocess.run([sys.executable, str(EFF), "--root", str(root)], capture_output=True, text=True)
    eff = json.loads(r.stdout)
    check("오버라이드 병합: 핀·timeout 교체", eff["workers"]["gemini"]["model"] == "new" and eff["workers"]["gemini"]["timeout"] == 900)
    check("오버라이드 병합: role 삭제(null)·커스텀 role 추가", "x" not in eff["workers"] and eff["workers"]["custom"] == {"model": "c"})
    check("schema_version 보존", eff["schema_version"] == "1")
    (root / "_local/backends.override.json").write_text("{broken", encoding="utf-8")
    r = subprocess.run([sys.executable, str(EFF), "--root", str(root)], capture_output=True, text=True)
    check("깨진 오버라이드 → exit 2 + stderr 사유", r.returncode == 2 and "backends_effective" in r.stderr)
    (root / "_local/backends.override.json").write_text("[1]", encoding="utf-8")
    r = subprocess.run([sys.executable, str(EFF), "--root", str(root)], capture_output=True, text=True)
    check("최상위가 객체가 아닌 오버라이드 → exit 2", r.returncode == 2)


def test_canonical_defaults() -> None:
    print("B4 정본 backends.json 기본값")
    data = json.loads((REPO / "_shared/backends.json").read_text(encoding="utf-8"))
    for role in ("codex-main", "codex-critic"):
        fbs = data["workers"][role].get("fallbacks", [])
        cli_fbs = [fb for fb in fbs if fb.get("call_type") == "cli"]
        check(f"{role} CLI 폴백 존재", bool(cli_fbs))
        for fb in cli_fbs:
            args = fb["cli"]["args_template"]
            check(f"{role} CLI 폴백 --skip-git-repo-check(비-git 폴더 대응)", "--skip-git-repo-check" in args, str(args))
            check(f"{role} CLI 폴백 exec 바로 뒤에 위치", args[:2] == ["exec", "--skip-git-repo-check"], str(args))
            check(f"{role} CLI 폴백 timeout 900", fb.get("timeout") == 900, str(fb.get("timeout")))
    g = data["workers"]["gemini"]
    check("gemini primary timeout 900", g.get("timeout") == 900)
    cli_fbs = [fb for fb in g.get("fallbacks", []) if fb.get("call_type") == "cli"]
    check("gemini CLI 폴백 timeout 900", cli_fbs and all(fb.get("timeout") == 900 for fb in cli_fbs))


def main() -> int:
    before = len(os.listdir(tempfile.gettempdir()))
    test_merge()
    with tempfile.TemporaryDirectory() as d:
        test_cli(Path(d))
    test_canonical_defaults()
    check("시스템 임시폴더 잔재 없음", len(os.listdir(tempfile.gettempdir())) == before)
    print(f"  ({PASSES} pass / {len(FAILS)} fail)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())

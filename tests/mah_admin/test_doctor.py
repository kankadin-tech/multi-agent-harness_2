#!/usr/bin/env python3
"""T: mah doctor — 정상 PASS, 블록 변조·레거시 게이트 잔재·깨진 manifest FAIL, 워커 CLI 부재 WARN(exit 0),
--scan 이 (a)~(f)를 종류·동거·중첩까지 분류, --json 파싱."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import *  # noqa: E402,F401,F403
from _lib import LIB, check, finish, legacy_fixture, mah, read, tmp_count, use_backup_dir  # noqa: E402


def levels(out: str) -> dict[str, str]:
    """'  LEVEL 항목: 상세' 줄 → {항목: LEVEL} (같은 항목이 여럿이면 가장 나쁜 수준)."""
    rank = {"PASS": 0, "INFO": 0, "WARN": 1, "FAIL": 2}
    got: dict[str, str] = {}
    for line in out.splitlines():
        parts = line.strip().split(" ", 1)
        if len(parts) == 2 and parts[0] in rank and ":" in parts[1]:
            name = parts[1].split(":", 1)[0]
            if rank[parts[0]] >= rank.get(got.get(name, "PASS"), 0):
                got[name] = parts[0]
    return got


def test_checks(tmp: Path) -> None:
    print("T1 기본 점검 — PASS, 변조별 FAIL, CLI 부재 WARN")
    fake = tmp / "fakebin"
    fake.mkdir()
    for n in ("codex", "agy"):
        (fake / n).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        (fake / n).chmod(0o755)
    with_cli = {"PATH": f"{fake}:{os.environ.get('PATH', '')}"}
    root = tmp / "ok"
    root.mkdir()
    mah(["init", "--target", str(root)], tmp)
    r = mah(["doctor", "--target", str(root)], tmp, env=with_cli)
    lv = levels(r.stdout)
    check("정상 설치 → exit 0, FAIL 없음, 워커 CLI PASS", r.returncode == 0 and "FAIL" not in lv.values() and lv.get("워커 CLI") == "PASS", r.stdout)
    check("CLAUDE_CODE_SUBAGENT_MODEL 없음 → INFO", "INFO 워커 모델" in r.stdout and "부모 모델" in r.stdout)
    r = mah(["doctor", "--target", str(root)], tmp, env={**with_cli, "CLAUDE_CODE_SUBAGENT_MODEL": "some-model"})
    check("환경변수 있으면 PASS", "PASS 워커 모델" in r.stdout)
    (root / "x").mkdir()
    r = mah(["doctor", "--target", str(root / "x")], tmp, env=with_cli)
    check("하위 폴더에서도 루트를 찾아 점검", r.returncode == 0 and str(root.resolve()) in r.stdout, r.stdout)
    r = mah(["doctor", "--target", str(root), "--json"], tmp, env=with_cli)
    data = json.loads(r.stdout)
    check("--json: 배열 + level/check/detail", isinstance(data, list) and all({"level", "check", "detail"} <= set(x) for x in data))
    # 워커 CLI 부재 → WARN, exit 0 (python3 만 있는 PATH로 cli.py 직접 실행)
    only_py = tmp / "onlypy"
    only_py.mkdir()
    os.symlink(sys.executable, only_py / "python3")
    import subprocess
    e = {"PATH": str(only_py), "HOME": str(tmp / "home"), "MAH_BACKUP_DIR": str(tmp / "backups")}
    r = subprocess.run([sys.executable, "-I", str(LIB / "mah" / "cli.py"), "doctor", "--target", str(root)], capture_output=True, text=True, env=e)
    lv = levels(r.stdout)
    check("워커 CLI(codex·agy) 부재 → WARN + exit 0", r.returncode == 0 and lv.get("워커 CLI") == "WARN" and "FAIL" not in lv.values(), r.stdout + r.stderr)
    # 블록 변조
    cl = root / "CLAUDE.md"
    good = read(cl)
    cl.write_text(good.replace("**항상**", "**항상(변조)**"), encoding="utf-8")
    r = mah(["doctor", "--target", str(root)], tmp, env=with_cli)
    check("관리 블록 변조 → FAIL + exit 1", r.returncode == 1 and levels(r.stdout).get("관리 블록") == "FAIL", r.stdout)
    cl.write_text(good.replace("<!-- mah:end -->", ""), encoding="utf-8")
    r = mah(["doctor", "--target", str(root)], tmp, env=with_cli)
    check("마커 손상 → FAIL", r.returncode == 1 and "손상" in r.stdout, r.stdout)
    cl.write_text(good, encoding="utf-8")
    # 레거시 게이트 잔재
    s = root / ".claude" / "settings.json"
    s.parent.mkdir()
    s.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
        {"type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR/_shared/hooks/approval_gate.py\" --hook"}]}]}}), encoding="utf-8")
    r = mah(["doctor", "--target", str(root)], tmp, env=with_cli)
    check("settings.json 에 _shared/hooks 게이트 잔재 → FAIL(이중 판정)", r.returncode == 1 and levels(r.stdout).get("레거시 배선") == "FAIL" and "이중" in r.stdout, r.stdout)
    s.write_text(json.dumps({"hooks": {"PostToolUse": [{"matcher": "Write", "hooks": [{"type": "command", "command": "echo x"}]}]}}), encoding="utf-8")
    r = mah(["doctor", "--target", str(root)], tmp, env=with_cli)
    check("무관한 hook 만 있으면 PASS(양성 대조)", r.returncode == 0 and levels(r.stdout).get("레거시 배선") == "PASS", r.stdout)
    s.unlink()
    # 깨진 manifest / 미래 schema
    mf = root / ".harness" / "manifest.json"
    good_m = read(mf)
    mf.write_text("{broken", encoding="utf-8")
    r = mah(["doctor", "--target", str(root)], tmp, env=with_cli)
    check("깨진 manifest → FAIL", r.returncode == 1 and levels(r.stdout).get("manifest") == "FAIL", r.stdout)
    mf.write_text(json.dumps({"schema": 99}), encoding="utf-8")
    r = mah(["doctor", "--target", str(root)], tmp, env=with_cli)
    check("schema 99 → FAIL(플러그인 갱신 필요)", r.returncode == 1 and "갱신" in r.stdout, r.stdout)
    mf.write_text(json.dumps({"schema": 1, "flavor": "claude"}), encoding="utf-8")
    r = mah(["doctor", "--target", str(root)], tmp, env=with_cli)
    check("필수 키 누락 → FAIL", r.returncode == 1 and "필수 키" in r.stdout, r.stdout)
    mf.write_text(good_m, encoding="utf-8")
    # 설정 위반
    (root / "_local" / "backends.override.json").write_text(json.dumps({"workers": {"bad": {"call_type": "nope"}}}), encoding="utf-8")
    r = mah(["doctor", "--target", str(root)], tmp, env=with_cli)
    check("config validate 위반 → FAIL", r.returncode == 1 and levels(r.stdout).get("설정") == "FAIL", r.stdout)
    (root / "_local" / "backends.override.json").write_text("{}\n", encoding="utf-8")
    shutil.rmtree(root / "_local")
    r = mah(["doctor", "--target", str(root)], tmp, env=with_cli)
    check("_local 스캐폴드 없음 → WARN(exit 0)", r.returncode == 0 and levels(r.stdout).get("_local") == "WARN", r.stdout)
    # 중첩 WARN
    inner = root / "inner"
    inner.mkdir()
    mah(["init", "--target", str(inner), "--allow-nested"], tmp)
    r = mah(["doctor", "--target", str(root)], tmp, env=with_cli)
    check("후손 루트 → 중첩 WARN", r.returncode == 0 and levels(r.stdout).get("중첩") == "WARN" and "inner" in r.stdout, r.stdout)
    r = mah(["doctor", "--target", str(inner)], tmp, env=with_cli)
    check("조상 루트 → 중첩 WARN", levels(r.stdout).get("중첩") == "WARN", r.stdout)
    leg = legacy_fixture(tmp, "a", "doc-legacy")
    r = mah(["doctor", "--target", str(leg)], tmp, env=with_cli)
    check("레거시 설치본 대상 → exit 1 + migrate 안내", r.returncode == 1 and "mah migrate" in r.stderr, r.stderr)
    r = mah(["doctor", "--target", str(tmp / "fakebin")], tmp, env=with_cli)
    check("루트 아님 → exit 1", r.returncode == 1 and "mah init" in r.stderr, r.stderr)


def test_scan(tmp: Path) -> None:
    print("T2 --scan — (a)~(f) 분류: 종류·동거·버전·task 수·중첩 부모")
    base = tmp / "scan"
    base.mkdir()
    roots = {v: legacy_fixture(base, v) for v in ("a", "b", "c", "d", "e", "f")}
    mah(["migrate", "--target", str(roots["b"]), "--execute"], tmp)  # b 는 v4 로
    legacy_fixture(base / "node_modules", "a", "ignored")
    r = mah(["doctor", "--scan", str(base), "--json"], tmp)
    check("--scan --json exit 0 + 배열", r.returncode == 0, r.stdout + r.stderr)
    rows = {Path(x["path"]).resolve(): x for x in json.loads(r.stdout)}
    def row(p: Path):
        return rows.get(p.resolve())
    check("7개 발견(a,b,c,d,e,e/sub/inner,f) — node_modules·_local/legacy 제외", len(rows) == 7, str(sorted(str(p) for p in rows)))
    check("(a) legacy·비동거·1.9.0·task 1", row(roots["a"]) and row(roots["a"])["kind"] == "legacy" and not row(roots["a"])["cotenant"]
          and row(roots["a"])["legacy_version"] == "1.9.0" and row(roots["a"])["tasks"] == 1, str(row(roots["a"])))
    check("(b) 이전 후 v4", row(roots["b"]) and row(roots["b"])["kind"] == "v4" and row(roots["b"])["legacy_version"] is None, str(row(roots["b"])))
    check("(c)(d) 동거", row(roots["c"])["cotenant"] and row(roots["d"])["cotenant"])
    inner = roots["e"] / "sub" / "inner"
    check("(e) 안쪽 레거시의 중첩 부모 = 바깥", row(inner) and Path(row(inner)["nested_parent"]).resolve() == roots["e"].resolve(), str(row(inner)))
    check("(e) 바깥은 중첩 부모 없음", row(roots["e"])["nested_parent"] is None)
    check("(f) 특수문자 경로 발견", row(roots["f"]) is not None)
    check("최근 task 수정일: task 있으면 YYYY-MM-DD, 없으면(e/sub/inner) '-'",
          all(len(x["last_task"]) == 10 for x in rows.values() if x["tasks"]) and row(inner)["last_task"] == "-",
          str([x["last_task"] for x in rows.values()]))
    r = mah(["doctor", "--scan", str(base)], tmp)
    check("표 출력: 7개 + 종류 열", "하네스 7개" in r.stdout and "legacy" in r.stdout and "v4" in r.stdout, r.stdout)
    r = mah(["doctor", "--scan", str(base / "nope")], tmp)
    check("없는 폴더 → exit 1", r.returncode == 1)


def main() -> int:
    before = tmp_count()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        use_backup_dir(tmp)
        test_checks(tmp)
        test_scan(tmp)
        check("가짜 HOME 비어 있음(실제 홈 미사용)", not any((tmp / "home").iterdir()))
    check("시스템 임시폴더 잔재 없음", tmp_count() == before)
    return finish()


if __name__ == "__main__":
    sys.exit(main())

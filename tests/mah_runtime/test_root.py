#!/usr/bin/env python3
"""R: 루트 탐지 — root.py와 hooks/pretool.sh의 판정 일치, 비하네스·레거시 폴더 무영향, 지연."""
from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import *  # noqa: E402,F401,F403
from _lib import FAILS, PLUGIN, PRETOOL, check, clean_env, finish, hook_sh, make_root, tmp_count  # noqa: E402

from mah import root as rootmod  # noqa: E402


def fake_python_dir(base: Path, marker: Path) -> Path:
    """실행되면 표식 파일을 남기고 exit 1 하는 가짜 python3."""
    d = base / "fakebin"
    d.mkdir(exist_ok=True)
    p = d / "python3"
    p.write_text(f"#!/bin/sh\necho ran >> '{marker}'\nexit 1\n", encoding="utf-8")
    p.chmod(0o755)
    return d


def sh_detects(cwd: Path, marker: Path, fake: Path, project_dir: Path | None = None) -> tuple[bool, subprocess.CompletedProcess]:
    """pretool.sh가 루트를 '있을 수 있음'으로 봤는지 = 가짜 python3이 실행됐는지."""
    if marker.exists():
        marker.unlink()
    env = {"PATH": f"{fake}:{os.environ.get('PATH', '')}"}
    if project_dir is not None:
        env["CLAUDE_PROJECT_DIR"] = str(project_dir)
    r = hook_sh("approval", {"cwd": str(cwd)}, cwd, env)
    return marker.exists(), r


def test_detection(tmp: Path) -> None:
    print("R1 루트 탐지 — root.py ↔ pretool.sh 일치")
    marker = tmp / "python-ran"
    fake = fake_python_dir(tmp, marker)
    plain = tmp / "plain" / "sub"
    plain.mkdir(parents=True)
    legacy = tmp / "legacy"
    (legacy / "_shared").mkdir(parents=True)
    (legacy / "_shared" / "backends.json").write_text("{}", encoding="utf-8")
    (legacy / "sub").mkdir()
    v4 = make_root(tmp, "v4 root/한글 폴더 & 'quote' — dash")
    deep = v4 / "a" / "b"
    deep.mkdir(parents=True)
    inner = make_root(v4, "nested/inner")
    inner_sub = inner / "x"
    inner_sub.mkdir()
    broken = make_root(tmp, "broken", "{not json")
    future = make_root(tmp, "future", {"schema": 2})

    cases = [
        ("루트 없음(일반 폴더)", plain, None),
        ("레거시 설치본(_shared/backends.json만) → 루트 아님", legacy / "sub", None),
        ("v4 루트 자체", v4, v4),
        ("v4 루트 하위 깊은 폴더(특수문자 경로)", deep, v4),
        ("중첩: 안쪽 루트가 이긴다", inner_sub, inner),
        ("중첩: 바깥 영역은 바깥 루트", v4 / "nested", v4),
        ("깨진 manifest도 루트(판정은 hook 정책)", broken, broken),
        ("schema 2 manifest도 루트", future, future),
    ]
    for desc, start, expect in cases:
        got = rootmod.find_root(start)
        check(f"root.py: {desc}", got == (expect.resolve() if expect else None), f"{got}")
        detected, r = sh_detects(start, marker, fake)
        check(f"pretool.sh: {desc} (python 실행 {'됨' if expect else '안 됨'})", detected == (expect is not None), f"{r.stdout!r} {r.stderr!r}")
        if expect is None:
            check(f"pretool.sh 루트 없음 → 무출력 exit 0: {desc}", r.returncode == 0 and r.stdout == "" and r.stderr == "")

    # 파일 경로에서 시작 → 부모부터
    f = deep / "file.md"
    f.write_text("x", encoding="utf-8")
    check("파일 경로로 시작 → 부모에서 탐지", rootmod.find_root(f) == v4.resolve())
    # CLAUDE_PROJECT_DIR가 루트면 PWD가 밖이어도 python 실행
    detected, _ = sh_detects(plain, marker, fake, project_dir=v4)
    check("pretool.sh: CLAUDE_PROJECT_DIR가 루트 → PWD 밖이어도 python 실행", detected)
    detected, _ = sh_detects(plain, marker, fake, project_dir=plain)
    check("pretool.sh: CLAUDE_PROJECT_DIR·PWD 둘 다 루트 아님 → python 미실행", not detected)
    # 양성 대조: 가짜 python3이 실제로 표식을 남기는지(검사기 자체가 공허하지 않음)
    subprocess.run([str(fake / "python3")], capture_output=True)
    check("가짜 python3 양성 대조(직접 실행 시 표식 생성)", marker.exists())

    print("R2 resolve_root 우선순위")
    other = make_root(tmp, "other")
    env_backup = os.environ.get("MULTIAGENT_ROOT")
    try:
        os.environ["MULTIAGENT_ROOT"] = str(other)
        check("--root 명시가 환경변수보다 우선", rootmod.resolve_root(str(v4), None, str(plain)) == v4.resolve())
        check("--root가 루트 아니면 None(상위로 올라가지 않음)", rootmod.resolve_root(str(deep)) is None)
        check("MULTIAGENT_ROOT(manifest 있음) > 대상 경로", rootmod.resolve_root(None, str(deep), str(plain)) == other.resolve())
        os.environ["MULTIAGENT_ROOT"] = str(plain)
        check("MULTIAGENT_ROOT가 루트 아니면 무시 → 대상 경로", rootmod.resolve_root(None, str(deep), str(plain)) == v4.resolve())
        check("대상 경로도 루트 밖이면 cwd", rootmod.resolve_root(None, str(plain), str(inner_sub)) == inner.resolve())
        check("전부 밖이면 None", rootmod.resolve_root(None, str(plain), str(plain)) is None)
    finally:
        if env_backup is None:
            os.environ.pop("MULTIAGENT_ROOT", None)
        else:
            os.environ["MULTIAGENT_ROOT"] = env_backup

    print("R3 manifest 상태")
    check("정상 manifest → 문제 없음", rootmod.manifest_problem(v4) is None)
    check("schema 생략 → 1로 간주", rootmod.manifest_problem(make_root(tmp, "noschema", {"flavor": "claude"})) is None)
    check("깨진 JSON → 사유", "손상" in (rootmod.manifest_problem(broken) or ""))
    check("schema 2 → 플러그인 갱신 필요", "갱신 필요" in (rootmod.manifest_problem(future) or ""))
    check("schema 문자열 → 사유", rootmod.manifest_problem(make_root(tmp, "strschema", {"schema": "1"})) is not None)
    check("outer_root: 중첩 안쪽에서 바깥 루트", rootmod.outer_root(inner.resolve()) == v4.resolve())
    check("outer_root: 최상위면 None", rootmod.outer_root(v4.resolve()) is None)


def test_noop_latency(tmp: Path) -> None:
    print("R4 비하네스 무영향: 세 모드 모두 무출력·exit 0·python 미실행")
    marker = tmp / "python-ran2"
    fake = fake_python_dir(tmp, marker)
    plain = tmp / "noop"
    plain.mkdir()
    legacy = tmp / "legacy2"
    (legacy / "_shared").mkdir(parents=True)
    (legacy / "_shared" / "backends.json").write_text("{}", encoding="utf-8")
    env = {"PATH": f"{fake}:{os.environ.get('PATH', '')}"}
    for where in (plain, legacy):
        for mode in ("approval", "taskfile", "session"):
            payload = {"cwd": str(where), "tool_name": "Bash", "tool_input": {"command": "agy -p x"}}
            r = hook_sh(mode, payload, where, env)
            check(f"{where.name}/{mode}: 무출력 exit 0", r.returncode == 0 and r.stdout == "" and r.stderr == "", repr(r.stderr))
            check(f"{where.name}/{mode}: python 미실행", not marker.exists())
    # CLAUDE_PLUGIN_ROOT 없이·stdin 없이·모드 없이도 안전
    r = subprocess.run(["sh", str(PRETOOL)], capture_output=True, text=True, env=clean_env(env), cwd=str(plain), stdin=subprocess.DEVNULL)
    check("인자·stdin·CLAUDE_PLUGIN_ROOT 전부 없음 → exit 0", r.returncode == 0 and r.stdout == "")
    for shell in ("sh", "dash", "bash"):
        if shutil.which(shell) is None:
            continue
        r = subprocess.run([shell, str(PRETOOL), "approval"], input="{}", capture_output=True, text=True, env=clean_env(env), cwd=str(plain))
        check(f"{shell}로 실행해도 무출력 exit 0", r.returncode == 0 and r.stdout == "" and r.stderr == "", repr(r.stderr))

    print("R5 지연: 비하네스 폴더에서 pretool.sh approval 100회 p95 < 30ms")
    e = clean_env()
    e["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN)
    times = []
    for _ in range(100):
        t0 = time.perf_counter()
        subprocess.run(["sh", str(PRETOOL), "approval"], input="{}", capture_output=True, text=True, env=e, cwd=str(plain))
        times.append((time.perf_counter() - t0) * 1000)
    times.sort()
    p95 = times[int(len(times) * 0.95) - 1]
    check(f"p95 {p95:.1f}ms < 30ms (중앙값 {statistics.median(times):.1f}ms)", p95 < 30)


def main() -> int:
    before = tmp_count()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        test_detection(tmp)
        test_noop_latency(tmp)
    check("시스템 임시폴더 잔재 없음", tmp_count() == before)
    return finish()


if __name__ == "__main__":
    sys.exit(main())

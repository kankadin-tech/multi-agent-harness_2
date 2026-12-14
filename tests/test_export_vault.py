#!/usr/bin/env python3
"""D: export_to_vault.sh — 서로 다른 하네스 루트의 같은 task명이 한 노트로 덮이지 않는다,
같은 루트의 재export는 in-place 갱신, vault.config 부재 시 사유 메시지 + 기본값으로 계속.
스크립트는 자기 위치로 루트를 잡으므로 임시 루트 두 개에 복사해 실행한다."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT_REL = Path("_shared/adapters/export_to_vault.sh")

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


def make_root(base: Path, name: str, task: str, body: str, with_config: bool = True) -> Path:
    root = base / name
    (root / SCRIPT_REL).parent.mkdir(parents=True)
    shutil.copy(REPO / SCRIPT_REL, root / SCRIPT_REL)
    if with_config:
        shutil.copy(REPO / "_shared/vault.config", root / "_shared/vault.config")
    t = root / "tasks" / task
    (t / "workers" / "gemini").mkdir(parents=True)
    (t / "task.md").write_text(f"# {task}\n\n## Goal\n\n{body}\n", encoding="utf-8")
    (t / "workers" / "gemini" / "result.md").write_text(f"result from {name}\n", encoding="utf-8")
    return root


def export(root: Path, vault: Path, task: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.pop("KNOT_VAULT", None)
    return subprocess.run(["bash", str(root / SCRIPT_REL), task, "--vault", str(vault)],
                          capture_output=True, text=True, env=env)


def main() -> int:
    before = len(os.listdir(tempfile.gettempdir()))
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        vault = base / "vault"
        notes = vault / "inbox/notes/_misc"
        notes.mkdir(parents=True)
        a = make_root(base, "harnessA", "t1", "goal A")
        b = make_root(base, "harnessB", "t1", "goal B")

        print("D 볼트 export 충돌 방지")
        r = export(a, vault, "t1")
        check("A export exit 0", r.returncode == 0, r.stderr)
        note = notes / "harness_t1.md"
        check("A → harness_t1.md 생성", note.is_file() and "result from harnessA" in note.read_text(encoding="utf-8"))

        r = export(b, vault, "t1")
        check("B export exit 0", r.returncode == 0, r.stderr)
        alt = notes / "harness_harnessB_t1.md"
        check("다른 루트의 같은 task → harness_<rootslug>_<task>.md 로 분리", alt.is_file(), str(sorted(p.name for p in notes.iterdir())))
        check("기존 A 노트는 덮이지 않음", "result from harnessA" in note.read_text(encoding="utf-8"))
        check("B 노트 내용·harness_root", alt.is_file() and "result from harnessB" in alt.read_text(encoding="utf-8")
              and f"harness_root: {b}" in alt.read_text(encoding="utf-8"))

        (a / "tasks/t1/workers/gemini/result.md").write_text("result from harnessA v2\n", encoding="utf-8")
        r = export(a, vault, "t1")
        check("같은 루트 재export → 기존 파일 in-place 갱신", r.returncode == 0 and "harnessA v2" in note.read_text(encoding="utf-8"))
        check("재export로 파일 수 증가 없음(2개)", len([p for p in notes.iterdir() if p.suffix == ".md"]) == 2)
        r = export(b, vault, "t1")
        check("B 재export → 같은 분리 파일 갱신, 수 증가 없음", r.returncode == 0 and len([p for p in notes.iterdir() if p.suffix == ".md"]) == 2)

        print("D vault.config 부재")
        c = make_root(base, "harnessC", "t2", "goal C", with_config=False)
        r = export(c, vault, "t2")
        check("vault.config 없어도 --vault 로 export 진행(exit 0)", r.returncode == 0, r.stderr)
        check("부재 사유 메시지(stderr)", "vault.config 없음" in r.stderr, r.stderr)
        check("노트 생성", (notes / "harness_t2.md").is_file())
    check("시스템 임시폴더 잔재 없음", len(os.listdir(tempfile.gettempdir())) == before)
    print(f"  ({PASSES} pass / {len(FAILS)} fail)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""E: check-invariants.sh 음성 대조 — 검사가 실제로 실패할 수 있는지.
(1) 대상 문서를 지운 사본에서 expect_any/expect_absent 항목이 FAIL 나는지(종전엔 부재가 PASS였다),
(2) 게이트를 `sys.exit(0)`로 바꾼 사본에서 INV15가 FAIL 나는지(키워드 검사 → 행동 검사),
(3) 손대지 않은 사본은 ALL PASS."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
COPY = ("_shared", "_templates", "CLAUDE.md")  # plugins/ 는 제외 → INV12e/f SKIP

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


def make_copy(base: Path, name: str) -> Path:
    root = base / name
    root.mkdir()
    for rel in COPY:
        src = REPO / rel
        if src.is_dir():
            shutil.copytree(src, root / rel)
        else:
            shutil.copy(src, root / rel)
    return root


def run_inv(root: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.pop("MANUAL_DIR", None)
    return subprocess.run(["bash", str(root / "_shared/check-invariants.sh")], capture_output=True, text=True, env=env)


def main() -> int:
    before = len(os.listdir(tempfile.gettempdir()))
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        print("E 불변식 검사 음성 대조")
        clean = make_copy(base, "clean")
        r = run_inv(clean)
        check("손대지 않은 사본 → ALL PASS", r.returncode == 0 and "결과: ALL PASS" in r.stdout, r.stdout[-300:])

        gone = make_copy(base, "gone")
        (gone / "_templates/log.md").unlink()           # INV3 expect_any 대상
        (gone / "_shared/approval-policy.md").unlink()  # INV6 expect_absent 대상
        r = run_inv(gone)
        check("문서 삭제 사본 → exit 1", r.returncode == 1)
        check("expect_any 대상 부재 → INV3 FAIL(파일 없음)", "FAIL INV3" in r.stdout and "파일 없음" in r.stdout)
        check("expect_absent 대상 부재 → INV6 FAIL", "FAIL INV6" in r.stdout)

        rubber = make_copy(base, "rubber")
        (rubber / "_shared/hooks/approval_gate.py").write_text(
            "#!/usr/bin/env python3\n# workers_approved 키워드만 있고 판정은 없음(거수기)\nimport sys\nsys.exit(0)\n", encoding="utf-8")
        r = run_inv(rubber)
        check("게이트를 sys.exit(0)로 바꾼 사본 → INV15 FAIL", "FAIL INV15" in r.stdout and r.returncode == 1, r.stdout[-400:])
        check("거수기 게이트 사본에서도 INV9 등 다른 항목은 PASS", "PASS INV9" in r.stdout)

        rubber2 = make_copy(base, "rubber2")
        (rubber2 / "_shared/hooks/approval_gate.py").write_text(
            "#!/usr/bin/env python3\nimport sys\nsys.exit(9)\n", encoding="utf-8")
        r = run_inv(rubber2)
        check("항상 거부하는 게이트 사본 → INV15 FAIL(승인 task 허용 안 됨)", "FAIL INV15" in r.stdout)
    check("시스템 임시폴더 잔재 없음", len(os.listdir(tempfile.gettempdir())) == before)
    print(f"  ({PASSES} pass / {len(FAILS)} fail)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())

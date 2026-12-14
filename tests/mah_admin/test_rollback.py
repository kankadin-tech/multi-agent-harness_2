#!/usr/bin/env python3
"""B: mah rollback — 단독·동거 이전→되돌리기 후 트리 해시가 이전 전과 동일, 이전 뒤 사용자 변경 보존,
다른 루트 백업 거부, 백업 없음 오류, migrate 중간 실패 원자성(트리 불변 + 비0)."""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import *  # noqa: E402,F401,F403
from _lib import check, diff_trees, finish, legacy_fixture, mah, read, tmp_count, tree_hash, use_backup_dir  # noqa: E402


def backups(bdir: Path) -> list[Path]:
    return sorted(p for p in bdir.iterdir() if (p / "backup.json").is_file()) if bdir.is_dir() else []


def test_roundtrip(tmp: Path, bdir: Path) -> None:
    print("B1 단독(a)·동거(d) 이전 → rollback → 트리 해시 이전 전과 동일")
    for v in ("a", "d"):
        root = legacy_fixture(tmp, v)
        before = tree_hash(root)
        r = mah(["migrate", "--target", str(root), "--execute"], tmp)
        check(f"({v}) migrate exit 0", r.returncode == 0, r.stdout + r.stderr)
        mid = tree_hash(root)
        r = mah(["rollback", "--target", str(root)], tmp)
        check(f"({v}) rollback dry-run: 목록 출력 + 트리 불변", r.returncode == 0 and "dry-run" in r.stdout and "되돌림" in r.stdout
              and tree_hash(root) == mid, r.stdout + r.stderr)
        r = mah(["rollback", "--target", str(root), "--execute"], tmp)
        check(f"({v}) rollback --execute exit 0", r.returncode == 0, r.stdout + r.stderr)
        after = tree_hash(root)
        check(f"({v}) 트리 해시 = 이전 전", after == before, diff_trees(before, after))
        check(f"({v}) _local/legacy/·.harness/ 제거됨", not (root / "_local" / "legacy").exists() and not (root / ".harness").exists())
        check(f"({v}) 백업 폴더는 남아 있음", len(backups(bdir)) >= 1)
        r = mah(["migrate", "--target", str(root)], tmp)
        check(f"({v}) 되돌린 뒤 다시 레거시로 인식(dry-run 가능)", r.returncode == 0 and "조치:" in r.stdout, r.stderr)


def test_preserve(tmp: Path, bdir: Path) -> None:
    print("B2 이전 뒤 사용자 변경(tasks 새 파일·learnings·override) 보존")
    root = legacy_fixture(tmp, "b")
    before = tree_hash(root)
    r = mah(["migrate", "--target", str(root), "--execute"], tmp)
    check("migrate exit 0", r.returncode == 0, r.stderr)
    newtask = root / "tasks" / "20260102-after"
    newtask.mkdir()
    (newtask / "task.md").write_text("# after\n", encoding="utf-8")
    with (root / "_local" / "learnings.md").open("a", encoding="utf-8") as f:
        f.write("\n## [2026-01-02] [after] 이전 뒤 적은 교훈\n")
    ov = root / "_local" / "backends.override.json"
    ov.write_text(json.dumps({"workers": {"codex-astra": {"model": "x", "call_type": "cli", "cli": {"command": "codex", "args_template": []}}},
                              "policy": {"budget": {"default_max_worker_calls": 9}}}) + "\n", encoding="utf-8")
    r = mah(["rollback", "--target", str(root), "--execute"], tmp)
    check("rollback exit 0 + 보존 보고", r.returncode == 0 and "보존" in r.stdout and "learnings.md" in r.stdout and "override" in r.stdout, r.stdout + r.stderr)
    after = tree_hash(root)
    kept = {"tasks/20260102-after/task.md", "_local/learnings.md", "_local/backends.override.json"}
    check("보존 3건 외 트리 = 이전 전", {k: v for k, v in after.items() if k not in kept} == before, diff_trees(before, after))
    check("새 task·수정된 learnings·override 보존", all(k in after for k in kept) and "이전 뒤 적은 교훈" in read(root / "_local" / "learnings.md")
          and json.loads(read(ov))["policy"]["budget"]["default_max_worker_calls"] == 9)
    check("CLAUDE.md 는 원본으로 복원(마커 블록·손글씨 포함)", after["CLAUDE.md"] == before["CLAUDE.md"])


def test_refusals(tmp: Path, bdir: Path) -> None:
    print("B3 다른 루트의 백업 거부 · 백업 없음 · 미완료 백업 거부")
    a = legacy_fixture(tmp, "a", "ref-a")
    b = legacy_fixture(tmp, "a", "ref-b")
    r = mah(["migrate", "--target", str(a), "--execute"], tmp)
    bk = [p for p in backups(bdir) if json.loads(read(p / "backup.json"))["root"] == str(a.resolve())]
    check("a 이전·백업 1개", r.returncode == 0 and len(bk) == 1)
    hb = tree_hash(b)
    r = mah(["rollback", "--target", str(b), "--backup", str(bk[0]), "--execute"], tmp)
    check("b 에 a 의 백업 지정 → 거부 exit 1 + 무변경", r.returncode == 1 and "원 루트" in r.stderr and tree_hash(b) == hb, r.stderr)
    r = mah(["rollback", "--target", str(b), "--execute"], tmp)
    check("백업 없는 루트 → 오류", r.returncode == 1 and "백업이 없습니다" in r.stderr, r.stderr)
    r = mah(["rollback", "--target", str(b), "--backup", str(tmp / "nope"), "--execute"], tmp)
    check("존재하지 않는 --backup → 오류", r.returncode == 1, r.stderr)
    meta = json.loads(read(bk[0] / "backup.json"))
    meta["status"] = "aborted"
    (bk[0] / "backup.json").write_text(json.dumps(meta), encoding="utf-8")
    r = mah(["rollback", "--target", str(a), "--execute"], tmp)
    check("aborted 백업은 후보에서 제외 → 백업 없음", r.returncode == 1 and "백업이 없습니다" in r.stderr, r.stderr)


def test_atomic(tmp: Path, bdir: Path) -> None:
    print("B4 migrate 중간 실패 → 이미 한 조치 되돌림, 트리 불변, 비0")
    root = legacy_fixture(tmp, "a", "atomic")
    ro = root / "_local" / "legacy" / ".claude"
    ro.mkdir(parents=True)
    os.chmod(ro, stat.S_IRUSR | stat.S_IXUSR)  # agents/ 를 만들 수 없게 → .claude/agents 이동 단계(3번째 조치)에서 실패
    before = tree_hash(root)
    try:
        r = mah(["migrate", "--target", str(root), "--execute"], tmp)
        check("중간 실패 → 비0 + 되돌림 메시지", r.returncode == 1 and "되돌립니다" in r.stderr and "되돌림 완료" in r.stderr, r.stdout + r.stderr)
        check("트리 해시 = 이전 전(부분 이전 없음)", tree_hash(root) == before, diff_trees(before, tree_hash(root)))
        check("CLAUDE.md 원복·manifest 없음·_shared 제자리", read(root / "CLAUDE.md").startswith("# MultiAgent") and not (root / ".harness").exists()
              and (root / "_shared" / "backends.json").is_file())
        bk = [p for p in backups(bdir) if json.loads(read(p / "backup.json"))["root"] == str(root.resolve())]
        check("백업은 status aborted 로 남음", len(bk) == 1 and json.loads(read(bk[0] / "backup.json"))["status"] == "aborted")
    finally:
        os.chmod(ro, stat.S_IRWXU)
    ro.rmdir()
    (root / "_local" / "legacy").rmdir()
    r = mah(["migrate", "--target", str(root), "--execute"], tmp)
    check("장애 제거 후 재실행 성공(양성 대조)", r.returncode == 0 and (root / ".harness" / "manifest.json").is_file(), r.stderr)


def main() -> int:
    before = tmp_count()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        bdir = use_backup_dir(tmp)
        test_roundtrip(tmp, bdir)
        test_preserve(tmp, bdir)
        test_refusals(tmp, bdir)
        test_atomic(tmp, bdir)
        check("가짜 HOME 비어 있음(실제 홈 미사용)", not any((tmp / "home").iterdir()))
    check("시스템 임시폴더 잔재 없음", tmp_count() == before)
    return finish()


if __name__ == "__main__":
    sys.exit(main())

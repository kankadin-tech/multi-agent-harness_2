#!/usr/bin/env python3
"""I: mah init — 생성물·멱등·CLAUDE.md 보존/교체/손상·레거시 거부·중첩 거부와 --allow-nested·dry-run 무변경."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import *  # noqa: E402,F401,F403
from _lib import BLOCK, check, diff_trees, finish, legacy_fixture, mah, manifest_of, read, tmp_count, tree_hash, use_backup_dir  # noqa: E402

from mah import install  # noqa: E402


def test_fresh(tmp: Path) -> None:
    print("I1 빈 폴더 설치·멱등")
    d = tmp / "fresh"
    d.mkdir()
    r = mah(["init", "--target", str(d)], tmp)
    check("init exit 0", r.returncode == 0, r.stdout + r.stderr)
    check("tasks/·_local 3종·manifest 생성", (d / "tasks").is_dir() and all((d / rel).is_file() for rel in install.SCAFFOLD)
          and (d / ".harness" / "manifest.json").is_file())
    check("CLAUDE.md = 관리 블록 전문", read(d / "CLAUDE.md") == read(BLOCK))
    check("override={} · learnings 1줄 · vault.config 주석만",
          read(d / "_local" / "backends.override.json") == "{}\n" and read(d / "_local" / "learnings.md").count("\n") == 1
          and all(l.startswith("#") for l in read(d / "_local" / "vault.config").splitlines()))
    m = manifest_of(d)
    check("manifest 필드", m["schema"] == 1 and m["flavor"] == "claude" and m["config_base"] == "plugin" and m["cotenant"] is False
          and m["nested"] is False and m["plugin_version"] == "4.0.0" and "installed_at" in m, str(m))
    h1 = tree_hash(d)
    r = mah(["init", "--target", str(d)], tmp)
    check("2회차: exit 0 + '변경 없음'", r.returncode == 0 and "변경 없음" in r.stdout, r.stdout + r.stderr)
    check("2회차 트리 해시 동일", tree_hash(d) == h1, diff_trees(h1, tree_hash(d)))
    (d / "_local" / "learnings.md").write_text("# 내가 바꾼 교훈\n- x\n", encoding="utf-8")
    r = mah(["init", "--target", str(d)], tmp)
    check("기존 파일은 덮어쓰지 않음", read(d / "_local" / "learnings.md") == "# 내가 바꾼 교훈\n- x\n")
    r = mah(["doctor", "--target", str(d)], tmp)
    check("설치 직후 doctor FAIL 0", r.returncode == 0 and "FAIL 0" in r.stdout, r.stdout + r.stderr)
    r = mah(["init", "--target", str(d), "--bogus"], tmp)
    check("알 수 없는 인자 → exit 2", r.returncode == 2)


def test_claude_md(tmp: Path) -> None:
    print("I2 기존 CLAUDE.md 바이트 보존+덧붙임 · 블록 교체 · 손상 마커 오류")
    d = tmp / "withclaude"
    d.mkdir()
    orig = "# 내 프로젝트\n\n규칙 A\n규칙 B"  # 끝 개행 없음
    (d / "CLAUDE.md").write_text(orig, encoding="utf-8")
    r = mah(["init", "--target", str(d)], tmp)
    text = read(d / "CLAUDE.md")
    check("기존 내용이 접두로 바이트 보존 + 블록이 끝에", r.returncode == 0 and text.startswith(orig) and text.endswith(read(BLOCK)), text)
    check("원문과 블록 사이 빈 줄 1개", text == orig + "\n\n" + read(BLOCK))
    # 블록 변조 → 재실행이 구간만 정본으로 교체
    stale = text.replace("**항상**", "**항상(변조)**")
    (d / "CLAUDE.md").write_text(stale + "\n## 블록 뒤에 덧붙인 내용\n", encoding="utf-8")
    r = mah(["init", "--target", str(d)], tmp)
    text = read(d / "CLAUDE.md")
    check("변조된 블록 → 정본으로 교체, 앞뒤 내용 보존", r.returncode == 0 and text == orig + "\n\n" + read(BLOCK) + "\n## 블록 뒤에 덧붙인 내용\n", text)
    # 손상: end 마커 삭제
    broken = text.replace("<!-- mah:end -->", "")
    (d / "CLAUDE.md").write_text(broken, encoding="utf-8")
    h = tree_hash(d)
    r = mah(["init", "--target", str(d)], tmp)
    check("end 마커 없음 → 오류 exit 1 + 무변경", r.returncode == 1 and "손상" in r.stderr and tree_hash(d) == h, r.stderr)
    (d / "CLAUDE.md").write_text("<!-- mah:end -->\n본문\n", encoding="utf-8")
    r = mah(["init", "--target", str(d)], tmp)
    check("start 마커 없음 → 오류", r.returncode == 1 and "손상" in r.stderr, r.stderr)
    (d / "CLAUDE.md").write_text(read(BLOCK) + "\n" + read(BLOCK), encoding="utf-8")
    r = mah(["init", "--target", str(d)], tmp)
    check("start 마커 2개 → 오류", r.returncode == 1 and "손상" in r.stderr, r.stderr)


def test_refusals(tmp: Path) -> None:
    print("I3 레거시 대상 거부 · 중첩 거부/--allow-nested · dry-run 무변경")
    leg = legacy_fixture(tmp, "a")
    h = tree_hash(leg)
    r = mah(["init", "--target", str(leg)], tmp)
    check("레거시 설치본 → 거부 + mah migrate 안내 + 무변경", r.returncode == 1 and "mah migrate" in r.stderr and tree_hash(leg) == h, r.stderr)
    # 조상에 v4 루트
    outer = tmp / "outer"
    outer.mkdir()
    mah(["init", "--target", str(outer)], tmp)
    child = outer / "a" / "b"
    child.mkdir(parents=True)
    r = mah(["init", "--target", str(child)], tmp)
    check("조상에 v4 루트 → 거부 + 경로 표시", r.returncode == 1 and str(outer) in r.stderr and not (child / ".harness").exists(), r.stderr)
    r = mah(["init", "--target", str(child), "--allow-nested"], tmp)
    check("--allow-nested → 진행 + manifest nested: true", r.returncode == 0 and manifest_of(child)["nested"] is True, r.stdout + r.stderr)
    # 후손에 레거시(깊이 3) / tasks·node_modules 안은 무시
    top = tmp / "top"
    legacy_fixture(top / "x" / "y", "a", "deep-legacy")
    r = mah(["init", "--target", str(top)], tmp)
    check("후손(깊이 3)에 레거시 → 거부 + 경로", r.returncode == 1 and "deep-legacy" in r.stderr, r.stderr)
    top2 = tmp / "top2"
    legacy_fixture(top2 / "tasks", "a", "in-tasks")
    legacy_fixture(top2 / "node_modules", "a", "in-nm")
    r = mah(["init", "--target", str(top2)], tmp)
    check("tasks/·node_modules 안의 설치본은 중첩으로 세지 않음 → 진행", r.returncode == 0 and manifest_of(top2)["nested"] is False, r.stderr)
    top3 = tmp / "top3"
    legacy_fixture(top3 / "a" / "b" / "c" / "d" / "e", "a", "too-deep")
    r = mah(["init", "--target", str(top3)], tmp)
    check("깊이 5 후손은 보지 않음(깊이 4까지) → 진행", r.returncode == 0, r.stderr)
    # dry-run
    dd = tmp / "dry"
    dd.mkdir()
    (dd / "CLAUDE.md").write_text("x\n", encoding="utf-8")
    h = tree_hash(dd)
    r = mah(["init", "--target", str(dd), "--dry-run"], tmp)
    check("--dry-run: 목록만, 트리 불변", r.returncode == 0 and "만듦" in r.stdout and "manifest.json" in r.stdout and tree_hash(dd) == h, r.stdout)


def main() -> int:
    before = tmp_count()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        use_backup_dir(tmp)
        test_fresh(tmp)
        test_claude_md(tmp)
        test_refusals(tmp)
        check("홈(~/.claude/multi-agent-harness)에 쓰지 않음: 가짜 HOME 비어 있음", not any((tmp / "home").iterdir()))
    check("시스템 임시폴더 잔재 없음", tmp_count() == before)
    return finish()


if __name__ == "__main__":
    sys.exit(main())

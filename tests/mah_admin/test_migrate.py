#!/usr/bin/env python3
"""M: mah migrate — dry-run 불변, 단독(삭제 0·설정 이월·learnings/vault 병합·.mcp.json), 동거(_shared 불변·audit 정책·
무관 hook 보존), 깨진 settings, 중첩 경고, 특수문자 경로, 이전 후 doctor·게이트 실판정."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import *  # noqa: E402,F401,F403
from _lib import (BLOCK, HAND_TEXT, KNOT_BLOCK, OTHER_HOOK, PERMISSIONS, approval_hook, check, content_set, diff_trees, finish,  # noqa: E402
                  is_deny, legacy_fixture, mah, manifest_of, read, tmp_count, tree_hash, use_backup_dir)

LEGACY = Path("_local/legacy")


def backups(bdir: Path) -> list[Path]:
    return sorted(p for p in bdir.iterdir() if (p / "backup.json").is_file()) if bdir.is_dir() else []


def test_dry_run(tmp: Path) -> None:
    print("M1 dry-run — 트리 해시 불변, 조치 표 출력")
    for v in ("a", "c"):
        root = legacy_fixture(tmp, v, f"dry-{v}")
        h = tree_hash(root)
        r = mah(["migrate", "--target", str(root)], tmp)
        check(f"({v}) dry-run exit 0 + 조치 표 + 트리 불변", r.returncode == 0 and "조치:" in r.stdout and "dry-run" in r.stdout
              and tree_hash(root) == h, r.stdout + r.stderr)
        check(f"({v}) 동거 표시", ("동거: 예" in r.stdout) == (v == "c"), r.stdout)
    r = mah(["migrate", "--target", str(tmp)], tmp)
    check("레거시도 v4도 아닌 폴더 → exit 1", r.returncode == 1 and "레거시 설치본이 아닙니다" in r.stderr, r.stderr)


def test_standalone(tmp: Path, bdir: Path) -> None:
    print("M2 단독 루트(a) — 삭제 0·바이트 동일 보존·doctor PASS·게이트 실판정")
    root = legacy_fixture(tmp, "a")
    before = tree_hash(root)
    tasks_before = tree_hash(root / "tasks")
    r = mah(["migrate", "--target", str(root), "--execute"], tmp)
    check("migrate --execute exit 0", r.returncode == 0, r.stdout + r.stderr)
    after = tree_hash(root)
    check("tasks/ 해시 불변", tree_hash(root / "tasks") == tasks_before)
    bk = backups(bdir)
    check("백업 폴더 1개 + backup.json(status complete, root 일치)", len(bk) == 1 and json.loads(read(bk[0] / "backup.json"))["status"] == "complete"
          and json.loads(read(bk[0] / "backup.json"))["root"] == str(root.resolve()), str(bk))
    missing = content_set(before) - content_set(after) - content_set(tree_hash(bk[0]))
    check("이전 전 모든 파일 내용이 이전 후 루트 또는 백업에 존재(삭제 0)", not missing, str(missing)[:300])
    for rel in ("_shared/backends.json", "_shared/hooks/approval_gate.py", "_templates/task.md", ".claude/agents/claude-main.md",
                ".mcp.json", "CLAUDE.md", "README.md", "CHANGELOG.md", "KNOWN_ISSUES.md", "NOTICE", "LICENSE",
                "assets/brand/harness-multiagent-banner.png", ".claude/settings.json"):
        check(f"legacy에 바이트 동일: {rel}", after.get(f"{LEGACY}/{rel}") == before.get(rel) and (rel == "CLAUDE.md" or rel not in after), rel)
    check("_shared/·_templates/ 가 루트에 없음(이동)", not (root / "_shared").exists() and not (root / "_templates").exists())
    check(".gitignore·tasks/.gitkeep·_local/.gitkeep 은 그대로", all(after.get(x) == before.get(x) for x in (".gitignore", "tasks/.gitkeep", "_local/.gitkeep")))
    check("새 CLAUDE.md = 관리 블록만(마커 블록 없던 원본)", read(root / "CLAUDE.md") == read(BLOCK))
    m = manifest_of(root)
    check("manifest: plugin·cotenant False·migrated_from=CHANGELOG 버전", m["config_base"] == "plugin" and m["cotenant"] is False
          and m["nested"] is False and m["migrated_from"] == "1.9.0", str(m))
    lrn = read(root / "_local" / "learnings.md")
    check("learnings 병합: 스캐폴드 헤더 + 이전 머리말 + 레거시 본문", lrn.startswith("# 프로젝트 교훈") and "## 레거시 _shared/learnings.md에서 이전" in lrn
          and "# Shared Learnings" in lrn, lrn[:200])
    check("vault.config: 레거시(주석 전용) 내용으로 이월", read(root / "_local" / "vault.config") == read(bk[0] / "_shared" / "vault.config") if (bk[0] / "_shared" / "vault.config").exists()
          else read(root / "_local" / "vault.config") == read(root / LEGACY / "_shared" / "vault.config"))
    check("override: 커스텀 role 없음 → {}", json.loads(read(root / "_local" / "backends.override.json")) == {})
    check("보고: 기본 role 값 차이 표(gemini model 등) + 손으로 덧붙인 내용 안내",
          "기본 role 값 차이" in r.stdout and "gemini" in r.stdout and "_local/legacy/CLAUDE.md" in r.stdout, r.stdout)
    r = mah(["doctor", "--target", str(root)], tmp)
    check("이전 후 doctor FAIL 0", r.returncode == 0 and "FAIL 0" in r.stdout, r.stdout + r.stderr)
    r = mah(["config", "show", "--root", str(root)], tmp)
    cfg = json.loads(r.stdout)
    check("config show: 플러그인 기본(codex-main cli)", cfg["workers"]["codex-main"]["call_type"] == "cli", r.stdout[:200])
    hr = approval_hook(root, "mah call gemini tasks/20260101-sample/workers/gemini/brief.md")
    check("이전 후 pretool.sh approval 이 이 루트에서 실판정 — 미승인 워커 deny", is_deny(hr, "workers_approved"), hr.stdout + hr.stderr)
    hr = approval_hook(root, "ls -la")
    check("비워커 명령은 무출력(양성 대조)", hr.returncode == 0 and hr.stdout == "", hr.stdout)
    r = mah(["migrate", "--target", str(root), "--execute"], tmp)
    check("재실행 → '이미 이전됨' exit 0 + 백업 추가 없음", r.returncode == 0 and "이미 이전됨" in r.stderr and len(backups(bdir)) == 1, r.stderr)


def test_standalone_custom(tmp: Path, bdir: Path) -> None:
    print("M3 단독 루트(b) — 커스텀 role 이월·기본 role 차이 미이월·마커 블록 보존·.mcp.json 2서버·learnings/vault 이월")
    root = legacy_fixture(tmp, "b")
    orig_claude = read(root / "CLAUDE.md")
    r = mah(["migrate", "--target", str(root), "--execute"], tmp)
    check("exit 0", r.returncode == 0, r.stdout + r.stderr)
    ov = json.loads(read(root / "_local" / "backends.override.json"))
    check("커스텀 role codex-astra 통째로 override.workers 에", ov.get("workers", {}).get("codex-astra", {}).get("model") == "literal-astra", str(ov))
    check("기본 role(gemini) 차이는 이월하지 않음", "gemini" not in ov.get("workers", {}), str(ov))
    check("보고에 gemini timeout 차이 1234", "timeout" in r.stdout and "1234" in r.stdout, r.stdout)
    cl = read(root / "CLAUDE.md")
    check("새 CLAUDE.md = 관리 블록 + knot 마커 블록, 손으로 쓴 본문 없음", cl == read(BLOCK) + "\n" + KNOT_BLOCK and HAND_TEXT not in cl, cl)
    check("원본 CLAUDE.md 는 _local/legacy/ 에 바이트 동일", read(root / LEGACY / "CLAUDE.md") == orig_claude)
    check("CLAUDE.local.md 불변", read(root / "CLAUDE.local.md") == "# 로컬 규약\n건드리지 말 것\n")
    check(".mcp.json(서버 2개) 그대로 + 보고", (root / ".mcp.json").is_file() and "codex 외 서버" in r.stdout, r.stdout)
    check("_local/preflight.sh 보존", read(root / "_local" / "preflight.sh") == "#!/bin/sh\necho preflight\n")
    lrn = read(root / "_local" / "learnings.md")
    check("learnings 에 레거시 교훈 줄 이월", "레거시 교훈 한 줄" in lrn and "## 레거시 _shared/learnings.md에서 이전" in lrn)
    check("vault.config = 레거시 값", read(root / "_local" / "vault.config") == "vault=~/vaults/test-vault\ndomain=testdom\n")
    r = mah(["config", "show", "--root", str(root)], tmp)
    cfg = json.loads(r.stdout)
    check("유효 설정에 codex-astra 포함 + gemini timeout 은 플러그인 기본", "codex-astra" in cfg["workers"] and cfg["workers"]["gemini"]["timeout"] == 900)
    r = mah(["doctor", "--target", str(root)], tmp)
    check("doctor FAIL 0", r.returncode == 0, r.stdout)
    # 기존 _local/vault.config 가 스캐폴드가 아니면 대체하지 않는다
    root2 = legacy_fixture(tmp, "b", "legacy-b2")
    (root2 / "_local" / "vault.config").write_text("vault=/mine\n", encoding="utf-8")
    r = mah(["migrate", "--target", str(root2), "--execute"], tmp)
    check("기존 _local/vault.config(비스캐폴드)는 보존", r.returncode == 0 and read(root2 / "_local" / "vault.config") == "vault=/mine\n")


def test_cotenant(tmp: Path, bdir: Path) -> None:
    print("M4 동거 루트(c·d) — _shared 등 바이트 불변·config_base shared·audit 정책·무관 hook 보존")
    root = legacy_fixture(tmp, "c")
    keep = {rel: h for rel, h in tree_hash(root).items() if rel.split("/")[0] in ("_shared", "_templates", "AGENTS.md", ".codex", ".mcp.json")}
    r = mah(["migrate", "--target", str(root), "--execute"], tmp)
    check("(c) exit 0", r.returncode == 0, r.stdout + r.stderr)
    after = tree_hash(root)
    check("(c) _shared/·_templates/·AGENTS.md·.codex/·.mcp.json 트리 해시 불변", all(after.get(k) == v for k, v in keep.items())
          and len([k for k in after if k.startswith("_shared/")]) == len([k for k in keep if k.startswith("_shared/")]), diff_trees(keep, after))
    m = manifest_of(root)
    check("(c) manifest config_base shared · cotenant true", m["config_base"] == "shared" and m["cotenant"] is True, str(m))
    r = mah(["config", "show", "--root", str(root)], tmp)
    cfg = json.loads(r.stdout)
    check("(c) config show 가 _shared/backends.json 기준(codex-main mcp)", cfg["workers"]["codex-main"]["call_type"] == "mcp", r.stdout[:200])
    check("(c) settings.json(주석 키만 남음) → legacy 로 이동", not (root / ".claude" / "settings.json").exists()
          and (root / LEGACY / ".claude" / "settings.json").is_file())
    check("(c) agents/claude-main.md → legacy", (root / LEGACY / ".claude" / "agents" / "claude-main.md").is_file())
    check("(c) README 등 루트 파일은 동거라 그대로", (root / "README.md").is_file() and (root / "CHANGELOG.md").is_file())
    check("(c) audit 정책 없음(approval_gate 만)", json.loads(read(root / "_local" / "backends.override.json")) == {})
    r = mah(["doctor", "--target", str(root)], tmp)
    check("(c) doctor FAIL 0", r.returncode == 0 and "FAIL 0" in r.stdout, r.stdout)

    root = legacy_fixture(tmp, "d")
    r = mah(["migrate", "--target", str(root), "--execute"], tmp)
    check("(d) exit 0", r.returncode == 0, r.stdout + r.stderr)
    ov = json.loads(read(root / "_local" / "backends.override.json"))
    check("(d) audit_gate 배선 → override 에 audit_roles", ov == {"policy": {"completion": {"audit_roles": ["codex-critic", "codex-main"]}}}, str(ov))
    check("(d) 보고에 audit 명시", "audit_roles" in r.stdout, r.stdout)
    s = json.loads(read(root / ".claude" / "settings.json"))
    post = ((s.get("hooks") or {}).get("PostToolUse") or [{}])[0]
    check("(d) 게이트 핸들러만 제거: PreToolUse 사라짐, PostToolUse·permissions 보존",
          "PreToolUse" not in (s.get("hooks") or {}) and post == OTHER_HOOK
          and s.get("permissions") == PERMISSIONS and s.get("_comment"), json.dumps(s, ensure_ascii=False))
    r = mah(["doctor", "--target", str(root)], tmp)
    check("(d) doctor FAIL 0 (레거시 배선 잔재 없음)", r.returncode == 0 and "게이트 핸들러 없음" in r.stdout, r.stdout)


def test_edge(tmp: Path, bdir: Path) -> None:
    print("M5 깨진 settings.json(g) · 중첩(e) · 특수문자 경로(f) · 목적지 충돌 거부")
    root = legacy_fixture(tmp, "g")
    broken = read(root / ".claude" / "settings.json")
    r = mah(["migrate", "--target", str(root), "--execute"], tmp)
    check("(g) 이전은 완료, settings.json 은 건드리지 않고 보고", r.returncode == 0 and read(root / ".claude" / "settings.json") == broken
          and "JSON 파싱 실패" in r.stdout, r.stdout + r.stderr)
    r = mah(["doctor", "--target", str(root)], tmp)
    check("(g) doctor: settings 파싱 실패는 WARN(FAIL 아님)", r.returncode == 0 and "WARN 레거시 배선" in r.stdout, r.stdout)

    root = legacy_fixture(tmp, "e")
    inner_before = tree_hash(root / "sub" / "inner")
    r = mah(["migrate", "--target", str(root), "--execute"], tmp)
    check("(e) 후손에 레거시 → 거부하지 않고 nested: true + 경고", r.returncode == 0 and manifest_of(root)["nested"] is True and "경고" in r.stdout
          and "inner" in r.stdout, r.stdout + r.stderr)
    check("(e) 안쪽 레거시는 불변", tree_hash(root / "sub" / "inner") == inner_before)
    r = mah(["migrate", "--target", str(root / "sub" / "inner"), "--execute"], tmp)
    check("(e) 안쪽 이전도 가능(조상 v4 → nested)", r.returncode == 0 and manifest_of(root / "sub" / "inner")["nested"] is True, r.stdout + r.stderr)

    root = legacy_fixture(tmp, "f")
    before = tree_hash(root)
    r = mah(["migrate", "--target", str(root), "--execute"], tmp)
    check("(f) 공백·한글·&·'·— 경로 이전 성공", r.returncode == 0 and manifest_of(root)["config_base"] == "plugin", r.stdout + r.stderr)
    bk = [b for b in backups(bdir) if json.loads(read(b / "backup.json"))["root"] == str(root.resolve())]
    check("(f) 백업 폴더 슬러그 생성 + 원 경로 기록", len(bk) == 1 and " " not in bk[0].name, str(bk))
    missing = content_set(before) - content_set(tree_hash(root)) - content_set(tree_hash(bk[0]))
    check("(f) 삭제 0", not missing, str(missing)[:200])
    hr = approval_hook(root, "mah call gemini tasks/20260101-sample/workers/gemini/brief.md", root / "tasks" / "20260101-sample")
    check("(f) 특수문자 루트에서 게이트 실판정", is_deny(hr, "workers_approved"), hr.stdout + hr.stderr)

    root = legacy_fixture(tmp, "a", "collide")
    (root / "_local" / "legacy" / "_shared").mkdir(parents=True)
    h = tree_hash(root)
    r = mah(["migrate", "--target", str(root), "--execute"], tmp)
    check("목적지(_local/legacy/_shared) 선존재 → 거부 exit 1 + 무변경", r.returncode == 1 and "거부" in r.stdout and tree_hash(root) == h, r.stdout)


def main() -> int:
    before = tmp_count()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        bdir = use_backup_dir(tmp)
        test_dry_run(tmp)
        test_standalone(tmp, bdir)
        test_standalone_custom(tmp, bdir)
        test_cotenant(tmp, bdir)
        test_edge(tmp, bdir)
        check("백업은 MAH_BACKUP_DIR 아래에만, 가짜 HOME 비어 있음", bdir.is_dir() and not any((tmp / "home").iterdir()))
    check("시스템 임시폴더 잔재 없음", tmp_count() == before)
    return finish()


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""C: 완료 게이트(task.md done 전이)·log.md append-only — hook.py taskfile 경로."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import *  # noqa: E402,F401,F403
from _lib import check, finish, is_deny, is_silent, make_root, make_task, taskfile, tmp_count  # noqa: E402

PENDING = "# t\n\n## 메타\n\n```yaml\nstatus: pending\n# done             완료 — 주석 속 done은 상태가 아니다\nmax_worker_calls: 6\n```\n\n## Goal\n\nx\n"
DONE = PENDING.replace("status: pending", "status: done")


def write(path: Path, content: str) -> dict:
    return {"tool_name": "Write", "tool_input": {"file_path": str(path), "content": content}}


def edit(path: Path, old: str, new: str, replace_all: bool = False) -> dict:
    return {"tool_name": "Edit", "tool_input": {"file_path": str(path), "old_string": old, "new_string": new, "replace_all": replace_all}}


def multi(path: Path, edits) -> dict:
    return {"tool_name": "MultiEdit", "tool_input": {"file_path": str(path), "edits": edits}}


def test_task_md(tmp: Path) -> None:
    print("C1 task.md: done 전이에는 [VERIFICATION] 증거가 필요하다")
    root = make_root(tmp, "c1 폴더")
    t = make_task(root, "t1", PENDING)
    tm = t / "task.md"
    r = taskfile(root, write(tm, DONE))
    check("Write 전체 교체 pending→done, 증거 없음 → 거부", is_deny(r, "VERIFICATION"), r.stdout)
    r = taskfile(root, edit(tm, "pending", "done"))
    check("Edit 부분 치환 pending→done(new_string에 'status:' 없음) → 거부", is_deny(r, "VERIFICATION"), r.stdout)
    r = taskfile(root, edit(tm, "pending", "done", replace_all=True))
    check("Edit replace_all → 거부", is_deny(r, "VERIFICATION"), r.stdout)
    r = taskfile(root, multi(tm, [{"old_string": "status: pending", "new_string": "status: in_progress"},
                                  {"old_string": "in_progress", "new_string": "done"}]))
    check("MultiEdit 순차 적용 결과가 done → 거부", is_deny(r, "VERIFICATION"), r.stdout)
    r = taskfile(root, edit(tm, "status: pending", "status: in_progress"))
    check("pending→in_progress 전이는 통과", is_silent(r), r.stdout)
    r = taskfile(root, edit(tm, "없는 문자열", "done"))
    check("old_string이 파일에 없음(도구가 실패할 입력) → 무판정", is_silent(r), r.stdout)
    r = taskfile(root, {"tool_name": "MultiEdit", "tool_input": {"file_path": str(tm), "edits": "weird"}})
    check("MultiEdit 알 수 없는 형태 → 보수적으로 거부(판정 불능 통과 금지)", is_deny(r, "계산할 수 없는"), r.stdout)
    # 주석 밖 상태 추출: 템플릿 주석 `#   done` 이 상태로 오독되지 않는다(위 PENDING 통과 케이스들이 그 증거)
    (t / "log.md").write_text("# Log\n<!-- [2026-01-01 00:00] [VERIFICATION] 주석 안 -->\n```\n[2026-01-01 00:00] [VERIFICATION] 펜스 안\n```\n[2026-01-01 00:01] [DECISION] 본문 속 [VERIFICATION] 언급\n", encoding="utf-8")
    r = taskfile(root, write(tm, DONE))
    check("주석·펜스·본문 언급의 [VERIFICATION]은 증거가 아님 → 거부", is_deny(r, "VERIFICATION"), r.stdout)
    with (t / "log.md").open("a", encoding="utf-8") as f:
        f.write("[2026-01-01 00:02] [VERIFICATION] 검증 완료\n")
    r = taskfile(root, write(tm, DONE))
    check("줄머리 [VERIFICATION] 있음 → 통과", is_silent(r), r.stdout)
    r = taskfile(root, edit(tm, "pending", "done"))
    check("증거 있을 때 부분 치환도 통과", is_silent(r), r.stdout)
    tm.write_text(DONE, encoding="utf-8")
    (t / "log.md").write_text("# Log\n", encoding="utf-8")
    r = taskfile(root, write(tm, DONE + "\n추가 메모\n"))
    check("done→done 재저장(전이 아님)은 증거 없어도 통과", is_silent(r), r.stdout)
    r = taskfile(root, edit(tm, "done", "pending"))
    check("done→pending 되돌림은 통과", is_silent(r), r.stdout)
    # 새 task.md 생성(기존 없음)을 바로 done으로 → 전이로 본다
    t2 = root / "tasks" / "t2"
    t2.mkdir(parents=True)
    r = taskfile(root, write(t2 / "task.md", DONE))
    check("새 task.md를 done으로 생성 → 거부(증거 없음)", is_deny(r, "VERIFICATION"), r.stdout)
    # 상태는 상태 줄에서만 읽는다 — 본문·주석 속 'status: done' 문자열은 전이가 아니고, 따옴표 상태값은 전이다
    tm.write_text(PENDING, encoding="utf-8")
    r = taskfile(root, write(tm, PENDING + "\n## Done 기준\n- 마지막에 `status: done`으로 갱신 # status: done\n"))
    check("본문·주석 속 'status: done' 문자열은 전이가 아님 → 통과", is_silent(r), r.stdout)
    r = taskfile(root, write(tm, PENDING.replace("status: pending", 'status: "done"')))
    check("따옴표 상태값 status: \"done\" 도 전이로 본다 → 거부", is_deny(r, "VERIFICATION"), r.stdout)
    r = taskfile(root, write(root / "notes" / "task.md", DONE))
    check("tasks/ 밖 task.md → 무판정", is_silent(r))
    r = taskfile(root, write(t / "sources" / "task.md", DONE))
    check("tasks/<task>/sources/task.md(하위 폴더) → 무판정", is_silent(r))
    r = taskfile(root, write(t / "context.md", "status: done"))
    check("task.md·log.md 외 파일 → 무판정", is_silent(r))
    r = taskfile(root, {"tool_name": "Write", "tool_input": {"file_path": "tasks/t1/task.md", "content": PENDING.replace("pending", "done")}, "cwd": str(root)})
    tm.write_text(PENDING, encoding="utf-8")
    r = taskfile(root, {"tool_name": "Write", "tool_input": {"file_path": "tasks/t1/task.md", "content": DONE}, "cwd": str(root)})
    check("상대 file_path(cwd 기준)도 판정 → 거부", is_deny(r, "VERIFICATION"), r.stdout)
    r = taskfile(root, write(tm, DONE), env={"MULTIAGENT_SKIP_APPROVAL_GATE": "1"})
    check("MULTIAGENT_SKIP_APPROVAL_GATE=1 → 통과 + 경고", is_silent(r) and "경고" in r.stderr, r.stderr)
    r = taskfile(root, write(tm, "status: done\n"), env={"PYTHONIOENCODING": "utf-8"})
    check("require_verification=true(기본)에서 최소 본문도 거부", is_deny(r), r.stdout)


def test_audit_roles(tmp: Path) -> None:
    print("C2 audit_roles 정책과 audit_exempt")
    root = make_root(tmp, "c2")
    (root / "_local").mkdir()
    (root / "_local" / "backends.override.json").write_text(json.dumps(
        {"policy": {"completion": {"audit_roles": ["codex-critic", "codex-main"]}}}), encoding="utf-8")
    t = make_task(root, "t1", PENDING)
    tm = t / "task.md"
    (t / "log.md").write_text("[2026-01-01 00:02] [VERIFICATION] ok\n", encoding="utf-8")
    r = taskfile(root, write(tm, DONE))
    check("audit_roles 설정 + result 없음 → 거부(감사 기록)", is_deny(r, "감사"), r.stdout)
    (t / "workers" / "codex-critic-원고검토").mkdir(parents=True)
    (t / "workers" / "codex-critic-원고검토" / "result.md").write_text("짧음", encoding="utf-8")
    r = taskfile(root, write(tm, DONE))
    check("접미사 폴더의 result가 200바이트 미만(스텁) → 거부", is_deny(r, "스텁"), r.stdout)
    (t / "workers" / "codex-critic-원고검토" / "result-2.md").write_text("감사 결과 " * 60, encoding="utf-8")
    r = taskfile(root, write(tm, DONE))
    check("workers/<role>*/result*.md 200바이트 이상 → 통과", is_silent(r), r.stdout)
    (t / "workers" / "codex-critic-원고검토" / "result-2.md").unlink()
    r = taskfile(root, write(tm, DONE.replace("max_worker_calls: 6", "max_worker_calls: 6\naudit_exempt: 폐기된 작업")))
    check("audit_exempt: <사유> → audit 조건만 면제 → 통과", is_silent(r), r.stdout)
    r = taskfile(root, write(tm, DONE.replace("max_worker_calls: 6", "max_worker_calls: 6\naudit_exempt:")))
    check("사유 없는 audit_exempt는 인정하지 않음 → 거부", is_deny(r, "감사"), r.stdout)
    (t / "log.md").write_text("# no evidence\n", encoding="utf-8")
    r = taskfile(root, write(tm, DONE.replace("max_worker_calls: 6", "max_worker_calls: 6\naudit_exempt: 폐기")))
    check("audit_exempt는 [VERIFICATION] 조건은 면제하지 않음 → 거부", is_deny(r, "VERIFICATION"), r.stdout)
    (root / "_local" / "backends.override.json").write_text(json.dumps(
        {"policy": {"completion": {"require_verification": False, "audit_roles": []}}}), encoding="utf-8")
    r = taskfile(root, write(tm, DONE))
    check("require_verification=false + audit_roles 비움 → 증거 없이 통과", is_silent(r), r.stdout)


def test_log_md(tmp: Path) -> None:
    print("C3 log.md append-only")
    root = make_root(tmp, "c3")
    t = make_task(root, "t1", PENDING)
    log = t / "log.md"
    r = taskfile(root, write(log, "# Log\n[2026-01-01 00:00] [DECISION] 첫 줄\n"))
    check("새 파일 생성 → 통과", is_silent(r), r.stdout)
    log.write_text("# Log\n[2026-01-01 00:00] [DECISION] 첫 줄\n", encoding="utf-8")
    r = taskfile(root, write(log, "# Log\n[2026-01-01 00:00] [DECISION] 첫 줄\n[2026-01-01 00:01] [WORKER_CALL] 둘째\n"))
    check("Write로 끝에 추가 → 통과", is_silent(r), r.stdout)
    r = taskfile(root, write(log, "# Log\n[2026-01-01 00:00] [DECISION] 첫 줄(수정)\n"))
    check("기존 줄 수정 → 거부(append-only)", is_deny(r, "append-only"), r.stdout)
    r = taskfile(root, write(log, "# Log\n"))
    check("기존 줄 삭제 → 거부", is_deny(r, "append-only"), r.stdout)
    r = taskfile(root, edit(log, "[DECISION] 첫 줄\n", "[DECISION] 첫 줄\n[2026-01-01 00:02] [VERIFICATION] ok\n"))
    check("Edit로 마지막 줄 뒤에 추가 → 통과", is_silent(r), r.stdout)
    r = taskfile(root, edit(log, "첫 줄", "첫줄"))
    check("Edit로 기존 줄 변경 → 거부", is_deny(r, "append-only"), r.stdout)
    r = taskfile(root, edit(log, "# Log\n", "# Log\n[2026-01-01 00:00] [X] 끼워넣기\n"))
    check("Edit로 중간 삽입 → 거부", is_deny(r, "append-only"), r.stdout)
    r = taskfile(root, write(log, "# Log\n[2026-01-01 00:00] [DECISION] 첫 줄"))
    check("끝 개행만 다른 재저장(끝 공백 무시) → 통과", is_silent(r), r.stdout)
    r = taskfile(root, write(t / "notes.md", "# anything\n"))
    check("log.md 아닌 파일 → 무판정", is_silent(r))


def main() -> int:
    before = tmp_count()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        test_task_md(tmp)
        test_audit_roles(tmp)
        test_log_md(tmp)
    check("시스템 임시폴더 잔재 없음", tmp_count() == before)
    return finish()


if __name__ == "__main__":
    sys.exit(main())

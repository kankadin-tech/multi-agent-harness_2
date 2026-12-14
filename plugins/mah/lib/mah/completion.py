"""완료·log 판정 — Write/Edit/MultiEdit가 `tasks/<task>/` 아래 파일을 건드릴 때.

- `task.md`: 메타 `status`가 done이 아닌 값에서 `done`으로 **전이**하면 `log.md`에 줄머리
  `[VERIFICATION]`(HTML 주석·코드펜스 밖)이 있어야 한다(`policy.completion.require_verification`).
  `policy.completion.audit_roles`가 비어 있지 않으면 그중 하나 이상의 role에 대해
  `workers/<role>*/result*.md`가 200바이트 이상 있어야 한다. `task.md`에 `audit_exempt: <사유>`가
  있으면 audit_roles 조건만 면제. done→done 재저장은 전이가 아니므로 통과.
- `log.md`: 기존 파일이 있고 적용 후 내용이 기존 내용(끝 공백 무시)으로 시작하지 않으면
  거부("append-only"). 새 파일 생성은 통과.

판정은 항상 **적용 후 내용**으로 한다. Write는 content, Edit는 현재 파일에 old→new를 적용한
결과(`replace_all` 반영)다. 현장의 audit_gate.py는 `new_string`에 `status: done` 문자열이 있을 때만
잡아 부분 치환(`pending`→`done`)을 놓쳤다 — 같은 결함을 만들지 않는다.

적용 후 내용을 계산할 수 없을 때의 정책: Edit/MultiEdit의 old_string이 파일에 없으면 어차피
도구가 실패하므로 무판정. 그러나 **알 수 없는 입력 형태**(MultiEdit의 `edits`가 배열이 아니거나
항목에 old_string/new_string이 없음)는 통과시키지 않고 거부한다 — 판정 불능을 조용히 통과시키면
게이트가 공허해진다. 해소법은 Write 또는 Edit로 바꾸는 것이다.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from mah import config as configmod
from mah import gate

MIN_RESULT_BYTES = 200
SKIP_ENV = gate.SKIP_ENV


class Unapplicable(Exception):
    """적용 후 내용을 계산할 수 없는 입력 형태."""


def _edit_one(current: str, old: str, new: str, replace_all: bool) -> str | None:
    if old not in current:
        return None
    return current.replace(old, new) if replace_all else current.replace(old, new, 1)


def applied_content(tool_name: str, tool_input: dict, path: Path) -> str | None:
    """도구 적용 후 파일 내용. None = 도구가 어차피 실패(old_string 부재) → 무판정."""
    if tool_name == "Write":
        c = tool_input.get("content")
        if not isinstance(c, str):
            raise Unapplicable("Write 입력에 content(문자열)가 없음")
        return c
    current = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    if tool_name == "Edit":
        old, new = tool_input.get("old_string"), tool_input.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str):
            raise Unapplicable("Edit 입력에 old_string/new_string(문자열)이 없음")
        return _edit_one(current, old, new, bool(tool_input.get("replace_all")))
    if tool_name == "MultiEdit":
        edits = tool_input.get("edits")
        if not isinstance(edits, list):
            raise Unapplicable("MultiEdit 입력의 edits가 배열이 아님")
        for e in edits:
            if not isinstance(e, dict) or not isinstance(e.get("old_string"), str) or not isinstance(e.get("new_string"), str):
                raise Unapplicable("MultiEdit edits 항목에 old_string/new_string(문자열)이 없음")
            nxt = _edit_one(current, e["old_string"], e["new_string"], bool(e.get("replace_all")))
            if nxt is None:
                return None
            current = nxt
        return current
    raise Unapplicable(f"알 수 없는 편집 도구: {tool_name}")


# ── task.md ──────────────────────────────────────────────────────────────────

def status_of(task_md: str) -> str | None:
    m = re.search(r"^\s*status:\s*([^\s#]+)", gate.strip_comments(task_md), re.M)
    return m.group(1).strip("\"'") if m else None


def audit_exempt(task_md: str) -> str | None:
    # `[ \t]*`이지 `\s*`가 아니다 — `\s*`는 개행을 넘어 다음 줄을 사유로 읽는다(현장 audit_gate.py의 결함).
    m = re.search(r"^[ \t]*audit_exempt:[ \t]*(.+?)[ \t]*$", gate.strip_comments(task_md), re.M)
    if not m:
        return None
    reason = m.group(1).strip().strip("\"'")
    return reason or None


def audit_results(task_dir: Path, roles: list[str]) -> list[tuple[str, Path, int]]:
    """audit_roles 중 하나로 시작하는 workers/<role>*/result*.md 전부 (폴더명, 경로, 크기)."""
    wdir = task_dir / "workers"
    if not wdir.is_dir():
        return []
    out = []
    for d in sorted(wdir.iterdir()):
        if not d.is_dir() or not any(d.name.startswith(r) for r in roles):
            continue
        for f in sorted(d.glob("result*.md")):
            try:
                out.append((d.name, f, f.stat().st_size))
            except OSError:
                continue
    return out


def judge_task_md(task_dir: Path, new_text: str, pol: dict) -> str | None:
    """done 전이 증거 검사. 거부 사유 또는 None."""
    old_path = task_dir / "task.md"
    old_status = status_of(old_path.read_text(encoding="utf-8", errors="replace")) if old_path.is_file() else None
    if status_of(new_text) != "done" or old_status == "done":
        return None
    comp = pol["completion"]
    if comp.get("require_verification", True) and gate.log_tag_count(task_dir, "VERIFICATION") == 0:
        return (
            f"{task_dir.name}: status를 done으로 바꾸려면 log.md에 줄머리 [VERIFICATION] 기록이 있어야 합니다 "
            "(HTML 주석·코드펜스 안은 세지 않음). 해소: 검증을 수행하고 "
            "`[YYYY-MM-DD HH:MM] [VERIFICATION] …` 한 줄을 log.md 끝에 append한 뒤 다시 저장하세요."
        )
    roles = [r for r in comp.get("audit_roles") or [] if isinstance(r, str)]
    if roles and not audit_exempt(new_text):
        results = audit_results(task_dir, roles)
        if not any(size >= MIN_RESULT_BYTES for _, _, size in results):
            want = " / ".join(f"workers/{r}*/result*.md" for r in roles)
            biggest = max(results, key=lambda r: r[2]) if results else None
            detail = (f" 가장 큰 것이 {biggest[2]}바이트({biggest[0]}/{biggest[1].name})로 스텁 수준입니다."
                      if biggest else "")
            return (
                f"{task_dir.name}: 감사 기록 없이 done으로 닫을 수 없습니다. {want} 가 {MIN_RESULT_BYTES}바이트 이상 "
                f"필요합니다.{detail} 해소: 감사 워커를 호출해 result.md를 저장하거나, 정말 예외면 "
                "task.md에 `audit_exempt: <사유>`를 적으세요."
            )
    return None


# ── log.md ───────────────────────────────────────────────────────────────────

def judge_log_md(task_dir: Path, new_text: str) -> str | None:
    p = task_dir / "log.md"
    if not p.is_file():
        return None
    existing = p.read_text(encoding="utf-8", errors="replace").rstrip()
    rest = new_text[len(existing):] if new_text.startswith(existing) else None
    # 추가분은 새 줄에서 시작해야 한다 — 마지막 줄 끝에 이어 붙이는 것은 기존 줄 수정이다.
    if rest is not None and (rest.strip() == "" or rest.startswith("\n") or rest.startswith("\r\n")):
        return None
    return (
        f"{task_dir.name}/log.md 는 append-only입니다 — 기존 줄을 수정·삭제하는 쓰기를 거부합니다. "
        "해소: 기존 내용은 그대로 두고 끝에 새 줄만 추가하세요(정정도 새 줄로 기록)."
    )


# ── 진입 ─────────────────────────────────────────────────────────────────────

def target_in_tasks(root: Path, tool_input: dict, cwd: Path) -> tuple[Path, Path, str] | None:
    """(task_dir, 실경로, task 폴더 내 상대경로) — tasks/<task>/ 아래가 아니면 None."""
    fp = tool_input.get("file_path")
    if not isinstance(fp, str) or not fp:
        return None
    p = Path(fp)
    if not p.is_absolute():
        p = cwd / p
    p = p.resolve()
    try:
        rel = p.relative_to(root / "tasks")
    except ValueError:
        return None
    if len(rel.parts) < 2:
        return None
    task_dir = root / "tasks" / rel.parts[0]
    return task_dir, p, "/".join(rel.parts[1:])


def judge_hook(root: Path, cfg: dict, payload: dict) -> tuple[str | None, str | None]:
    """(deny 사유 | None, stderr 경고 | None)."""
    tool_name = str(payload.get("tool_name", ""))
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return None, None
    cwd = Path(payload.get("cwd") or os.getcwd())
    hit = target_in_tasks(root, tool_input, cwd)
    if hit is None:
        return None, None
    task_dir, path, rel = hit
    if rel not in ("task.md", "log.md"):
        return None, None
    if os.environ.get(SKIP_ENV) == "1":
        return None, f"완료 게이트: 경고 — {task_dir.name}/{rel} 쓰기를 {SKIP_ENV}=1 로 통과시킵니다."
    try:
        new_text = applied_content(tool_name, tool_input, path)
    except Unapplicable as e:
        return (f"{task_dir.name}/{rel}: 적용 후 내용을 계산할 수 없는 입력 형태({e}) — "
                "판정 불능을 통과시키지 않습니다. Write 또는 Edit(old_string/new_string)로 바꾸세요."), None
    if new_text is None:
        return None, None
    if rel == "task.md":
        return judge_task_md(task_dir, new_text, configmod.policy(cfg)), None
    return judge_log_md(task_dir, new_text), None

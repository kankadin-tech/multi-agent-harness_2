#!/usr/bin/env python3
"""승인 게이트(_shared/hooks/approval_gate.py) 회귀 테스트 — A1~A6.

훅 모드는 실제 PreToolUse 페이로드 형태
  {"tool_name": "Bash", "tool_input": {"command": …}, "cwd": …}
를 stdin으로 넣어 subprocess로 돌린다(허용=stdout 비어 있음, 거부=deny JSON).
게이트는 자기 위치에서 하네스 루트를 잡으므로, 필요한 파일만 임시 루트(한글·공백·따옴표·
em dash가 든 경로)에 복사해 실행한다. 임시 파일은 전부 TemporaryDirectory 안에서만 만든다.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GATE_REL = Path("_shared/hooks/approval_gate.py")
NEEDED = (GATE_REL, Path("_shared/adapters/backends_effective.py"), Path("_shared/backends.json"))

sys.path.insert(0, str(REPO / "_shared" / "hooks"))
import approval_gate as gate  # noqa: E402  (순수 함수 단위 테스트용)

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


def make_root(base: Path, rel: str = "root") -> Path:
    root = base / rel
    for r in NEEDED:
        dst = root / r
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / r, dst)
    return root


APPROVED = "workers_approved:\n  - worker: gemini\n  - worker: claude-main\n  - worker: codex-main\nmax_worker_calls: 6\n"
UNAPPROVED = "workers_approved: []\nmax_worker_calls: 6\n"


def make_task(root: Path, name: str, task_md: str = APPROVED) -> Path:
    d = root / "tasks" / name
    (d / "workers" / "gemini").mkdir(parents=True, exist_ok=True)
    (d / "workers" / "gemini" / "brief.md").write_text("brief\n", encoding="utf-8")
    (d / "task.md").write_text(task_md, encoding="utf-8")
    return d


def hook(root: Path, payload: dict, env: dict | None = None) -> subprocess.CompletedProcess:
    e = dict(os.environ)
    e.pop("MULTIAGENT_SKIP_APPROVAL_GATE", None)
    if env:
        e.update(env)
    return subprocess.run([sys.executable, str(root / GATE_REL), "--hook"],
                          input=json.dumps(payload, ensure_ascii=False),
                          capture_output=True, text=True, env=e)


def cli(root: Path, role: str, brief: Path) -> int:
    return subprocess.run([sys.executable, str(root / GATE_REL), "--role", role, "--brief", str(brief)],
                          capture_output=True, text=True).returncode


def bash(cmd: str, cwd: Path | None) -> dict:
    p = {"tool_name": "Bash", "tool_input": {"command": cmd}}
    if cwd is not None:
        p["cwd"] = str(cwd)
    return p


def is_deny(r: subprocess.CompletedProcess) -> bool:
    try:
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
    except (ValueError, KeyError):
        return False


def is_allow(r: subprocess.CompletedProcess) -> bool:
    return r.returncode == 0 and r.stdout.strip() == ""


# ── A1: task 폴더 탐지 — 한글 폴더명, 공백·&·'·— 절대경로, cwd가 task 하위일 때 ────────────

def test_a1_task_dir_detection(tmp: Path) -> None:
    print("A1 task 폴더 탐지")
    root = make_root(tmp, "R&D project/화장품 '산업육성법'/Pavlova EV — 전략")
    kor = "20261112-프리미어파트너스-투자소개덱"
    make_task(root, kor)
    make_task(root, "t1")
    make_task(root, "t-unapproved", UNAPPROVED)
    disp = root / "_shared/adapters/call_worker.sh"

    r = hook(root, bash(f"bash _shared/adapters/call_worker.sh gemini tasks/{kor}/workers/gemini/brief.md", root))
    check("한글 task 폴더명 상대경로 → 허용", is_allow(r), r.stdout)
    r = hook(root, bash(f'bash "{disp}" gemini "{root}/tasks/t1/workers/gemini/brief.md"', Path("/")))
    check("공백·&·'·— 절대경로(따옴표 안), cwd=/ → 하네스 루트로 해석해 허용", is_allow(r), r.stdout)
    r = hook(root, bash(f'bash "{disp}" gemini "{root}/tasks/t1/workers/gemini/brief.md"', None))
    check("cwd 생략 → 허용", is_allow(r), r.stdout)
    r = hook(root, bash("bash ../../../../_shared/adapters/call_worker.sh gemini brief.md",
                        root / "tasks/t1/workers/gemini"))
    check("cwd가 task 하위 폴더 + 상대경로(tasks/ 언급 없음) → cwd 조상에서 찾아 허용", is_allow(r), r.stdout)
    r = hook(root, {"tool_name": "Agent", "tool_input": {"subagent_type": "claude-main", "prompt": "brief.md 참고"},
                    "cwd": str(root / "tasks/t1")})
    check("Agent 호출, cwd=task 폴더, 본문에 tasks/ 없음 → 허용", is_allow(r), r.stdout)
    # 양성 대조 — 같은 경로 형식에서 미승인 task는 거부돼야 '허용'이 공허하지 않다
    r = hook(root, bash(f'bash "{disp}" gemini "{root}/tasks/t-unapproved/workers/gemini/brief.md"', Path("/")))
    check("같은 형식·미승인 task → 거부(양성 대조)", is_deny(r) and "workers_approved" in r.stdout)
    r = hook(root, bash("bash ../../../../_shared/adapters/call_worker.sh gemini brief.md",
                        root / "tasks/t-unapproved/workers/gemini"))
    check("cwd 하위 + 미승인 → 거부(양성 대조)", is_deny(r))
    r = hook(root, bash("bash _shared/adapters/call_worker.sh gemini tasks/no-such/workers/gemini/brief.md", root))
    check("존재하지 않는 task → 거부", is_deny(r) and "찾지 못했" in r.stdout)
    check("CLI 모드 --brief 절대경로(특수문자) → 0", cli(root, "gemini", root / "tasks/t1/workers/gemini/brief.md") == 0)
    check("CLI 모드 미승인 → 9", cli(root, "gemini", root / "tasks/t-unapproved/workers/gemini/brief.md") == 9)


# ── A2: 허용 시 무출력(권한 승격 없음), 거부 시에만 deny JSON ─────────────────────────────

def test_a2_no_allow_output(tmp: Path) -> None:
    print("A2 허용 시 무출력")
    root = make_root(tmp, "a2")
    make_task(root, "t1")
    r = hook(root, bash("bash _shared/adapters/call_worker.sh gemini tasks/t1/workers/gemini/brief.md && rm -rf /x", root))
    check("허용: stdout 완전히 비어 있음(allow JSON 없음)", r.stdout == "" and r.returncode == 0, repr(r.stdout))
    check("허용: 'allow' 문자열 미출력", "allow" not in r.stdout)
    make_task(root, "t-un", UNAPPROVED)
    r = hook(root, bash("bash _shared/adapters/call_worker.sh gemini tasks/t-un/workers/gemini/brief.md", root))
    check("거부: deny JSON + 사유", is_deny(r) and "permissionDecisionReason" in r.stdout)
    r = hook(root, bash("ls -la", root))
    check("워커 호출 아님 → 무출력", r.stdout == "")


# ── A3: workers_approved 파서 세 형식 + planned_workers 혼입 방지 ─────────────────────────

def test_a3_parser() -> None:
    print("A3 workers_approved 파서")
    tpl = (REPO / "_templates/task.md").read_text(encoding="utf-8")
    check("템플릿(주석 예시만) → 빈 목록", gate.approved_workers(tpl) == [])
    col0 = "workers_approved:\n- worker: codex-main\n  approved_at: 2026-01-01\n- worker: gemini\nplanned_workers:\n- role: claude-main\n- worker: claude-main\n"
    check("컬럼 0 블록 리스트", gate.approved_workers(col0) == ["codex-main", "gemini"], str(gate.approved_workers(col0)))
    indented = "```yaml\nworkers_approved:\n  - worker: claude-main\n    approved_by: user\n  - worker: \"gemini\"\nplanned_workers:\n  - worker: codex-main\n```\n"
    check("들여쓴 블록 리스트(템플릿 형식)", gate.approved_workers(indented) == ["claude-main", "gemini"], str(gate.approved_workers(indented)))
    inline = "workers_approved: [claude-main, 'gemini', \"codex-critic\"]\nplanned_workers: [codex-main]\n"
    check("인라인 리스트", gate.approved_workers(inline) == ["claude-main", "gemini", "codex-critic"], str(gate.approved_workers(inline)))
    check("인라인 빈 리스트", gate.approved_workers("workers_approved: []\nplanned_workers: [gemini]\n") == [])
    simple = "workers_approved:\n  - codex-critic\n  - gemini  # 멀티모달\nplanned_workers:\n  - claude-main\n"
    check("단순 항목 리스트", gate.approved_workers(simple) == ["codex-critic", "gemini"], str(gate.approved_workers(simple)))
    check("flow 매핑 항목", gate.approved_workers("workers_approved:\n  - {worker: gemini, approved_by: user}\n") == ["gemini"])
    check("키 없음 → 빈 목록", gate.approved_workers("status: pending\n") == [])


# ── A4: 워커 CLI 직접 호출 차단 — 오탐·미탐 ───────────────────────────────────────────

FALSE_POSITIVES = [
    "agy models",
    "codex --version",
    "codex mcp-server",
    'grep -rn "agy -p" tasks/',
    'echo "codex exec 는 금지" >> log.md',
    "# codex exec 주석\nls -la",
    "cat <<'EOF' > note.md\nagy -p hello\ncodex exec -\nEOF\nwc -l note.md",
    "bash _shared/adapters/call_worker.sh gemini tasks/t1/workers/gemini/brief.md",
    "printf '%s\\n' 'gemini -p x' > f.txt",
    'jq -r .status <<<"$env"; agy models',
]
TRUE_POSITIVES = [
    'agy --model gemini-x --prompt "요약하라"',
    "agy -p hi",
    "codex exec --sandbox read-only -",
    'gemini -p "질문"',
    "ls; agy -p x",
    "true && codex exec -",
    'cat brief.md | agy -p "summarize"',
    'OUT="$(agy -p hi)"; echo "$OUT"',
    "FOO=1 /opt/homebrew/bin/agy --prompt x",
    "x=`codex exec -`",
    'bash -c "codex exec -"',
    "timeout -k 5 10 agy -p hi",
    "cd tasks/t1 && agy -p x",
]


def test_a4_direct_call(tmp: Path) -> None:
    print("A4 워커 CLI 직접 호출 차단")
    root = make_root(tmp, "a4")
    make_task(root, "t1")
    for c in FALSE_POSITIVES:
        r = hook(root, bash(c, root))
        check(f"오탐 아님(통과): {c!r}", r.stdout == "", r.stdout)
    for c in TRUE_POSITIVES:
        r = hook(root, bash(c, root / "tasks/t1"))
        check(f"직접 호출 거부: {c!r}", is_deny(r) and "call_worker.sh를 쓰라" in r.stdout, r.stdout)
    r = hook(root, bash("agy -p hi", Path("/")))
    check("하네스 루트 밖 cwd → 판정하지 않음", r.stdout == "")
    r = hook(root, bash("agy -p hi", root), env={"MULTIAGENT_SKIP_APPROVAL_GATE": "1"})
    check("MULTIAGENT_SKIP_APPROVAL_GATE=1 → 통과 + stderr 경고", r.stdout == "" and "경고" in r.stderr)
    r = hook(root, bash('bash "_shared/adapters/call_worker.sh" "gemini" tasks/t1/workers/gemini/brief.md; agy models', root))
    check("따옴표 감싼 디스패처 호출 + 무해한 agy models → 허용", is_allow(r), r.stdout)


# ── A5: 호출 예산 — 기본 6, log.md 주석/펜스 제외, 원장 ───────────────────────────────

def test_a5_budget(tmp: Path) -> None:
    print("A5 호출 예산")
    root = make_root(tmp, "a5")
    nokey = "workers_approved:\n  - worker: gemini\n  - worker: claude-main\n"
    t = make_task(root, "t1", nokey)
    ledger = t / "workers" / ".calls.log"
    ledger.write_text("".join(f"2026-01-01T00:00:0{i}Z\tgemini\tx\n" for i in range(5)), encoding="utf-8")
    check("max_worker_calls 없음 + 원장 5줄 → 허용(기본 6)", cli(root, "gemini", t / "workers/gemini/brief.md") == 0)
    ledger.write_text("".join(f"2026-01-01T00:00:0{i}Z\tgemini\tx\n" for i in range(6)), encoding="utf-8")
    check("max_worker_calls 없음 + 원장 6줄 → 거부(기본 6 소진)", cli(root, "gemini", t / "workers/gemini/brief.md") == 9)

    t2 = make_task(root, "t2", "workers_approved:\n  - worker: gemini\n  - worker: claude-main\nmax_worker_calls: 1\n")
    shutil.copy(REPO / "_templates/log.md", t2 / "log.md")
    check("log.md 템플릿 주석 예시(2회)는 세지 않음 → 예산 1에서 허용", cli(root, "gemini", t2 / "workers/gemini/brief.md") == 0)
    with (t2 / "log.md").open("a", encoding="utf-8") as f:
        f.write("```\n[2026-01-01 00:00] [WORKER_CALL] 펜스 안\n```\n[2026-01-01 00:01] [DECISION] [WORKER_CALL] 태그는 호출 때 쓴다\n")
    check("코드펜스·본문 언급도 세지 않음", cli(root, "gemini", t2 / "workers/gemini/brief.md") == 0)
    with (t2 / "log.md").open("a", encoding="utf-8") as f:
        f.write("[2026-01-01 00:02] [WORKER_CALL] gemini brief 전달\n")
    check("실제 [WORKER_CALL] 1건 → 예산 1 소진 거부", cli(root, "gemini", t2 / "workers/gemini/brief.md") == 9)

    # 원장: 훅 모드 native(Agent) 호출은 허용 직후 append, Bash(call_worker.sh)는 append 안 함(디스패처 몫)
    t3 = make_task(root, "t3", "workers_approved:\n  - worker: gemini\n  - worker: claude-main\nmax_worker_calls: 2\n")
    r = hook(root, {"tool_name": "Agent", "tool_input": {"subagent_type": "claude-main", "prompt": "tasks/t3/workers/claude-main/brief.md"}, "cwd": str(root)})
    l3 = t3 / "workers" / ".calls.log"
    lines = l3.read_text(encoding="utf-8").splitlines() if l3.is_file() else []
    check("Agent 허용 → 원장 1줄(role 포함)", is_allow(r) and len(lines) == 1 and "\tclaude-main\t" in lines[0], str(lines))
    r = hook(root, bash("bash _shared/adapters/call_worker.sh gemini tasks/t3/workers/gemini/brief.md", root))
    lines = l3.read_text(encoding="utf-8").splitlines()
    check("Bash(call_worker.sh) 허용 → 원장 그대로(디스패처가 기록)", is_allow(r) and len(lines) == 1)
    check("CLI 모드 허용 → 원장 그대로", cli(root, "gemini", t3 / "workers/gemini/brief.md") == 0 and len(l3.read_text(encoding="utf-8").splitlines()) == 1)
    (t3 / "log.md").write_text("[2026-01-01 00:00] [WORKER_CALL] a\n", encoding="utf-8")
    r = hook(root, {"tool_name": "Agent", "tool_input": {"subagent_type": "claude-main", "prompt": "tasks/t3/x"}, "cwd": str(root)})
    check("max(원장 1, log 1)=1 < 2 → 허용, 원장 2줄", is_allow(r) and len(l3.read_text(encoding="utf-8").splitlines()) == 2)
    r = hook(root, {"tool_name": "Agent", "tool_input": {"subagent_type": "claude-main", "prompt": "tasks/t3/x"}, "cwd": str(root)})
    check("max(원장 2, log 1)=2 ≥ 2 → 거부", is_deny(r) and "예산 소진" in r.stdout)
    r = hook(root, {"tool_name": "Agent", "tool_input": {"subagent_type": "Explore", "prompt": "tasks/t3/x"}, "cwd": str(root)})
    check("워커 아닌 서브에이전트(Explore) → 무판정·무기록", r.stdout == "" and len(l3.read_text(encoding="utf-8").splitlines()) == 2)


# ── A6: codex MCP — tool_input.cwd 우선, role은 본문 추정 ────────────────────────────────

def test_a6_codex_mcp(tmp: Path) -> None:
    print("A6 codex MCP cwd 우선")
    root = make_root(tmp, "a6")
    make_task(root, "t1", "workers_approved:\n  - worker: codex-main\n")
    make_task(root, "t2", "workers_approved: []\n")
    r = hook(root, {"tool_name": "mcp__codex__codex", "tool_input": {"prompt": "tasks/t2 를 참고해 구현", "cwd": str(root / "tasks/t1")}, "cwd": str(root)})
    check("cwd=tasks/t1(승인) 우선 — 본문의 tasks/t2(미승인) 언급 무시 → 허용", is_allow(r), r.stdout)
    r = hook(root, {"tool_name": "mcp__codex__codex", "tool_input": {"prompt": "tasks/t1 구현", "cwd": str(root / "tasks/t2")}, "cwd": str(root)})
    check("cwd=tasks/t2(미승인) → 거부", is_deny(r))
    r = hook(root, {"tool_name": "mcp__codex__codex", "tool_input": {"prompt": "codex-critic 리뷰: tasks/t1", "cwd": str(root / "tasks/t1")}, "cwd": str(root)})
    check("본문에 codex-critic → 그 role로 판정(미승인 → 거부)", is_deny(r) and "codex-critic" in r.stdout)
    r = hook(root, {"tool_name": "mcp__codex__codex", "tool_input": {"prompt": "tasks/t1 구현"}, "cwd": str(root)})
    check("cwd 인자 없음 → 본문 tasks/t1 로 추정 → 허용", is_allow(r))


def main() -> int:
    tmp_count_before = len(os.listdir(tempfile.gettempdir()))
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        test_a1_task_dir_detection(tmp)
        test_a2_no_allow_output(tmp)
        test_a3_parser()
        test_a4_direct_call(tmp)
        test_a5_budget(tmp)
        test_a6_codex_mcp(tmp)
    check("시스템 임시폴더 잔재 없음", len(os.listdir(tempfile.gettempdir())) == tmp_count_before)
    print(f"  ({PASSES} pass / {len(FAILS)} fail)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())

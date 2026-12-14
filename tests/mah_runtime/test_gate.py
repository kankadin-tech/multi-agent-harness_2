#!/usr/bin/env python3
"""G: 승인 게이트 — 레거시 test_gate_hook.py A1~A6을 v4 진입점(pretool.sh → hook.py approval)으로 이식.
추가: `mah:` 접두 subagent_type, 설정에서 읽는 MCP 도구명, 서브에이전트 안 호출, 원장 키 중복."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import *  # noqa: E402,F401,F403
from _lib import (APPROVED, GATE_PY, PLUGIN, UNAPPROVED, agent, approval, bash, check, clean_env, finish,  # noqa: E402
                  is_deny, is_silent, make_root, make_task, tmp_count)

from mah import gate  # noqa: E402

MCP_CFG = {"workers": {
    "codex-main": {"call_type": "mcp", "model": "m", "mcp": {"tool": "mcp__codex__codex", "args_template": {}}},
    "codex-critic": {"call_type": "mcp", "model": "m", "mcp": {"tool": "mcp__codex__codex", "args_template": {}}},
    "gemini": {"call_type": "cli", "model": "g", "cli": {"command": "agy", "args_template": ["-p", "@brief_content"]}},
    "claude-main": {"call_type": "native", "native": {"subagent_type": "mah:claude-main"}},
}}


def cli_gate(root: Path, role: str, brief: Path, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", str(GATE_PY), "--root", str(root), "--role", role, "--brief", str(brief)],
                          capture_output=True, text=True, env=clean_env(), cwd=str(cwd or root))


def test_a1(tmp: Path) -> None:
    print("A1 task 폴더 탐지 — 한글 폴더명, 공백·&·'·— 절대경로, cwd가 task 하위, mah call 형태")
    root = make_root(tmp, "R&D project/화장품 '산업육성법'/Pavlova EV — 전략")
    kor = "20261112-프리미어파트너스-투자소개덱"
    make_task(root, kor)
    make_task(root, "t1")
    make_task(root, "t10")  # 접두가 같은 긴 이름 — 긴 이름부터 대조해야 t1로 오인하지 않는다
    make_task(root, "t-unapproved", UNAPPROVED)
    mah = PLUGIN / "bin" / "mah"

    r = approval(root, bash(f"mah call gemini tasks/{kor}/workers/gemini/brief.md", root))
    check("한글 task 상대경로 `mah call` → 허용(무출력)", is_silent(r), r.stdout)
    r = approval(root, bash(f'"{mah}" call gemini "{root}/tasks/t1/workers/gemini/brief.md"', root / "a b"))
    check("공백·&·'·— 절대경로(따옴표), cwd=루트 하위 → 허용", is_silent(r), r.stdout)
    r = approval(root, bash(f'bash "{PLUGIN}/libexec/call_worker.sh" gemini "{root}/tasks/t1/workers/gemini/brief.md"', root))
    check("libexec/call_worker.sh 직접 형태도 디스패처 호출로 인정", is_silent(r), r.stdout)
    r = approval(root, bash("mah call gemini brief.md", root / "tasks/t1/workers/gemini"))
    check("cwd가 task 하위 + 상대경로 → cwd 조상에서 찾아 허용", is_silent(r), r.stdout)
    r = approval(root, agent("mah:claude-main", "brief.md 참고", root / "tasks/t1"))
    check("Agent 호출, cwd=task 폴더, 본문에 tasks/ 없음 → 허용", is_silent(r), r.stdout)
    r = approval(root, bash("mah call gemini tasks/t10/workers/gemini/brief.md", root / "tasks/t-unapproved"))
    check("긴 이름(t10) 명시 → cwd(t-unapproved)보다 본문 우선 → 허용", is_silent(r), r.stdout)
    # 양성 대조
    r = approval(root, bash(f'"{mah}" call gemini "{root}/tasks/t-unapproved/workers/gemini/brief.md"', root))
    check("같은 형식·미승인 task → 거부(양성 대조)", is_deny(r, "workers_approved"), r.stdout)
    r = approval(root, bash("mah call gemini brief.md", root / "tasks/t-unapproved/workers/gemini"))
    check("cwd 하위 + 미승인 → 거부(양성 대조)", is_deny(r), r.stdout)
    r = approval(root, bash("mah call gemini tasks/no-such/workers/gemini/brief.md", root))
    check("존재하지 않는 task → 거부", is_deny(r, "찾지 못했"), r.stdout)
    r = approval(root, bash("mah call gemini tasks/t1x/workers/gemini/brief.md", root))
    check("접두만 같은 비존재 task(t1x) → t1로 오인하지 않고 거부", is_deny(r, "찾지 못했"), r.stdout)
    r = approval(root, bash(f'mah call gemini "{root}/tasks/t1/workers/gemini/brief.md"', Path("/")))
    check("cwd=/(루트 밖 세션) → 플러그인 무판정(설계: 루트 밖은 no-op)", is_silent(r), r.stdout)
    check("디스패처 진입 --brief 절대경로(특수문자) → 0", cli_gate(root, "gemini", root / "tasks/t1/workers/gemini/brief.md").returncode == 0)
    r = cli_gate(root, "gemini", root / "tasks/t-unapproved/workers/gemini/brief.md")
    check("디스패처 진입 미승인 → 9 + stderr 사유", r.returncode == 9 and "workers_approved" in r.stderr)
    check("디스패처 진입 알 수 없는 role → 0(디스패처가 거부)", cli_gate(root, "nope", root / "tasks/t1/workers/gemini/brief.md").returncode == 0)


def test_a2(tmp: Path) -> None:
    print("A2 허용 시 무출력(권한 승격 없음), 거부 시에만 deny JSON")
    root = make_root(tmp, "a2")
    make_task(root, "t1")
    r = approval(root, bash("mah call gemini tasks/t1/workers/gemini/brief.md && rm -rf /x", root))
    check("허용: stdout 완전히 비어 있음", r.stdout == "" and r.returncode == 0, repr(r.stdout))
    check("허용: 'allow' 문자열 미출력", "allow" not in r.stdout)
    make_task(root, "t-un", UNAPPROVED)
    r = approval(root, bash("mah call gemini tasks/t-un/workers/gemini/brief.md", root))
    check("거부: deny JSON + 사유", is_deny(r) and "permissionDecisionReason" in r.stdout)
    check("거부 JSON에 hookEventName=PreToolUse", json.loads(r.stdout)["hookSpecificOutput"]["hookEventName"] == "PreToolUse")
    r = approval(root, bash("ls -la", root))
    check("워커 호출 아님 → 무출력", is_silent(r))
    r = approval(root, {"tool_name": "Write", "tool_input": {"file_path": "x", "content": "mah call gemini"}, "cwd": str(root)})
    check("Bash/Agent/MCP 아닌 도구(본문에 mah call) → 무판정", is_silent(r))


def test_a3() -> None:
    print("A3 workers_approved 파서")
    tpl = (PLUGIN / "templates" / "task.md").read_text(encoding="utf-8")
    check("플러그인 템플릿(주석 예시만) → 빈 목록", gate.approved_workers(tpl) == [])
    col0 = "workers_approved:\n- worker: codex-main\n  approved_at: 2026-01-01\n- worker: gemini\nplanned_workers:\n- role: claude-main\n- worker: claude-main\n"
    check("컬럼 0 블록 리스트", gate.approved_workers(col0) == ["codex-main", "gemini"], str(gate.approved_workers(col0)))
    indented = "```yaml\nworkers_approved:\n  - worker: claude-main\n    approved_by: user\n  - worker: \"gemini\"\nplanned_workers:\n  - worker: codex-main\n```\n"
    check("들여쓴 블록 리스트", gate.approved_workers(indented) == ["claude-main", "gemini"])
    inline = "workers_approved: [claude-main, 'gemini', \"codex-critic\"]\nplanned_workers: [codex-main]\n"
    check("인라인 리스트", gate.approved_workers(inline) == ["claude-main", "gemini", "codex-critic"])
    check("인라인 빈 리스트", gate.approved_workers("workers_approved: []\nplanned_workers: [gemini]\n") == [])
    simple = "workers_approved:\n  - codex-critic\n  - gemini  # 멀티모달\nplanned_workers:\n  - claude-main\n"
    check("단순 항목 리스트", gate.approved_workers(simple) == ["codex-critic", "gemini"])
    check("flow 매핑 항목", gate.approved_workers("workers_approved:\n  - {worker: gemini, approved_by: user}\n") == ["gemini"])
    check("키 없음 → 빈 목록", gate.approved_workers("status: pending\n") == [])
    check("max_worker_calls 기본값 주입", gate.max_worker_calls("status: x\n", 4) == 4 and gate.max_worker_calls("max_worker_calls: 2\n", 4) == 2)


FALSE_POSITIVES = [
    "agy models", "codex --version", "codex mcp-server", 'grep -rn "agy -p" tasks/',
    'echo "codex exec 는 금지" >> log.md', "# codex exec 주석\nls -la",
    "cat <<'EOF' > note.md\nagy -p hello\ncodex exec -\nEOF\nwc -l note.md",
    "mah call gemini tasks/t1/workers/gemini/brief.md", "printf '%s\\n' 'gemini -p x' > f.txt",
    'jq -r .status <<<"$env"; agy models',
    "claude --model x -p hi --output-format json",  # claude는 설정에 cli 명령으로 없음 → 직접 호출 아님
]
TRUE_POSITIVES = [
    'agy --model gemini-x --prompt "요약하라"', "agy -p hi", "codex exec --sandbox read-only -", 'gemini -p "질문"',
    "ls; agy -p x", "true && codex exec -", 'cat brief.md | agy -p "summarize"', 'OUT="$(agy -p hi)"; echo "$OUT"',
    "FOO=1 /opt/homebrew/bin/agy --prompt x", "x=`codex exec -`", 'bash -c "codex exec -"', "timeout -k 5 10 agy -p hi",
    "cd tasks/t1 && agy -p x",
]


def test_a4(tmp: Path) -> None:
    print("A4 워커 CLI 직접 호출 차단 — 오탐·미탐")
    root = make_root(tmp, "a4")
    make_task(root, "t1")
    for c in FALSE_POSITIVES:
        r = approval(root, bash(c, root))
        check(f"오탐 아님(통과): {c!r}", is_silent(r), r.stdout)
    for c in TRUE_POSITIVES:
        r = approval(root, bash(c, root / "tasks/t1"))
        check(f"직접 호출 거부: {c!r}", is_deny(r, "mah call"), r.stdout)
    r = approval(root, bash("agy -p hi", root), env={"MULTIAGENT_SKIP_APPROVAL_GATE": "1"})
    check("MULTIAGENT_SKIP_APPROVAL_GATE=1 → 통과 + stderr 경고", is_silent(r) and "경고" in r.stderr)
    r = approval(root, bash('mah call "gemini" tasks/t1/workers/gemini/brief.md; agy models', root))
    check("따옴표 감싼 role + 무해한 agy models → 허용", is_silent(r), r.stdout)
    # 설정 기반: claude를 cli 명령으로 두면 claude -p 도 직접 호출이 된다
    (root / "_local").mkdir()
    (root / "_local" / "backends.override.json").write_text(json.dumps(
        {"workers": {"cc": {"call_type": "cli", "model": "m", "cli": {"command": "claude", "args_template": ["-p", "@brief_content"]}}}}), encoding="utf-8")
    r = approval(root, bash("claude -p hi", root))
    check("설정에 claude cli 워커가 있으면 `claude -p` 직접 호출 거부(설정 기반 명령명)", is_deny(r), r.stdout)


def test_a5(tmp: Path) -> None:
    print("A5 호출 예산 — policy 기본, log.md 주석/펜스 제외, 원장, 키 중복")
    root = make_root(tmp, "a5")
    nokey = "workers_approved:\n  - worker: gemini\n  - worker: claude-main\n"
    t = make_task(root, "t1", nokey)
    ledger = t / "workers" / ".calls.log"
    brief = t / "workers/gemini/brief.md"
    ledger.write_text("".join(f"2026-01-01T00:00:0{i}Z\tgemini\tdispatcher\tk{i}\n" for i in range(5)), encoding="utf-8")
    check("max_worker_calls 없음 + 원장 5줄 → 허용(policy 기본 6)", cli_gate(root, "gemini", brief).returncode == 0)
    ledger.write_text("".join(f"2026-01-01T00:00:0{i}Z\tgemini\tdispatcher\tk{i}\n" for i in range(6)), encoding="utf-8")
    check("원장 6줄 → 거부(기본 6 소진)", cli_gate(root, "gemini", brief).returncode == 9)
    ledger.write_text("2026-01-01T00:00:00Z\tgemini\tlegacy-3-field\n" * 6, encoding="utf-8")
    check("레거시 3필드 원장 줄도 센다", cli_gate(root, "gemini", brief).returncode == 9)
    (root / "_local").mkdir()
    (root / "_local" / "backends.override.json").write_text(json.dumps({"policy": {"budget": {"default_max_worker_calls": 7}}}), encoding="utf-8")
    check("policy.budget.default_max_worker_calls=7 오버라이드 → 6줄에서 허용", cli_gate(root, "gemini", brief).returncode == 0)
    (root / "_local" / "backends.override.json").unlink()

    t2 = make_task(root, "t2", "workers_approved:\n  - worker: gemini\n  - worker: claude-main\nmax_worker_calls: 1\n")
    shutil.copy(PLUGIN / "templates" / "log.md", t2 / "log.md")
    b2 = t2 / "workers/gemini/brief.md"
    check("log.md 템플릿 주석 예시는 세지 않음 → 예산 1에서 허용", cli_gate(root, "gemini", b2).returncode == 0)
    with (t2 / "log.md").open("a", encoding="utf-8") as f:
        f.write("```\n[2026-01-01 00:00] [WORKER_CALL] 펜스 안\n```\n[2026-01-01 00:01] [DECISION] [WORKER_CALL] 태그는 호출 때 쓴다\n")
    check("코드펜스·본문 언급도 세지 않음", cli_gate(root, "gemini", b2).returncode == 0)
    with (t2 / "log.md").open("a", encoding="utf-8") as f:
        f.write("[2026-01-01 00:02] [WORKER_CALL] gemini brief 전달\n")
    check("실제 [WORKER_CALL] 1건 → 예산 1 소진 거부", cli_gate(root, "gemini", b2).returncode == 9)

    t3 = make_task(root, "t3", "workers_approved:\n  - worker: gemini\n  - worker: claude-main\nmax_worker_calls: 2\n")
    l3 = t3 / "workers" / ".calls.log"
    r = approval(root, agent("mah:claude-main", "tasks/t3/workers/claude-main/brief.md", root, tool_use_id="tu-1"))
    lines = l3.read_text(encoding="utf-8").splitlines() if l3.is_file() else []
    check("Agent 허용 → 원장 1줄(role·hook·키)", is_silent(r) and len(lines) == 1 and "\tclaude-main\thook\ttu-1" in lines[0], str(lines))
    r = approval(root, agent("mah:claude-main", "tasks/t3/workers/claude-main/brief.md", root, tool_use_id="tu-1"))
    check("같은 tool_use_id 재실행 → 허용이되 원장 그대로 1줄(중복 기록 없음)", is_silent(r) and len(l3.read_text(encoding="utf-8").splitlines()) == 1)
    r = approval(root, bash("mah call gemini tasks/t3/workers/gemini/brief.md", root))
    check("Bash(mah call) 허용 → 원장 그대로(디스패처가 기록)", is_silent(r) and len(l3.read_text(encoding="utf-8").splitlines()) == 1)
    check("디스패처 진입 허용 → 원장 그대로", cli_gate(root, "gemini", t3 / "workers/gemini/brief.md").returncode == 0 and len(l3.read_text(encoding="utf-8").splitlines()) == 1)
    (t3 / "log.md").write_text("[2026-01-01 00:00] [WORKER_CALL] a\n", encoding="utf-8")
    r = approval(root, agent("mah:claude-main", "tasks/t3/x", root))  # tool_use_id 없음 → sha1 키
    check("max(원장 1, log 1)=1 < 2 → 허용, 원장 2줄", is_silent(r) and len(l3.read_text(encoding="utf-8").splitlines()) == 2)
    r = approval(root, agent("mah:claude-main", "tasks/t3/x", root))
    check("tool_use_id 없는 같은 입력 재실행 → sha1 키 중복 → 미기록·허용", is_silent(r) and len(l3.read_text(encoding="utf-8").splitlines()) == 2)
    r = approval(root, agent("mah:claude-main", "tasks/t3/x 다른 본문", root))
    check("다른 입력 → 원장 3줄? 아니오: max(2,1)=2 ≥ 2 → 거부", is_deny(r, "예산 소진") and len(l3.read_text(encoding="utf-8").splitlines()) == 2)
    r = approval(root, agent("Explore", "tasks/t3/x", root))
    check("워커 아닌 서브에이전트(Explore) → 무판정·무기록", is_silent(r) and len(l3.read_text(encoding="utf-8").splitlines()) == 2)
    r = approval(root, agent("claude-main", "tasks/t3/x", root))
    check("접두 없는 bare subagent_type도 대조(예산 소진 → 거부)", is_deny(r, "예산 소진"), r.stdout)


def test_a6(tmp: Path) -> None:
    print("A6 MCP 도구명(설정에서) — tool_input.cwd 우선, role은 본문 추정; 서브에이전트 안 호출")
    root = make_root(tmp, "a6")
    (root / "_local").mkdir()
    (root / "_local" / "backends.override.json").write_text(json.dumps(MCP_CFG), encoding="utf-8")
    make_task(root, "t1", "workers_approved:\n  - worker: codex-main\n")
    make_task(root, "t2", "workers_approved: []\n")
    mcp = lambda ti: {"tool_name": "mcp__codex__codex", "tool_input": ti, "cwd": str(root), "session_id": "s"}  # noqa: E731
    r = approval(root, mcp({"prompt": "tasks/t2 를 참고해 구현", "cwd": str(root / "tasks/t1")}))
    check("cwd=tasks/t1(승인) 우선 — 본문의 tasks/t2(미승인) 무시 → 허용", is_silent(r), r.stdout)
    r = approval(root, mcp({"prompt": "tasks/t1 구현", "cwd": str(root / "tasks/t2")}))
    check("cwd=tasks/t2(미승인) → 거부", is_deny(r))
    r = approval(root, mcp({"prompt": "codex-critic 리뷰: tasks/t1", "cwd": str(root / "tasks/t1")}))
    check("본문에 codex-critic → 그 role로 판정(미승인 → 거부)", is_deny(r, "codex-critic"))
    r = approval(root, mcp({"prompt": "tasks/t1 구현"}))
    check("cwd 인자 없음 → 본문 tasks/t1 로 추정 → 허용", is_silent(r))
    r = approval(root, {"tool_name": "mcp__other__tool", "tool_input": {"prompt": "tasks/t2"}, "cwd": str(root)})
    check("설정에 없는 MCP 도구 → 무판정", is_silent(r))
    ledger = root / "tasks/t1/workers/.calls.log"
    check("MCP 허용 호출은 hook이 원장에 기록", ledger.is_file() and sum(1 for l in ledger.read_text(encoding="utf-8").splitlines() if "\thook\t" in l) == 2)
    # 서브에이전트 안에서의 호출(agent_id 존재)도 같은 판정
    r = approval(root, {**agent("mah:claude-main", "tasks/t2/x", root), "agent_id": "ag-1", "agent_type": "mah:claude-main"})
    check("서브에이전트 안(agent_id) 미승인 호출 → 거부", is_deny(r, "claude-main"), r.stdout)
    make_task(root, "t3", "workers_approved:\n  - worker: claude-main\n")
    r = approval(root, {**agent("mah:claude-main", "tasks/t3/x", root), "agent_id": "ag-1"})
    check("서브에이전트 안 승인 호출 → 허용", is_silent(r), r.stdout)
    # 설정 생략 시 기본 플러그인 설정에는 MCP role이 없다 → policy.gate.blocked_mcp_prefixes(mcp__codex__)로 거부
    (root / "_local" / "backends.override.json").unlink()
    r = approval(root, mcp({"prompt": "tasks/t1 구현", "cwd": str(root / "tasks/t1")}))
    check("기본 설정(MCP role 없음) + mcp__codex__codex 직접 호출 → 거부(승인된 task여도)", is_deny(r, "mah call"), r.stdout)
    r = approval(root, {"tool_name": "mcp__codex__review", "tool_input": {}, "cwd": str(root)})
    check("같은 접두의 다른 도구(mcp__codex__review)도 거부", is_deny(r, "mcp__codex__"), r.stdout)
    r = approval(root, {"tool_name": "mcp__other__tool", "tool_input": {"prompt": "tasks/t1"}, "cwd": str(root)})
    check("접두 불일치 MCP 도구(mcp__other__tool) → 무판정 유지", is_silent(r), r.stdout)
    r = approval(root, mcp({"prompt": "x"}), env={"MULTIAGENT_SKIP_APPROVAL_GATE": "1"})
    check("MULTIAGENT_SKIP_APPROVAL_GATE=1 → 통과 + stderr 경고", is_silent(r) and "MCP" in r.stderr, r.stdout + r.stderr)
    (root / "_local" / "backends.override.json").write_text(json.dumps({"policy": {"gate": {"blocked_mcp_prefixes": []}}}), encoding="utf-8")
    r = approval(root, mcp({"prompt": "x"}))
    check("override로 blocked_mcp_prefixes=[] → 무판정(양성 대조)", is_silent(r), r.stdout)
    (root / "_local" / "backends.override.json").write_text(json.dumps(MCP_CFG), encoding="utf-8")
    r = approval(root, mcp({"prompt": "tasks/t1 구현", "cwd": str(root / "tasks/t1")}))
    check("유효 설정이 도구를 role에 매핑하면(동거 루트형) 접두 차단 대신 기존 role 판정 → 허용", is_silent(r), r.stdout)
    check("policy.gate 타입 검사", gate.configmod.validate({"workers": {"g": {"call_type": "cli", "model": "m", "cli": {"command": "agy", "args_template": []}}},
                                                        "policy": {"gate": {"blocked_mcp_prefixes": "mcp__codex__"}}}) != [])


def main() -> int:
    before = tmp_count()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        test_a1(tmp)
        test_a2(tmp)
        test_a3()
        test_a4(tmp)
        test_a5(tmp)
        test_a6(tmp)
    check("시스템 임시폴더 잔재 없음", tmp_count() == before)
    return finish()


if __name__ == "__main__":
    sys.exit(main())

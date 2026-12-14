#!/usr/bin/env python3
"""승인 게이트 — `workers_approved`·`max_worker_calls`의 기계적 강제.

CLAUDE.md "Approval Gate"는 종전까지 순수 문서 규약이었다(디스패처도 훅도 검사하지 않음).
이 스크립트가 그 규약의 단일 판정 정본이며 두 진입점에서 쓰인다:

  1) `_shared/adapters/call_worker.sh` 진입부 — cli/api 워커. 셸에서 직접 실행해도 막힌다.
  2) PreToolUse 훅(claude flavor) — MCP(codex)·호스트 서브에이전트(claude-main)처럼
     디스패처를 안 거치는 경로. Bash 명령이 디스패처를 우회해 워커 CLI를 비대화형으로
     직접 부르는 경우(`agy --prompt`/`codex exec`/`gemini -p`)도 여기서 막는다.

사용:
    approval_gate.py --role gemini --brief tasks/<task>/workers/gemini/brief.md
    approval_gate.py --hook          # stdin=PreToolUse JSON. 거부 시에만 stdout에 deny JSON

종료코드(CLI 모드): 0=허용, 9=거부(사유는 stderr), 0=판정대상 아님.
훅 모드: 허용이면 아무것도 출력하지 않고 0 — 같은 명령줄의 다른 명령에 대한 권한 판단은
일반 권한 흐름에 맡긴다(종전 `permissionDecision: allow` 출력은 권한 승격이었다).

호출 원장: `tasks/<task>/workers/.calls.log`(호출 1건당 1줄: ISO시각, role, 출처). 디스패처
경유 호출은 디스패처가, native/MCP 호출은 훅 모드의 이 스크립트가 허용 직후 append한다.
CLI 모드(디스패처가 부르는 경로)는 기록하지 않는다 — 같은 호출을 두 번 세지 않기 위해.
예산 집계는 max(원장 줄 수, log.md의 [WORKER_CALL] 항목 수).
"""
from __future__ import annotations

import argparse
import datetime as _dt
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

HARNESS_ROOT = Path(__file__).resolve().parents[2]  # _shared/hooks/ → 하네스 루트
# flavor마다 워커 풀이 다르다(codex flavor엔 claude-critic이 있다) — 목록을 굽지 않고
# 유효 backends 설정(기본 + _local 오버라이드)에서 읽는다. 읽기 실패 시에만 claude flavor 기본값.
_FALLBACK_ROLES = ("claude-main", "codex-main", "codex-critic", "gemini")
DEFAULT_MAX_WORKER_CALLS = 6  # CLAUDE.md "Approval Gate": max_worker_calls 기본 6
CALLS_LEDGER_REL = Path("workers") / ".calls.log"
SKIP_ENV = "MULTIAGENT_SKIP_APPROVAL_GATE"


def _load_backends() -> dict:
    eff = HARNESS_ROOT / "_shared" / "adapters" / "backends_effective.py"
    spec = importlib.util.spec_from_file_location("backends_effective", eff)
    if spec is not None and spec.loader is not None:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.load_effective(HARNESS_ROOT)
    return json.loads((HARNESS_ROOT / "_shared" / "backends.json").read_text(encoding="utf-8"))


def worker_roles() -> tuple[str, ...]:
    try:
        roles = tuple((_load_backends().get("workers") or {}).keys())
        return roles or _FALLBACK_ROLES
    except (OSError, json.JSONDecodeError, ValueError, AttributeError, ImportError):
        return _FALLBACK_ROLES


WORKER_ROLES = worker_roles()


# ── task.md 파싱 (pyyaml 비의존 — 시스템 파이썬만으로 동작해야 한다) ──────────────

def _strip_comments(text: str) -> str:
    """주석 전용 줄 제거. 템플릿의 `# - worker: claude-main` 예시가 승인으로 오독되면 안 된다."""
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


def _unquote(s: str) -> str:
    return s.strip().strip("\"'")


def approved_workers(task_md: str) -> list[str]:
    """세 형식을 모두 읽는다 — 인라인 `[a, b]`, 블록 `- worker: x`(들여쓰기 유무 무관),
    단순 항목 `- x`. 블록은 다음 최상위 키(`planned_workers:` 등) 전까지다."""
    text = _strip_comments(task_md)
    m = re.search(r"^workers_approved:[ \t]*(.*)$", text, re.M)
    if not m:
        return []
    inline = m.group(1).strip()
    if inline.startswith("["):
        body = inline[1:inline.index("]")] if "]" in inline else inline[1:]
        return [_unquote(x) for x in body.split(",") if _unquote(x)]
    # 블록 리스트: 다음 최상위 키 줄(컬럼 0에서 `-`·공백·`#`이 아닌 문자로 시작)까지.
    rest = text[m.end():]
    block = re.split(r"^(?=[^\s#-])", rest, maxsplit=1, flags=re.M)[0]
    found: list[str] = []
    for line in block.splitlines():
        if not line.lstrip().startswith("-"):
            continue  # `approved_at:` 같은 항목 속성 줄
        item = line.lstrip()[1:]
        wm = re.search(r"worker:\s*[\"']?([^\s,}\"']+)", item)
        if wm:
            found.append(wm.group(1))
            continue
        sm = re.match(r"\s*[\"']?([^\s\"'#:]+)[\"']?\s*(#.*)?$", item)
        if sm:
            found.append(sm.group(1))
    return found


def max_worker_calls(task_md: str) -> int:
    m = re.search(r"^\s*max_worker_calls:\s*(\d+)", _strip_comments(task_md), re.M)
    return int(m.group(1)) if m else DEFAULT_MAX_WORKER_CALLS


def _log_md_calls(task_dir: Path) -> int:
    """log.md의 [WORKER_CALL] 항목 수. HTML 주석·코드펜스 안(템플릿 예시)은 세지 않고,
    줄 머리(선택적 타임스탬프 뒤)의 태그만 센다 — 본문 속 언급은 호출이 아니다."""
    log = task_dir / "log.md"
    if not log.is_file():
        return 0
    try:
        text = log.read_text(encoding="utf-8")
    except OSError:
        return 0
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"^```.*?^```[ \t]*$", "", text, flags=re.S | re.M)
    return len(re.findall(r"^\s*(?:\[[^\]\n]*\]\s*)?\[WORKER_CALL\]", text, re.M))


def _ledger_calls(task_dir: Path) -> int:
    ledger = task_dir / CALLS_LEDGER_REL
    if not ledger.is_file():
        return 0
    try:
        return sum(1 for l in ledger.read_text(encoding="utf-8").splitlines() if l.strip())
    except OSError:
        return 0


def calls_so_far(task_dir: Path) -> int:
    return max(_ledger_calls(task_dir), _log_md_calls(task_dir))


def record_call(task_dir: Path, role: str, origin: str) -> None:
    """원장에 1줄 append. 실패해도 호출을 막지 않는다(원장은 보조 집계)."""
    try:
        ledger = task_dir / CALLS_LEDGER_REL
        ledger.parent.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with ledger.open("a", encoding="utf-8") as f:
            f.write(f"{stamp}\t{role}\t{origin}\n")
    except OSError:
        pass


# ── 작업 폴더 탐색 ────────────────────────────────────────────────────────────

def task_dir_from_path(p: Path) -> Path | None:
    """.../tasks/<task>/... 경로에서 tasks/<task>를 찾는다."""
    parts = p.resolve().parts
    for i in range(len(parts) - 2, -1, -1):
        if parts[i] == "tasks":
            return Path(*parts[: i + 2])
    return None


def task_dir_from_text(text: str, cwd: Path) -> Path | None:
    """임의 텍스트(도구 입력 직렬화)에서 tasks/<task> 후보를 찾는다.

    작업 폴더명만 뽑아 cwd와 하네스 루트 양쪽에 대해 해석한다. 종전 구현은 경로 전체를
    매칭해 두 가지로 깨졌다 — (1) 폴더명 문자류를 ASCII로 제한해 한글 폴더명을 놓쳤고,
    (2) 하네스 경로에 공백·따옴표가 있으면 절대경로 매칭이 끊겨 후보를 못 찾았다.
    텍스트에 `tasks/`가 전혀 없으면(cwd가 작업 폴더 하위이고 상대경로만 쓴 경우) cwd의
    조상에서 찾는다. 판정 자체는 그대로다 — task.md가 실재하는 후보만 인정하고, 승인
    여부는 decide()가 task.md의 workers_approved로 판단한다.
    """
    for m in re.finditer(r"tasks/([^/\s\"'\\]+)", text):
        for base in (cwd, HARNESS_ROOT):
            cand = base / "tasks" / m.group(1)
            if (cand / "task.md").is_file():
                return cand.resolve()
    cand = task_dir_from_path(cwd)
    if cand is not None and (cand / "task.md").is_file():
        return cand
    return None


# ── 판정 ─────────────────────────────────────────────────────────────────────

def decide(role: str, task_dir: Path | None) -> tuple[bool, str]:
    """(허용 여부, 사유). 사유는 어떻게 풀어야 하는지까지 알려준다."""
    if task_dir is None:
        return False, (
            f"'{role}' 워커 호출인데 소속 작업 폴더를 찾지 못했습니다. "
            "워커 호출은 tasks/<task>/ 안에서만 허용됩니다 — task.md를 만들고 "
            "workers_approved에 이 워커를 승인해 주세요."
        )
    task_md_path = task_dir / "task.md"
    if not task_md_path.is_file():
        return False, f"{task_md_path} 가 없습니다. 승인 기록 없이는 워커를 호출할 수 없습니다."
    try:
        task_md = task_md_path.read_text(encoding="utf-8")
    except OSError as e:
        return False, f"task.md를 읽지 못했습니다: {e}"

    approved = approved_workers(task_md)
    if role not in approved:
        listed = ", ".join(approved) if approved else "(없음)"
        return False, (
            f"'{role}'는 {task_md_path} 의 workers_approved에 없습니다. 현재 승인: {listed}. "
            "사용자 승인을 받아 workers_approved에 추가한 뒤 다시 호출하세요."
        )

    budget = max_worker_calls(task_md)
    used = calls_so_far(task_dir)
    if used >= budget:
        return False, (
            f"worker 호출 예산 소진: {used}/{budget} (workers/.calls.log 원장과 log.md의 "
            "[WORKER_CALL] 중 큰 값 기준). 사용자 확인 후 task.md의 max_worker_calls를 올리세요."
        )
    return True, f"승인됨 ({role}, 예산 {used}/{budget})"


# ── 훅 모드: Bash 명령에서 워커 CLI 직접 호출 탐지 ───────────────────────────────

_CMD_WRAPPERS = {"env", "exec", "nohup", "time", "command", "sudo"}
_DURATION_RE = re.compile(r"^\d+(\.\d+)?[smhd]?$")


def _simple_commands(cmd: str) -> list[list[str]]:
    """셸 명령 문자열을 '단순 명령'별 토큰 리스트로 나눈다(bash 문법의 근사).

    따옴표 안은 한 토큰, `#` 주석과 heredoc 본문은 버리고, `;` `&&` `||` `|` `&` 줄바꿈
    `(` `)` 뒤를 새 명령 위치로 본다. `$(…)`와 백틱은 따옴표 안에서도 새 명령을 연다.
    목적은 "명령 위치에 어떤 프로그램이 오는가"뿐이라 단어의 정확한 값은 중요하지 않다.
    """
    out: list[list[str]] = []
    # 프레임 = [큰따옴표 안인지, 토큰들, 현재 단어 문자들, 단어 진행 중인지, 백틱 프레임인지]
    frames: list[list] = [[False, [], [], False, False]]
    in_sq = False
    heredocs: list[str] = []
    i, n = 0, len(cmd)

    def flush_word(f):
        if f[3]:
            f[1].append("".join(f[2]))
            f[2] = []
            f[3] = False

    def flush_cmd(f):
        flush_word(f)
        if f[1]:
            out.append(f[1])
            f[1] = []

    while i < n:
        c = cmd[i]
        f = frames[-1]
        if in_sq:
            if c == "'":
                in_sq = False
            else:
                f[2].append(c)
            i += 1
            continue
        if c == "\\" and i + 1 < n:
            f[2].append(cmd[i + 1])
            f[3] = True
            i += 2
            continue
        if c == "`":
            if f[4]:
                flush_cmd(f)
                frames.pop()
            else:
                f[3] = True
                frames.append([False, [], [], False, True])
            i += 1
            continue
        if cmd.startswith("$(", i):
            f[3] = True
            frames.append([False, [], [], False, False])
            i += 2
            continue
        if f[0]:  # 큰따옴표 안
            if c == '"':
                f[0] = False
            else:
                f[2].append(c)
                f[3] = True
            i += 1
            continue
        if c == "'":
            in_sq = True
            f[3] = True
            i += 1
            continue
        if c == '"':
            f[0] = True
            f[3] = True
            i += 1
            continue
        if c == ")" and len(frames) > 1 and not f[4]:
            flush_cmd(f)
            frames.pop()
            i += 1
            continue
        if c == "#" and not f[3]:
            while i < n and cmd[i] != "\n":
                i += 1
            continue
        if cmd.startswith("<<<", i):  # here-string — heredoc이 아니다
            flush_word(f)
            i += 3
            continue
        if cmd.startswith("<<", i):
            flush_word(f)
            i += 2
            if i < n and cmd[i] == "-":
                i += 1
            while i < n and cmd[i] in " \t":
                i += 1
            j = i
            while j < n and cmd[j] not in " \t\n;|&":
                j += 1
            heredocs.append(_unquote(cmd[i:j]))
            i = j
            continue
        if c == "\n":
            flush_cmd(f)
            i += 1
            while heredocs:
                delim = heredocs.pop(0)
                while i < n:
                    j = cmd.find("\n", i)
                    line = cmd[i:] if j < 0 else cmd[i:j]
                    i = n if j < 0 else j + 1
                    if line.lstrip("\t") == delim:
                        break
            continue
        if c in " \t":
            flush_word(f)
            i += 1
            continue
        if c in ";|&":
            flush_cmd(f)
            i += 1
            continue
        if c in "(){}" and (c in "()" or not f[3]):
            flush_cmd(f)
            i += 1
            continue
        f[2].append(c)
        f[3] = True
        i += 1
    while frames:
        flush_cmd(frames.pop())
    return out


def _direct_worker_call(tokens: list[str]) -> str | None:
    """단순 명령 하나가 워커 CLI 비대화형 직접 호출이면 그 설명, 아니면 None."""
    j = 0
    while j < len(tokens):
        t = tokens[j]
        if re.match(r"^[A-Za-z_]\w*=", t) or t in _CMD_WRAPPERS:
            j += 1
            continue
        if t in ("timeout", "gtimeout"):
            j += 1
            while j < len(tokens) and (tokens[j].startswith("-") or _DURATION_RE.match(tokens[j])):
                if tokens[j] in ("-k", "-s", "--kill-after", "--signal"):
                    j += 1
                j += 1
            continue
        break
    if j >= len(tokens):
        return None
    name = os.path.basename(tokens[j])
    args = tokens[j + 1:]
    has_prompt = any(a in ("-p", "--prompt") or a.startswith("--prompt=") for a in args)
    if name == "agy" and has_prompt:
        return "agy --prompt"
    if name == "gemini" and has_prompt:
        return "gemini -p"
    if name == "codex":
        sub = next((a for a in args if not a.startswith("-")), None)
        if sub == "exec":
            return "codex exec"
    if name in ("bash", "sh", "zsh") and "-c" in args:
        inner = args[args.index("-c") + 1:]
        if inner:
            for sub_tokens in _simple_commands(inner[0]):
                hit = _direct_worker_call(sub_tokens)
                if hit:
                    return hit
    return None


def direct_worker_call(command: str) -> str | None:
    """Bash 명령 문자열 어디든 명령 위치에 워커 CLI 직접 호출이 있으면 그 설명."""
    for tokens in _simple_commands(command):
        hit = _direct_worker_call(tokens)
        if hit:
            return hit
    return None


def _inside_harness(cwd: Path) -> bool:
    try:
        cwd.resolve().relative_to(HARNESS_ROOT)
        return True
    except (ValueError, OSError):
        return False


# ── 훅 모드: PreToolUse 페이로드 → 워커 호출 여부 판별 ──────────────────────────

def role_from_tool(tool_name: str, tool_input: dict) -> str | None:
    """이 도구 호출이 워커 호출이면 role, 아니면 None(게이트 대상 아님).

    한계(구조적): codex MCP 도구는 codex-main과 codex-critic이 같은 `mcp__codex__codex`를
    쓰므로 role은 입력 본문에 "codex-critic" 문자열이 있는지로 추정할 수밖에 없다. 작업
    폴더도 `cwd` 인자가 있으면 그것을 우선 쓰고, 없으면 본문 속 `tasks/<task>` 언급으로
    추정한다 — brief 본문이 다른 task를 언급하면 오인할 수 있다.
    """
    blob = json.dumps(tool_input, ensure_ascii=False)

    if tool_name == "Bash":
        # 디스패처 경로·role이 따옴표로 감싸여 있어도(공백 경로) role을 읽는다.
        m = re.search(r"call_worker\.sh[\"']?\s+[\"']?([^\s\"']+)", tool_input.get("command", ""))
        # 디스패처 자신도 게이트를 돌리므로 중복이지만, 실행 전에 막는 편이 낫다.
        return m.group(1) if m and m.group(1) in WORKER_ROLES else None

    if tool_name.startswith("mcp__codex__"):
        guess = "codex-critic" if "codex-critic" in blob else "codex-main"
        return guess if guess in WORKER_ROLES else None

    if tool_name in ("Agent", "Task"):
        sub = tool_input.get("subagent_type") or tool_input.get("agent_type") or ""
        return sub if sub in WORKER_ROLES else None

    return None


def _deny(reason: str) -> None:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": f"[MultiAgent 승인 게이트] {reason}",
        }
    }, ensure_ascii=False))


def hook_mode() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0  # 페이로드를 못 읽으면 판정하지 않는다(도구를 막지 않음)

    tool_name = payload.get("tool_name", "")
    tool_input = payload.get("tool_input", {}) or {}
    cwd = Path(payload.get("cwd") or ".")

    if tool_name == "Bash" and _inside_harness(cwd):
        hit = direct_worker_call(tool_input.get("command", ""))
        if hit:
            if os.environ.get(SKIP_ENV) == "1":
                print(f"승인 게이트: 경고 — 워커 CLI 직접 호출({hit})을 {SKIP_ENV}=1 로 통과시킵니다.",
                      file=sys.stderr)
            else:
                _deny(
                    f"워커 CLI 직접 호출 감지({hit}). 워커는 디스패처 call_worker.sh를 쓰라 — "
                    "`_shared/adapters/call_worker.sh <role> tasks/<task>/workers/<role>/brief.md`. "
                    "직접 호출은 승인·예산·원장 기록을 모두 우회한다."
                )
                return 0

    role = role_from_tool(tool_name, tool_input)
    if role is None:
        return 0  # 워커 호출이 아님 — 조용히 통과

    task_dir = None
    if tool_name.startswith("mcp__codex__") and tool_input.get("cwd"):
        task_dir = task_dir_from_path(Path(str(tool_input["cwd"])))
        if task_dir is not None and not (task_dir / "task.md").is_file():
            task_dir = None
    if task_dir is None:
        task_dir = task_dir_from_text(json.dumps(tool_input, ensure_ascii=False), cwd)
    allowed, reason = decide(role, task_dir)

    if not allowed:
        _deny(reason)
        return 0
    # 허용: 아무것도 출력하지 않는다(권한 승격 금지). native/MCP 호출은 디스패처를 안 거치므로
    # 여기서 원장에 기록한다. Bash(call_worker.sh)는 디스패처가 기록한다 — 이중 기록 방지.
    if tool_name != "Bash" and task_dir is not None:
        record_call(task_dir, role, f"hook:{tool_name}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="MultiAgent 승인 게이트")
    ap.add_argument("--hook", action="store_true", help="PreToolUse 훅 모드(stdin JSON)")
    ap.add_argument("--role", help="워커 role")
    ap.add_argument("--brief", help="brief 파일 경로 (작업 폴더 유도용)")
    args = ap.parse_args()

    if args.hook:
        return hook_mode()
    if not args.role:
        ap.error("--role 또는 --hook 필요")
    if args.role not in WORKER_ROLES:
        return 0  # 알 수 없는 role은 게이트 대상이 아니다(backends.json이 따로 거부)

    task_dir = task_dir_from_path(Path(args.brief)) if args.brief else None
    allowed, reason = decide(args.role, task_dir)
    if allowed:
        return 0
    print(f"승인 게이트 거부: {reason}", file=sys.stderr)
    return 9


if __name__ == "__main__":
    sys.exit(main())

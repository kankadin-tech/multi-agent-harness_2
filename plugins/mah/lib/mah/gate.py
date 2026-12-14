"""승인 게이트 — `workers_approved`·`max_worker_calls`의 기계적 강제 (원본: 레거시 approval_gate.py).

판정 정본은 이 모듈 하나이고 두 진입점에서 쓰인다:
  1) hook 모드 — hook.py approval 이 `judge_hook()`을 부른다. Agent(native)·MCP·Bash(`mah call`)와
     Bash 명령 안의 워커 CLI 직접 호출(`agy --prompt`/`codex exec`)을 판정한다.
  2) 디스패처 — libexec/call_worker.sh 진입부가 `gate.py --role R --brief B`로 부른다.

허용이면 아무것도 출력하지 않는다(권한 승격 금지 — `allow`는 절대 내보내지 않는다).
원장: native(Agent)·MCP는 hook이 허용 직후 기록하고, CLI(`mah call`)는 디스패처가 기록한다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

if __package__ in (None, ""):  # 스크립트로 직접 실행될 때(python3 -I)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mah import config as configmod  # noqa: E402
from mah import ledger  # noqa: E402
from mah import root as rootmod  # noqa: E402

SKIP_ENV = "MULTIAGENT_SKIP_APPROVAL_GATE"
DISPATCHER_NAMES = ("mah", "call_worker.sh")


# ── task.md 파싱 (pyyaml 비의존 — 시스템 파이썬만으로 동작해야 한다) ──────────────

def strip_comments(text: str) -> str:
    """주석 전용 줄 제거. 템플릿의 `# - worker: claude-main` 예시가 승인으로 오독되면 안 된다."""
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


def _unquote(s: str) -> str:
    return s.strip().strip("\"'")


def approved_workers(task_md: str) -> list[str]:
    """세 형식을 모두 읽는다 — 인라인 `[a, b]`, 블록 `- worker: x`(들여쓰기 유무 무관),
    단순 항목 `- x`. 블록은 다음 최상위 키(`planned_workers:` 등) 전까지다."""
    text = strip_comments(task_md)
    m = re.search(r"^workers_approved:[ \t]*(.*)$", text, re.M)
    if not m:
        return []
    inline = m.group(1).strip()
    if inline.startswith("["):
        body = inline[1:inline.index("]")] if "]" in inline else inline[1:]
        return [_unquote(x) for x in body.split(",") if _unquote(x)]
    rest = text[m.end():]
    block = re.split(r"^(?=[^\s#-])", rest, maxsplit=1, flags=re.M)[0]
    found: list[str] = []
    for line in block.splitlines():
        if not line.lstrip().startswith("-"):
            continue
        item = line.lstrip()[1:]
        wm = re.search(r"worker:\s*[\"']?([^\s,}\"']+)", item)
        if wm:
            found.append(wm.group(1))
            continue
        sm = re.match(r"\s*[\"']?([^\s\"'#:]+)[\"']?\s*(#.*)?$", item)
        if sm:
            found.append(sm.group(1))
    return found


def max_worker_calls(task_md: str, default: int) -> int:
    m = re.search(r"^\s*max_worker_calls:\s*(\d+)", strip_comments(task_md), re.M)
    return int(m.group(1)) if m else default


def scrub_log(text: str) -> str:
    """HTML 주석·코드펜스 안(템플릿 예시)을 지운다 — 줄머리 태그 집계용."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return re.sub(r"^```.*?^```[ \t]*$", "", text, flags=re.S | re.M)


def log_tag_count(task_dir: Path, tag: str) -> int:
    """log.md에서 줄머리(선택적 타임스탬프 뒤)의 [TAG] 수. 본문 속 언급은 세지 않는다."""
    log = task_dir / "log.md"
    if not log.is_file():
        return 0
    try:
        text = scrub_log(log.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return 0
    return len(re.findall(r"^\s*(?:\[[^\]\n]*\]\s*)?\[" + re.escape(tag) + r"\]", text, re.M))


def calls_so_far(task_dir: Path) -> int:
    return max(ledger.count(task_dir), log_tag_count(task_dir, "WORKER_CALL"))


# ── 작업 폴더 탐색 ────────────────────────────────────────────────────────────

def task_names(root: Path) -> list[str]:
    """`<root>/tasks/` 아래 task.md가 있는 실제 폴더명, 긴 이름부터."""
    tasks = root / "tasks"
    if not tasks.is_dir():
        return []
    names = [d.name for d in tasks.iterdir() if d.is_dir() and (d / "task.md").is_file()]
    return sorted(names, key=len, reverse=True)


def _under_tasks(root: Path, cand: Path) -> Path | None:
    """cand(실경로·실재해야 함)가 <root>/tasks/<task>/… 이면 그 task 폴더(task.md 실재 시).
    실재하지 않는 경로는 무시한다 — cwd 기준으로 붙인 상대경로가 엉뚱한 task를 가리키지 않도록."""
    try:
        if not cand.exists():
            return None
        rel = cand.resolve().relative_to(root / "tasks")
    except (ValueError, OSError):
        return None
    if not rel.parts or rel.parts[0] in ("", ".", ".."):
        return None
    task_dir = root / "tasks" / rel.parts[0]
    return task_dir if (task_dir / "task.md").is_file() else None


def task_dir_from_path(root: Path, p: Path, cwd: Path) -> Path | None:
    """경로(상대면 cwd 기준)에서 <root>/tasks/<task>를 찾는다."""
    return _under_tasks(root, p if p.is_absolute() else cwd / p)


_NAME_END = r"(?![^/\s\"'\\,;)\]}])"


def task_dir_from_text(root: Path, text: str, cwd: Path) -> Path | None:
    """임의 텍스트(도구 입력 직렬화)에서 tasks/<task>를 찾는다.

    1순위: 실제 폴더명(긴 이름부터)과 `tasks/<이름>` 리터럴 대조 — 한글·공백·따옴표 경로에
    흔들리지 않는다. 2순위: 원본의 정규식 방식(cwd·루트 기준 해석). 3순위: cwd의 조상.
    """
    for name in task_names(root):
        if re.search(re.escape("tasks/" + name) + _NAME_END, text):
            return root / "tasks" / name
    for m in re.finditer(r"tasks/([^/\s\"'\\]+)", text):
        for base in (cwd, root):
            cand = _under_tasks(root, base / "tasks" / m.group(1))
            if cand is not None:
                return cand
    return _under_tasks(root, cwd)


# ── 판정 ─────────────────────────────────────────────────────────────────────

def decide(role: str, task_dir: Path | None, default_budget: int,
           already_counted: bool = False) -> tuple[bool, str]:
    """(허용 여부, 사유). 사유는 어떻게 풀어야 하는지까지 알려준다.
    already_counted: 이 호출의 키가 이미 원장에 있음(hook 재실행·중복 배선) — 자기 기록을 예산에서 뺀다."""
    if task_dir is None:
        return False, (
            f"'{role}' 워커 호출인데 소속 작업 폴더를 찾지 못했습니다. "
            "워커 호출은 tasks/<task>/ 안에서만 허용됩니다 — `mah task new <task>`로 작업을 만들고 "
            "task.md의 workers_approved에 이 워커를 승인해 주세요."
        )
    task_md_path = task_dir / "task.md"
    if not task_md_path.is_file():
        return False, f"{task_md_path} 가 없습니다. 승인 기록 없이는 워커를 호출할 수 없습니다."
    # 의도적으로 엄격 디코딩: 읽기 실패는 예외로 올려 hook이 deny(사유 포함)로 바꾼다.
    task_md = task_md_path.read_text(encoding="utf-8")

    approved = approved_workers(task_md)
    if role not in approved:
        listed = ", ".join(approved) if approved else "(없음)"
        return False, (
            f"'{role}'는 {task_md_path} 의 workers_approved에 없습니다. 현재 승인: {listed}. "
            "사용자 승인을 받아 workers_approved에 추가한 뒤 다시 호출하세요."
        )

    budget = max_worker_calls(task_md, default_budget)
    used = calls_so_far(task_dir) - (1 if already_counted else 0)
    if used >= budget:
        return False, (
            f"worker 호출 예산 소진: {used}/{budget} (workers/.calls.log 원장과 log.md의 "
            "[WORKER_CALL] 중 큰 값 기준). 사용자 확인 후 task.md의 max_worker_calls를 올리세요."
        )
    return True, f"승인됨 ({role}, 예산 {used}/{budget})"


# ── Bash 명령 토크나이저 (원본 그대로) ───────────────────────────────────────────

_CMD_WRAPPERS = {"env", "exec", "nohup", "time", "command", "sudo"}
_DURATION_RE = re.compile(r"^\d+(\.\d+)?[smhd]?$")


def _simple_commands(cmd: str) -> list[list[str]]:
    """셸 명령 문자열을 '단순 명령'별 토큰 리스트로 나눈다(bash 문법의 근사).

    따옴표 안은 한 토큰, `#` 주석과 heredoc 본문은 버리고, `;` `&&` `||` `|` `&` 줄바꿈
    `(` `)` 뒤를 새 명령 위치로 본다. `$(…)`와 백틱은 따옴표 안에서도 새 명령을 연다.
    """
    out: list[list[str]] = []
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
        if f[0]:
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
        if cmd.startswith("<<<", i):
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


def _program_index(tokens: list[str]) -> int:
    """환경변수 대입·래퍼(env/exec/timeout…)를 건너뛴 '프로그램' 토큰 위치. 없으면 len."""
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
    return j


def _direct_worker_call(tokens: list[str], cli_names: set[str]) -> str | None:
    """단순 명령 하나가 워커 CLI 비대화형 직접 호출이면 그 설명, 아니면 None.

    판정 규칙: `codex`는 `exec` 하위명령, 그 외(agy·gemini·claude 등 설정에 등장하는 명령)는
    `-p/--prompt`. `gemini`는 agy와 같은 벤더 CLI라 agy가 설정돼 있으면 함께 본다.
    """
    j = _program_index(tokens)
    if j >= len(tokens):
        return None
    name = os.path.basename(tokens[j])
    args = tokens[j + 1:]
    names = set(cli_names)
    if "agy" in names:
        names.add("gemini")
    if name == "codex" and "codex" in names:
        sub = next((a for a in args if not a.startswith("-")), None)
        if sub == "exec":
            return "codex exec"
    elif name in names:
        if any(a in ("-p", "--prompt") or a.startswith("--prompt=") for a in args):
            return f"{name} --prompt"
    if name in ("bash", "sh", "zsh") and "-c" in args:
        inner = args[args.index("-c") + 1:]
        if inner:
            for sub_tokens in _simple_commands(inner[0]):
                hit = _direct_worker_call(sub_tokens, cli_names)
                if hit:
                    return hit
    return None


def direct_worker_call(command: str, cli_names: set[str]) -> str | None:
    """Bash 명령 문자열 어디든 명령 위치에 워커 CLI 직접 호출이 있으면 그 설명."""
    for tokens in _simple_commands(command):
        hit = _direct_worker_call(tokens, cli_names)
        if hit:
            return hit
    return None


def dispatcher_call(command: str) -> tuple[str, str | None] | None:
    """Bash 명령 안의 디스패처 호출 `mah call <role> <brief>` / `…/call_worker.sh <role> <brief>`
    → (role, brief 경로 또는 None). 첫 번째 것만."""
    for tokens in _simple_commands(command):
        for j, t in enumerate(tokens):
            name = os.path.basename(t)
            if name == "call_worker.sh" and j + 1 < len(tokens):
                return tokens[j + 1], (tokens[j + 2] if j + 2 < len(tokens) else None)
            if name == "mah" and j + 2 < len(tokens) and tokens[j + 1] == "call":
                return tokens[j + 2], (tokens[j + 3] if j + 3 < len(tokens) else None)
    return None


def is_worker_shaped(tool_name: str, tool_input: dict) -> bool:
    """설정 없이도 알 수 있는 거친 판별 — 설정·manifest가 깨졌을 때 무엇을 거부할지 정한다."""
    if tool_name == "Bash":
        return dispatcher_call(str(tool_input.get("command", ""))) is not None
    if tool_name in ("Agent", "Task"):
        sub = str(tool_input.get("subagent_type") or tool_input.get("agent_type") or "")
        return sub.startswith("mah:")
    return False


# ── hook 모드: PreToolUse 페이로드 → 워커 호출 여부 판별 ──────────────────────────

def role_from_tool(cfg: dict, tool_name: str, tool_input: dict) -> str | None:
    """이 도구 호출이 워커 호출이면 role, 아니면 None(게이트 대상 아님).

    MCP 한계(구조적): 같은 MCP 도구를 여러 role이 쓰면(codex-main/codex-critic) 입력 본문에
    role 이름이 있는지로 추정한다. 없으면 그 도구의 첫 role.
    """
    roles = configmod.worker_roles(cfg)
    if tool_name == "Bash":
        hit = dispatcher_call(str(tool_input.get("command", "")))
        return hit[0] if hit and hit[0] in roles else None
    if tool_name in ("Agent", "Task"):
        sub = str(tool_input.get("subagent_type") or tool_input.get("agent_type") or "")
        bare = configmod.strip_plugin_prefix(sub)
        if bare in roles:
            return bare
        return configmod.native_subagent_roles(cfg).get(bare)
    candidates = configmod.mcp_tool_roles(cfg).get(tool_name)
    if candidates:
        blob = json.dumps(tool_input, ensure_ascii=False)
        return next((r for r in candidates if r in blob), candidates[0])
    return None


def find_task_dir(root: Path, tool_name: str, tool_input: dict, cwd: Path) -> Path | None:
    """도구 입력에서 작업 폴더: Bash는 brief 인자, MCP는 `cwd` 인자를 우선하고 본문 텍스트로 폴백."""
    if tool_name == "Bash":
        hit = dispatcher_call(str(tool_input.get("command", "")))
        if hit and hit[1]:
            td = task_dir_from_path(root, Path(hit[1]), cwd)
            if td is not None:
                return td
    elif tool_name not in ("Agent", "Task") and tool_input.get("cwd"):
        td = task_dir_from_path(root, Path(str(tool_input["cwd"])), cwd)
        if td is not None:
            return td
    return task_dir_from_text(root, json.dumps(tool_input, ensure_ascii=False), cwd)


def judge_hook(root: Path, cfg: dict, payload: dict) -> tuple[str | None, str | None]:
    """(deny 사유 | None, stderr 경고 | None). 허용·비대상이면 (None, 경고?)."""
    tool_name = str(payload.get("tool_name", ""))
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    cwd = Path(payload.get("cwd") or os.getcwd())
    skip = os.environ.get(SKIP_ENV) == "1"
    warn = None

    if tool_name == "Bash":
        hit = direct_worker_call(str(tool_input.get("command", "")), configmod.cli_commands(cfg))
        if hit:
            if not skip:
                return (
                    f"워커 CLI 직접 호출 감지({hit}). 워커는 디스패처를 쓰라 — "
                    "`mah call <role> tasks/<task>/workers/<role>/brief.md`. "
                    "직접 호출은 승인·예산·원장 기록을 모두 우회한다."
                ), None
            warn = f"승인 게이트: 경고 — 워커 CLI 직접 호출({hit})을 {SKIP_ENV}=1 로 통과시킵니다."

    role = role_from_tool(cfg, tool_name, tool_input)
    if role is None:
        # 어느 role에도 매핑되지 않는 워커 MCP 도구(기본 설정 루트의 mcp__codex__*) — 승인·예산·원장을 우회하므로 거부.
        prefixes = configmod.policy(cfg)["gate"].get("blocked_mcp_prefixes") or []
        hit = next((p for p in prefixes if isinstance(p, str) and tool_name.startswith(p)), None)
        if hit is None:
            return None, warn
        if skip:
            return None, f"승인 게이트: 경고 — 워커 MCP 직접 호출({tool_name})을 {SKIP_ENV}=1 로 통과시킵니다."
        return (
            f"워커 MCP 직접 호출 감지({tool_name}, 차단 접두 {hit}). 워커는 디스패처를 쓰라 — "
            "`mah call <role> tasks/<task>/workers/<role>/brief.md`. "
            "직접 호출은 승인·예산·원장 기록을 모두 우회한다."
        ), warn
    if skip:
        return None, f"승인 게이트: 경고 — '{role}' 워커 호출을 {SKIP_ENV}=1 로 통과시킵니다."

    task_dir = find_task_dir(root, tool_name, tool_input, cwd)
    key = ledger.key_for(payload.get("tool_use_id"), payload.get("session_id"), tool_input)
    counted = tool_name != "Bash" and task_dir is not None and ledger.has_key(task_dir, key)
    allowed, reason = decide(role, task_dir, configmod.policy(cfg)["budget"]["default_max_worker_calls"], counted)
    if not allowed:
        return reason, warn
    # 허용: 무출력. native/MCP는 디스패처를 안 거치므로 여기서 원장에 기록한다(같은 키는 1회만).
    # Bash(mah call)는 디스패처가 기록한다 — 이중 기록 방지.
    if tool_name != "Bash" and task_dir is not None:
        ledger.record(task_dir, role, "hook", key)
    return None, warn


# ── 디스패처 진입: --role --brief ─────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="mah 승인 게이트 (디스패처 진입)")
    ap.add_argument("--root", help="하네스 루트(생략 시 MULTIAGENT_ROOT → brief 경로)")
    ap.add_argument("--role", required=True)
    ap.add_argument("--brief", required=True)
    a = ap.parse_args()

    root = rootmod.resolve_root(a.root, a.brief)
    if root is None:
        print("승인 게이트 거부: 하네스 루트가 아님(.harness/manifest.json 없음) — `mah init`", file=sys.stderr)
        return 9
    problem = rootmod.manifest_problem(root)
    if problem:
        print(f"승인 게이트 거부: {problem}", file=sys.stderr)
        return 9
    cfg = configmod.effective(root)
    if a.role not in configmod.worker_roles(cfg):
        return 0  # 알 수 없는 role은 게이트 대상이 아니다(디스패처가 따로 거부)
    task_dir = task_dir_from_path(root, Path(a.brief), Path.cwd())
    allowed, reason = decide(a.role, task_dir, configmod.policy(cfg)["budget"]["default_max_worker_calls"])
    if allowed:
        return 0
    print(f"승인 게이트 거부: {reason}", file=sys.stderr)
    return 9


if __name__ == "__main__":
    sys.exit(main())

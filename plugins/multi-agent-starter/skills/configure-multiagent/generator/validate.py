#!/usr/bin/env python3
"""생성된 MultiAgent 시스템 자가점검 — flavor별 불변식 검사.

init.py가 설치 후 호출하거나 단독 실행 가능:
    python3 validate.py --flavor codex --target /path/to/system

각 flavor의 system-invariants.md 의도를 구조 검사로 옮긴 것.
PASS/FAIL을 출력하고, 하나라도 FAIL이면 비정상 종료(exit 1).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent  # generator/

# flavor별 차이 = 데이터로. (검사 로직은 공유)
FLAVOR = {
    "claude": {
        "instruction": "CLAUDE.md",
        "main_worker": "claude-main",          # routing에 있어야
        "forbidden_worker": None,
        "extra_files": [".claude/agents/claude-main.md", ".mcp.json"],
        "ids_marker": "지시-데이터 분리",       # C13 지시-데이터 분리 marker (한글 지침)
    },
    "codex": {
        "instruction": "AGENTS.md",
        "main_worker": "claude-critic",         # 리뷰 워커(독립성)
        "forbidden_worker": "codex-critic",     # 자기검수 구조 = 비활성이어야
        "extra_files": [],
        "ids_marker": "Instruction-data separation",  # C13 marker (영문 지침)
    },
    "antigravity": {
        "instruction": "AGENTS.md",            # agy가 자동 로드(spike S1 확인)
        "main_worker": "claude-main",          # strategist 워커(교차 벤더) — routing에 있어야
        "forbidden_worker": "gemini-critic",   # gemini 오케스트레이터 자기검수 금지
        "extra_files": [],
        "ids_marker": "Instruction-data separation",  # C13 marker (영문 지침)
    },
}

TOPOLOGY = ("Pipeline", "Fan-out/Fan-in", "Expert Pool", "Producer-Reviewer")
SLOTS = ("strategist", "engineer", "computer-use", "reviewer", "multimodal")
LOG_TAGS = "DECISION | WORKER_CALL | VERIFICATION | ERROR | APPROVAL | COMPLETE"

# knot 자동층(v3.0.0부터 loadout 카탈로그가 주입). 미설치(마커 부재)는 정상 PASS.
KNOT_BLOCK = SCRIPT_DIR / "knot_block.md"
KNOT_START, KNOT_END = "<!-- knot:start -->", "<!-- knot:end -->"
# knot 능동 스킬은 v3.1.0부터 knot 자체 플러그인(github.com/netwaif/knot)이 배포 — 이 저장소·생성물
# 검증 대상 아님. C10(관리블록 정본)만 사후 검사한다.


# goal 요금가드: v3.2.0부터 배선 자산·사후검증(구 C12) 전부 loadout guard 품목 소관
# (설치=loadout store.py, 검증=loadout doctor 정본 대조). 이 저장소는 가드 파일을 갖지 않는다.


def _knot_check(instr_txt: str) -> tuple[bool, str]:
    """C10: knot 마커가 있으면 (a)짝 맞고 (b)본문이 knot_block.md와 일치하고
    (c)중복 마커 없음. 마커가 없으면 PASS(미설치 정상)."""
    starts, ends = instr_txt.count(KNOT_START), instr_txt.count(KNOT_END)
    if starts == 0 and ends == 0:
        return True, "knot 마커 없음(미설치 — 정상)"
    if starts != 1 or ends != 1:
        return False, f"knot 마커 짝/중복 오류(start={starts}, end={ends})"
    m = re.search(re.escape(KNOT_START) + r".*?" + re.escape(KNOT_END), instr_txt, re.S)
    if not m:
        return False, "knot 마커 순서 오류(start가 end보다 뒤)"
    if not KNOT_BLOCK.is_file():
        return False, "knot_block.md 없음(정본 부재)"
    canonical = KNOT_BLOCK.read_text(encoding="utf-8").strip("\n")
    if m.group(0).strip("\n") != canonical:
        return False, "knot 블록 본문이 knot_block.md와 불일치"
    return True, "knot 블록 정본 일치"


def read(target: Path, rel: str) -> str | None:
    p = target / rel
    return p.read_text(encoding="utf-8") if p.is_file() else None


def run_checks(target: Path, flavor: str) -> list[tuple[bool, str]]:
    cfg = FLAVOR[flavor]
    results: list[tuple[bool, str]] = []

    def check(ok: bool, msg: str) -> None:
        results.append((bool(ok), msg))

    instr = cfg["instruction"]

    # C1 필수 파일 존재
    required = [
        instr, ".gitignore", "tasks/.gitkeep",
        "_shared/routing.md", "_shared/capability-profile.md",
        "_shared/orchestrator-rules.md",
        "_shared/design-basis.md", "_shared/system-invariants.md",
        "_shared/check-invariants.sh",
        # 볼트 브리지(D9) — generator가 3 flavor 전부에 배포 보장. vault.config는 scaffold-once.
        "_shared/adapters/export_to_vault.sh", "_shared/vault-bridge.md", "_shared/vault.config",
        # brief @inline 전개 헬퍼 — 격리 cwd 워커의 파일 접근 불요화 (2026-08-23)
        "_shared/adapters/expand_brief.sh",
        # 승인 게이트(D14) — 판정 정본. 3 flavor 전부에 배포(배선은 flavor별로 다름).
        "_shared/hooks/approval_gate.py",
        "_templates/log.md", "_templates/context.md", "_templates/worker-brief.md",
    ] + cfg["extra_files"]
    missing = [r for r in required if not (target / r).is_file()]
    check(not missing, f"C1 필수 파일 존재 (없음: {missing or '-'})")

    routing = read(target, "_shared/routing.md") or ""
    orch = read(target, "_shared/orchestrator-rules.md") or ""
    instr_txt = read(target, instr) or ""
    log_tpl = read(target, "_templates/log.md") or ""
    brief_tpl = read(target, "_templates/worker-brief.md") or ""

    # C2 log 태그 6종
    check(LOG_TAGS in log_tpl, "C2 log 태그 6종 (_templates/log.md)")

    # C3 컨텍스트/brief 한도 수치
    ctx = read(target, "_templates/context.md") or ""
    check(("1500" in ctx) and ("1200" in brief_tpl), "C3 한도 수치 1500/1200")

    # C4 재진입 프로토콜 (orchestrator-rules + 지침파일 양쪽)
    reentry = ("재진입 프로토콜" in orch) and (("재진입" in instr_txt) or ("re-entry" in instr_txt.lower()))
    check(reentry, "C4 재진입 프로토콜 (orchestrator-rules + 지침파일)")

    # C5 토폴로지 4패턴
    miss_topo = [t for t in TOPOLOGY if t not in routing]
    check(not miss_topo, f"C5 토폴로지 4패턴 (없음: {miss_topo or '-'})")

    # C5b 2층 라우팅 — routing(안정층) 트리가 각 슬롯을 분기 태그([slot], [a·b] 허용)로 갖고,
    # capability-profile(가변층)의 「현재 배정」 표가 슬롯당 정확히 1행. substring 우연 일치로는
    # PASS 못 하게 구조 검사. (담당명 대응까지는 비교하지 않음 — 배정 서술은 자유 산문이라
    # 기계 대조가 과제약. 병기 동기화는 프로필 갱신 절차가 소관)
    profile = read(target, "_shared/capability-profile.md") or ""
    tree_tokens: set[str] = set()
    for m in re.finditer(r"\[([^\]\n]+)\]", routing):
        tree_tokens.update(t.strip() for t in m.group(1).split("·"))
    miss_tree = [s for s in SLOTS if s not in tree_tokens]
    row_counts = {s: len(re.findall(rf"^\|\s*{re.escape(s)}\s*\|", profile, re.M)) for s in SLOTS}
    bad_rows = [f"{s}×{n}" for s, n in row_counts.items() if n != 1]
    link_ok = "capability-profile" in routing
    check(link_ok and not miss_tree and not bad_rows,
          f"C5b 2층 라우팅 (routing→profile 참조: {'OK' if link_ok else '없음'}, "
          f"트리 슬롯 태그 누락: {miss_tree or '-'}, 프로필 배정행 이상: {bad_rows or '-'})")

    # C6 gemini 정책. claude/codex: gemini 워커가 cli/agy + per-call `--model` 핀(버전 무관 검사).
    # antigravity: 오케스트레이터 자체가 agy이므로 별도 gemini 워커 없음 — 지침이 agy 오케스트레이터를
    # 명시하는지 본다. NOTE: antigravity 분기는 아직 모델명을 하드코딩한다(모델 세대가 올라가면 깨짐).
    # claude/codex 분기와 같은 버전 무관 형태로 바꾸려면 antigravity 템플릿 AGENTS.md 문구도 함께 손봐야 한다.
    if flavor == "antigravity":
        c6_ok = ("Gemini 3.1 Pro High" in instr_txt) and (("agy" in instr_txt) or ("Antigravity" in instr_txt))
        c6_why = "AGENTS.md가 agy/Gemini 3.1 Pro High 오케스트레이터 명시해야"
    else:
        c6_ok, c6_why = _gemini_policy_ok(read(target, "_shared/backends.json"))
    check(c6_ok, f"C6 gemini 정책 {('— ' + c6_why) if not c6_ok else '(OK)'}")

    # C6b antigravity 전용: 워커셋이 정확히 {claude-main,codex-main,codex-critic}이고
    # gemini 워커 호출 잔재 없음. subset 검사는 워커 누락(예: codex-critic 빠짐)을 통과시키므로
    # 정확집합으로 조인다. (schema 1 'workers' 맵 기준 — 스키마 전환 아님)
    if flavor == "antigravity":
        try:
            ws = set((json.loads(read(target, "_shared/backends.json") or "{}").get("workers") or {}).keys())
        except Exception:  # noqa: BLE001
            ws = set()
        tf = read(target, "_templates/task-folder.md") or ""
        no_gem = all("call_worker.sh gemini" not in t for t in (routing, tf, instr_txt))
        set_ok = ws == {"claude-main", "codex-main", "codex-critic"}
        check(no_gem and set_ok,
              f"C6b 워커셋 {sorted(ws)} == 정확집합 {{claude-main,codex-main,codex-critic}} + gemini 워커 호출 잔재 없음")

    # C7 write_scope 값 일관 (tasks-only 가 지침/routing/brief에 존재)
    ws = all("tasks-only" in t for t in (instr_txt, routing, brief_tpl))
    check(ws, "C7 write_scope tasks-only 분포 (지침/routing/brief)")

    # C8 flavor 워커풀 일관성
    check(cfg["main_worker"] in routing, f"C8 주 워커 '{cfg['main_worker']}' routing에 존재")
    if cfg["forbidden_worker"]:
        active = (cfg["forbidden_worker"] in routing) or (cfg["forbidden_worker"] in instr_txt)
        check(not active, f"C8b 금지 워커 '{cfg['forbidden_worker']}' 활성 참조 없음")

    # C9 backends.json 어댑터 레지스트리 스키마 (구조 + api.ref 파일 존재)
    raw = read(target, "_shared/backends.json")
    problems = _backends_problems(raw, flavor, target) if raw is not None else ["_shared/backends.json 없음"]
    check(not problems, f"C9 backends.json 스키마 (문제: {problems[0] if problems else '-'})")
    check((target / "_shared/adapters/call_worker.sh").is_file(),
          "C9b 디스패처 _shared/adapters/call_worker.sh 존재")

    # C10 knot 자동층(선택). 마커 부재 = 미설치 정상 PASS, 존재 시 짝·정본·중복 검사.
    k_ok, k_why = _knot_check(instr_txt)
    check(k_ok, f"C10 knot 관리블록 — {k_why}")

    # (구 C12 요금가드 배선 검증은 v3.2.0부터 loadout doctor 소관 — 정본 이관)

    # C13 지시-데이터 분리 규칙이 지침파일에 존재 (flavor별 marker — 상류 D11a)
    check(cfg["ids_marker"] in instr_txt,
          f"C13 지시-데이터 분리 규칙 ('{cfg['ids_marker']}' in {instr})")

    # C14 max_worker_calls soft gate — task.md 템플릿 + approval-policy 양쪽 (상류 D11d)
    task_tpl = read(target, "_templates/task.md") or ""
    policy = read(target, "_shared/approval-policy.md") or ""
    check(("max_worker_calls" in task_tpl) and ("max_worker_calls" in policy),
          "C14 max_worker_calls (task.md 템플릿 + approval-policy 양쪽)")

    # C15 claude 워커가 최상위 모델로 **명시 핀**됐는지 (별칭·host-default 금지).
    # 별칭은 조용히 뒤처지고(`opus` → 구세대로 해석된 실측 사례), host-default는 CLI 기본값에
    # 맡기는 것이라 최상위 보장이 안 된다. 모델 버전은 하드코딩하지 않는다 — 형태만 본다.
    c15_ok, c15_why = _claude_pin_ok(target, read(target, "_shared/backends.json"))
    check(c15_ok, f"C15 claude 워커 최상위 모델 명시 핀 {('— ' + c15_why) if not c15_ok else '(OK)'}")

    # C16 승인 게이트가 코드로 강제되는지 (D14). 판정기 존재 + 디스패처가 실제로 호출하는지까지.
    # 판정기만 깔리고 호출부가 없으면 게이트는 다시 문서 규약으로 되돌아간다.
    gate = read(target, "_shared/hooks/approval_gate.py") or ""
    dispatcher = read(target, "_shared/adapters/call_worker.sh") or ""
    c16_missing = []
    if "workers_approved" not in gate:
        c16_missing.append("판정기가 workers_approved를 보지 않음")
    if "approval_gate.py" not in dispatcher:
        c16_missing.append("디스패처가 게이트를 호출하지 않음")
    check(not c16_missing, f"C16 승인 게이트 기계적 강제 ({c16_missing[0] if c16_missing else 'OK'})")

    return results


_ALIAS_ONLY = {"opus", "sonnet", "haiku", "fable", "opusplan", "default", "host-default", "inherit"}


def _claude_pin_ok(target: Path, raw: str | None) -> tuple[bool, str]:
    """C15: claude 계열 워커의 모델이 전체 ID 명시 핀인지 검사(버전 무관).

    두 경로를 본다 — native 워커는 `.claude/agents/<role>.md` frontmatter가 정본이고,
    cli 워커는 backends.json의 `model` + `--model` 인자가 정본이다. 별칭(`opus` 등)이나
    `host-default`는 최상위 모델을 보장하지 않으므로 FAIL.
    """
    if raw is None:
        return False, "backends.json 없음"
    try:
        workers = (json.loads(raw).get("workers") or {})
    except Exception as e:  # noqa: BLE001
        return False, f"파싱 실패: {e}"

    found = False
    for role, w in workers.items():
        if not isinstance(w, dict):
            continue
        cli = w.get("cli") or {}
        native = w.get("native") or {}
        is_claude_cli = cli.get("command") == "claude"
        is_claude_native = bool(native) and "claude" in role
        if not (is_claude_cli or is_claude_native):
            continue
        found = True
        if is_claude_native:
            pin = native.get("model_alias")
            fm = read(target, f".claude/agents/{native.get('subagent_type', role)}.md") or ""
            m = re.search(r"(?m)^model:\s*(\S+)\s*$", fm)
            fm_pin = m.group(1) if m else None
            if fm_pin is None:
                return False, f"{role}: agent 정의에 model 필드 없음"
            if fm_pin in _ALIAS_ONLY:
                return False, f"{role}: agent 정의 model이 별칭({fm_pin}) — 전체 ID 핀 필요"
            if pin != fm_pin:
                return False, f"{role}: backends model_alias({pin}) != agent 정의({fm_pin})"
        else:
            pin = w.get("model")
            if pin in _ALIAS_ONLY or not isinstance(pin, str):
                return False, f"{role}: model이 별칭/기본값({pin}) — 전체 ID 핀 필요"
            args = cli.get("args_template") or []
            if "--model" not in args:
                return False, f"{role}: cli args_template에 --model 핀 없음"
            if args[args.index("--model") + 1 :][:1] != [pin]:
                return False, f"{role}: --model 인자가 선언된 model({pin})과 불일치"
    if not found:
        return False, "claude 계열 워커를 찾지 못함"
    return True, ""


_CALL_TYPES = {"native", "mcp", "cli", "api"}
_APPROVAL = {"worker", "orchestrator"}
_CAPTURE = {"orchestrator", "tool-return", "stdout", "envelope"}
_BRIEF_MODES = {"path", "content", "stdin", "file-arg"}
_CLI_ALLOWLIST = {"agy", "codex", "claude"}


def _backend_record_problems(rec: dict, where: str, target: Path, *, is_fallback: bool) -> list[str]:
    p: list[str] = []
    ct = rec.get("call_type")
    if ct not in _CALL_TYPES:
        return [f"{where}: call_type 무효({ct})"]
    if "model" not in rec:
        p.append(f"{where}: model 누락")
    if rec.get("approval_class") not in _APPROVAL:
        p.append(f"{where}: approval_class 무효")
    if rec.get("result_capture") not in _CAPTURE:
        p.append(f"{where}: result_capture 무효")
    if ct in ("cli", "api"):
        tmo = rec.get("timeout")
        if not isinstance(tmo, int) or tmo <= 0:
            p.append(f"{where}: timeout 양의정수 필수")
    if ct == "cli" and rec.get("brief_mode") not in _BRIEF_MODES:
        p.append(f"{where}: brief_mode 무효/누락(cli)")
    if ct == "native" and "native" not in rec:
        p.append(f"{where}: native 블록 누락")
    if ct == "mcp":
        if not rec.get("mcp", {}).get("tool"):
            p.append(f"{where}: mcp.tool 누락")
    if ct == "cli":
        cli = rec.get("cli", {})
        if cli.get("command") not in _CLI_ALLOWLIST:
            p.append(f"{where}: cli.command allowlist 위반({cli.get('command')})")
        if not isinstance(cli.get("args_template"), list):
            p.append(f"{where}: cli.args_template 배열 필수")
    if ct == "api":
        api = rec.get("api", {})
        ref = api.get("ref", "")
        if not ref.startswith("adapters/") or ".." in ref:
            p.append(f"{where}: api.ref는 adapters/ 내부·'..' 금지")
        elif not (target / "_shared" / ref).is_file():
            p.append(f"{where}: api.ref 파일 없음(_shared/{ref})")
        if api.get("brief_pass") not in {"arg1", "stdin", "env"}:
            p.append(f"{where}: api.brief_pass 무효/누락(arg1|stdin|env)")
    if not is_fallback:
        for i, fb in enumerate(rec.get("fallbacks", []) or []):
            p += _backend_record_problems(fb, f"{where}.fallback[{i}]", target, is_fallback=True)
    return p


def _gemini_policy_ok(raw: str | None) -> tuple[bool, str]:
    """C6: gemini 워커가 cli/agy + per-call `--model` 핀인지 레코드 직접 검사.

    특정 모델 버전을 하드코딩하지 않는다 — 그러면 모델 세대가 올라갈 때마다 이 검사가
    깨진다(실제로 3.1-pro-high 핀이 그랬다). 대신 버전 무관 불변조건을 본다:
    agy 백엔드인지, gemini 계열 모델인지, 선언된 `model`과 실제 `--model` 인자가
    일치하는지(둘이 어긋나면 문서·설정 드리프트).
    """
    if raw is None:
        return False, "backends.json 없음"
    try:
        g = (json.loads(raw).get("workers") or {}).get("gemini")
    except Exception as e:  # noqa: BLE001
        return False, f"파싱 실패: {e}"
    if not isinstance(g, dict):
        return False, "gemini 워커 없음"
    cli = g.get("cli") or {}
    if g.get("call_type") != "cli" or cli.get("command") != "agy":
        return False, "gemini call_type cli·command agy 아님"
    model = g.get("model")
    if not isinstance(model, str) or not model.startswith("gemini-"):
        return False, f"gemini model이 gemini-* 아님({model})"
    args = cli.get("args_template") or []
    if "--model" not in args:
        return False, "cli args_template에 per-call --model 핀 없음"
    if args[args.index("--model") + 1 :][:1] != [model]:
        return False, f"--model 인자가 선언된 model({model})과 불일치"
    return True, ""


def _backends_problems(raw: str, flavor: str, target: Path) -> list[str]:
    try:
        data = json.loads(raw)
    except Exception as e:  # noqa: BLE001
        return [f"JSON 파싱 실패: {e}"]
    if "mcp__gemini__gemini_" in raw:
        return ["폐기 도구 호출형 mcp__gemini__gemini_* 잔존"]
    p: list[str] = []
    if not data.get("schema_version"):
        p.append("schema_version 누락")
    if data.get("flavor") != flavor:
        p.append(f"flavor 불일치(파일={data.get('flavor')}, 기대={flavor})")
    workers = data.get("workers")
    if not isinstance(workers, dict) or not workers:
        return p + ["workers 비어있음"]
    for role, rec in workers.items():
        if not isinstance(rec, dict):
            p.append(f"{role}: 레코드 형식 오류"); continue
        p += _backend_record_problems(rec, role, target, is_fallback=False)
    return p


# 분리 레이아웃(#17066 대응): 플러그인 본체는 plugins/<name>/ 하위, 마켓 카탈로그는
# git 루트(.claude-plugin/marketplace.json + .agents/plugins/marketplace.json)에 있다.
PLUGIN_ROOT = SCRIPT_DIR.parents[2]   # generator → configure-multiagent → skills → 플러그인 루트
CATALOG_ROOT = SCRIPT_DIR.parents[4]  # git 루트 (카탈로그·front-page)


def _desc_text(rel: str, data: dict) -> str:
    """매니페스트의 사람용 서술 필드만 추출(name/url/keywords 제외 — flavor 광고 검사용.
    raw JSON 전체를 쓰면 URL·키워드의 우연한 substring으로 거짓 PASS 가능)."""
    parts: list[str] = []
    if data.get("description"):
        parts.append(str(data["description"]))
    iface = data.get("interface") or {}
    for k in ("shortDescription", "longDescription"):
        if iface.get(k):
            parts.append(str(iface[k]))
    for pl in data.get("plugins", []) or []:  # marketplace 항목
        if isinstance(pl, dict) and pl.get("description"):
            parts.append(str(pl["description"]))
    return " ".join(parts)


def _versions_with_holes(rel: str, data: dict) -> list:
    """매니페스트가 가진 version 목록(누락은 None으로 보존 — '존재'까지 검사)."""
    if rel.endswith("marketplace.json"):
        plugins = data.get("plugins") or []
        return [pl.get("version") if isinstance(pl, dict) else None for pl in plugins] or [None]
    return [data.get("version")]


def run_repo_checks(catalog: Path, plugin: Path) -> list[tuple[str, str]]:
    """플러그인 repo 자체(배포 표면) 점검 — 생성 타깃이 아니라 매니페스트·레이아웃.

    분리 레이아웃: 카탈로그(marketplace.json 2종)는 git 루트(catalog), 플러그인
    매니페스트(plugin.json 2종)·skills/ 는 plugins/<name>/(plugin) 하위.
    PASS/FAIL/WARN 3-state. 루트 plugin.json(Antigravity 호스트)은 로딩 경로
    미확정이라 부재 시 WARN(KNOWN_ISSUES KI-2). 머지 전 실설치로 검증."""
    out: list[tuple[str, str]] = []

    def emit(status: str, msg: str) -> None:
        out.append((status, msg))

    # 동봉 매니페스트(보장 호스트): Claude Code marketplace(루트 카탈로그)+plugin, Codex plugin.
    # 라벨은 git 루트 기준 상대경로 — 아래에서 catalog / rel 로 읽는다.
    mkt_rel = ".claude-plugin/marketplace.json"
    plugin_rels = [str((plugin / d / "plugin.json").relative_to(catalog))
                   for d in (".claude-plugin", ".codex-plugin")]
    manifests = [mkt_rel] + plugin_rels
    loaded: dict[str, dict] = {}
    bad: list[str] = []
    for rel in manifests:
        p = catalog / rel
        if not p.is_file():
            bad.append(f"{rel} 없음"); continue
        try:
            loaded[rel] = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            bad.append(f"{rel} JSON 파싱 실패({e})")
    # R1 구조까지: marketplace plugins[] 비어있지 않고 각 항목 name·source·version
    # (로컬 "./" source는 실제 폴더 존재까지), plugin.json은 name·version
    mkt = loaded.get(mkt_rel, {})
    mkt_plugins = mkt.get("plugins") or []
    if mkt_rel in loaded:
        if not mkt_plugins:
            bad.append("marketplace.plugins 비어있음")
        for i, pl in enumerate(mkt_plugins):
            miss = [k for k in ("name", "source", "version") if not (isinstance(pl, dict) and pl.get(k))]
            if miss:
                bad.append(f"marketplace.plugins[{i}] 필드 누락{miss}")
            src = pl.get("source") if isinstance(pl, dict) else None
            if isinstance(src, str) and src.startswith("./") and not (catalog / src).is_dir():
                bad.append(f"marketplace.plugins[{i}] source 폴더 없음({src})")
    for rel in plugin_rels:
        d = loaded.get(rel)
        if d is not None:
            miss = [k for k in ("name", "version") if not d.get(k)]
            if miss:
                bad.append(f"{rel} 필드 누락{miss}")
    emit("PASS" if not bad else "FAIL", f"R1 매니페스트 3종 valid+구조 ({bad[0] if bad else '-'})")

    # R1b Codex 카탈로그(.agents/plugins/marketplace.json) — Codex 호스트가 소비.
    # 스키마에 version 필드가 없어 R2(version 일관) 대상에서는 제외한다.
    ab: list[str] = []
    agents_cat = catalog / ".agents/plugins/marketplace.json"
    if not agents_cat.is_file():
        ab.append(".agents/plugins/marketplace.json 없음")
    else:
        try:
            apl = json.loads(agents_cat.read_text(encoding="utf-8")).get("plugins") or []
            if not apl:
                ab.append("plugins 비어있음")
            for i, pl in enumerate(apl):
                miss = [k for k in ("name", "source") if not (isinstance(pl, dict) and pl.get(k))]
                if miss:
                    ab.append(f"plugins[{i}] 필드 누락{miss}")
                src = pl.get("source") if isinstance(pl, dict) else None
                path = src.get("path") if isinstance(src, dict) else None
                if isinstance(path, str) and path.startswith("./") and not (catalog / path).is_dir():
                    ab.append(f"plugins[{i}] source.path 폴더 없음({path})")
        except Exception as e:  # noqa: BLE001
            ab.append(f"JSON 파싱 실패({e})")
    emit("PASS" if not ab else "FAIL", f"R1b Codex 카탈로그(.agents) 구조 ({ab[0] if ab else '-'})")

    # R2 version 존재 + 일관 (누락 None 도 실패 — discard 금지)
    allv = [v for rel in manifests if rel in loaded for v in _versions_with_holes(rel, loaded[rel])]
    holes = any(v is None for v in allv)
    distinct = sorted({v for v in allv if v is not None})
    r2_ok = bool(allv) and not holes and len(distinct) == 1
    why = "누락 있음" if holes else (f"불일치 {distinct}" if len(distinct) != 1 else distinct)
    emit("PASS" if r2_ok else "FAIL", f"R2 매니페스트 version 존재+일관 ({why})")

    # R3 공용 스킬 + frontmatter: 선두 --- 블록 안에 name·description
    skill = plugin / "skills/configure-multiagent/SKILL.md"
    skill_txt = skill.read_text(encoding="utf-8") if skill.is_file() else ""
    fm = re.match(r"^---\n(.*?)\n---\n", skill_txt, re.S)
    fm_body = fm.group(1) if fm else ""
    fm_ok = bool(re.search(r"^name:\s*\S", fm_body, re.M)) and \
        bool(re.search(r"^description:\s*\S", fm_body, re.M))
    emit("PASS" if skill.is_file() and fm_ok else "FAIL",
         "R3 SKILL.md frontmatter(--- 블록 내 name·description)")

    # R4 모든 템플릿 flavor를 광고(F2 회귀 가드) — 파일별·서술필드별·word-boundary.
    #    raw JSON blob 합본 금지(파일간 가림·URL substring 거짓 PASS 방지).
    tdir = SCRIPT_DIR / "templates"
    if not tdir.is_dir():
        emit("FAIL", "R4 generator/templates 디렉토리 없음")
    else:
        tmpl_flavors = sorted(d.name for d in tdir.iterdir() if d.is_dir())
        sources: dict[str, str] = {rel: _desc_text(rel, loaded[rel]) for rel in manifests if rel in loaded}
        sources["SKILL.md"] = skill_txt
        gaps: list[str] = []
        for src, text in sources.items():
            for fl in tmpl_flavors:
                if not re.search(rf"\b{re.escape(fl)}\b", text):
                    gaps.append(f"{src}:{fl}")
        emit("PASS" if not gaps else "FAIL",
             f"R4 flavor {tmpl_flavors} 전부 각 매니페스트/스킬 서술에 광고 (누락: {gaps or '-'})")

    # R5 루트 plugin.json(Antigravity 호스트) — 로딩 경로 미확정이라 부재 시 WARN
    emit("PASS" if (catalog / "plugin.json").is_file() else "WARN",
         "R5 루트 plugin.json (Antigravity 호스트; 부재 시 KI-2 — 머지 전 실설치 검증)")

    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="생성된 MultiAgent 시스템 / 플러그인 repo 자가점검")
    ap.add_argument("--flavor", choices=tuple(FLAVOR), help="생성 타깃 점검 (--repo-check 시 불요)")
    ap.add_argument("--target", help="설치 대상 폴더 (--repo-check 시 불요)")
    ap.add_argument("--repo-check", action="store_true",
                    help="생성 타깃이 아니라 플러그인 repo 자체(매니페스트·레이아웃) 점검")
    args = ap.parse_args()

    if args.repo_check:
        rresults = run_repo_checks(CATALOG_ROOT, PLUGIN_ROOT)
        print(f"  validate(repo): {CATALOG_ROOT} (plugin: {PLUGIN_ROOT.relative_to(CATALOG_ROOT)})")
        failed = warned = 0
        for status, msg in rresults:
            print(f"   [{status}] {msg}")
            failed += status == "FAIL"
            warned += status == "WARN"
        if failed:
            print(f"\n  {failed}개 FAIL — 배포 표면이 불완전합니다.")
            sys.exit(1)
        tail = f" (WARN {warned}개)" if warned else ""
        print(f"\n  repo 점검 PASS ({len(rresults)}개){tail}.")
        return

    if not args.flavor or not args.target:
        sys.exit("[error] --flavor 와 --target 필요 (또는 --repo-check)")

    target = Path(args.target).expanduser().resolve()
    if not target.is_dir():
        sys.exit(f"[error] target 폴더 없음: {target}")

    results = run_checks(target, args.flavor)
    print(f"  validate: flavor={args.flavor} target={target}")
    failed = 0
    for ok, msg in results:
        print(f"   [{'PASS' if ok else 'FAIL'}] {msg}")
        failed += not ok
    if failed:
        print(f"\n  {failed}개 FAIL — 생성 결과가 불완전합니다.")
        sys.exit(1)
    print(f"\n  전부 PASS ({len(results)}개).")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""D: libexec 디스패처 — tests/dispatcher/* 핵심 케이스 이식(임시파일 정리·빈 출력 error·override·inline 제한·
폴백·timeout·가드·게이트 배선+원장·mcp 건너뜀·codex git 플래그) + CRLF·대용량 envelope(현장 패치)."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import *  # noqa: E402,F401,F403
from _lib import DISPATCHER, PLUGIN, check, clean_env, envelope, fake_bin, finish, make_root, make_task, tmp_count  # noqa: E402


def new_root(tmp: Path, name: str, workers: dict) -> tuple[Path, Path]:
    root = make_root(tmp, name)
    (root / "_local").mkdir()
    (root / "_local" / "backends.override.json").write_text(json.dumps({"workers": workers}, ensure_ascii=False), encoding="utf-8")
    bin_ = tmp / f"{name}-bin"
    bin_.mkdir()
    return root, bin_


def dispatch(root: Path, bin_: Path, role: str, brief: Path, env: dict | None = None, tmpdir: Path | None = None):
    e = clean_env(env)
    e["PATH"] = f"{bin_}:{e.get('PATH', '')}"
    e["MULTIAGENT_ROOT"] = str(root)
    e["MULTIAGENT_SKIP_APPROVAL_GATE"] = e.get("MULTIAGENT_SKIP_APPROVAL_GATE", "1")  # 게이트는 별도 케이스에서 본다
    if tmpdir is not None:
        e["TMPDIR"] = str(tmpdir)
    return subprocess.run(["bash", str(DISPATCHER), role, str(brief)], capture_output=True, text=True, env=e)


CLI = lambda cmd, args, **kw: {"call_type": "cli", "model": kw.pop("model", "m"), "brief_mode": kw.pop("brief_mode", "path"), "timeout": kw.pop("timeout", 10),  # noqa: E731
                              "cli": {"command": cmd, "args_template": args}, **kw}


def test_core(tmp: Path) -> None:
    print("D1 폴백·timeout·빈 출력·mcp 건너뜀")
    root, bin_ = new_root(tmp, "d1", {
        "t": {**CLI("agy", ["-p", "@brief"]), "fallbacks": [CLI("claude", ["-p", "@brief"], model="fb")]},
        "nofb": CLI("agy", ["-p", "@brief"]),
        "slow": CLI("agy", ["-p", "@brief"], timeout=1),
        "m": {"call_type": "mcp", "model": "primary", "mcp": {"tool": "mcp__x__y", "args_template": {}}, "fallbacks": [CLI("claude", ["-p", "@brief"], model="fb")]},
        "m0": {"call_type": "mcp", "model": "primary", "mcp": {"tool": "mcp__x__y", "args_template": {}}},
    })
    brief = root / "brief.txt"
    brief.write_text("brief\n", encoding="utf-8")
    fake_bin(bin_, "agy", "echo fake-agy-out\nexit 1\n")
    fake_bin(bin_, "claude", "echo fake-claude-out\nexit 0\n")
    r = dispatch(root, bin_, "t", brief)
    e = envelope(r)
    check("primary 실패 → 폴백 성공: exit 0, fallback_used, model=fb, status ok", r.returncode == 0 and e.get("fallback_used") is True and e.get("model") == "fb" and e.get("status") == "ok", r.stdout + r.stderr)
    r = dispatch(root, bin_, "nofb", brief)
    e = envelope(r)
    check("폴백 없음 + 실패 → exit 비0, 유효 envelope status=error", r.returncode != 0 and e.get("status") == "error" and e.get("exit_code") == 1, r.stdout)
    fake_bin(bin_, "agy", "sleep 3\necho late\nexit 0\n")
    r = dispatch(root, bin_, "slow", brief)
    e = envelope(r)
    check("timeout 초과 → status=timeout exit_code=124", e.get("status") == "timeout" and e.get("exit_code") == 124, r.stdout)
    fake_bin(bin_, "agy", 'printf "  \\n\\t\\n"\nexit 0\n')
    r = dispatch(root, bin_, "t", brief)
    e = envelope(r)
    check("exit 0 + 빈 stdout → error(empty_output) → 폴백", r.returncode == 0 and e.get("fallback_used") is True and e.get("model") == "fb", r.stdout)
    r = dispatch(root, bin_, "nofb", brief)
    e = envelope(r)
    check("빈 출력 + 폴백 없음 → status=error, 사유 empty_output, 워커 exit_code 0 보존", r.returncode != 0 and e.get("status") == "error" and "empty_output" in e.get("stderr_sanitized", "") and e.get("exit_code") == 0, r.stdout)
    fake_bin(bin_, "agy", "echo ok\nexit 0\n")
    r = dispatch(root, bin_, "m", brief)
    e = envelope(r)
    check("mcp primary 건너뜀 → skipped_primary=mcp + 폴백 실행", r.returncode == 0 and e.get("skipped_primary") == "mcp" and e.get("model") == "fb", r.stdout)
    r = dispatch(root, bin_, "m0", brief)
    e = envelope(r)
    check("mcp primary + 폴백 없음 → exit 1, 유효 envelope, fallback_used=false", r.returncode == 1 and e.get("status") == "error" and e.get("fallback_used") is False, r.stdout)


def test_guards(tmp: Path) -> None:
    print("D2 가드 — usage/'..'/role/allowlist/api.ref/루트 없음")
    root, bin_ = new_root(tmp, "d2", {
        "t": CLI("agy", ["@brief"]),
        "bad": CLI("rm", ["-rf", "@brief"]),
        "api-bad": {"call_type": "api", "model": "a", "api": {"ref": "adapters/../etc", "required_env": []}},
        "api-out": {"call_type": "api", "model": "a", "api": {"ref": "/tmp/x.sh"}},
        "api-env": {"call_type": "api", "model": "a", "api": {"ref": "libexec/gemini_api.sh", "required_env": ["MAH_TEST_NO_SUCH_ENV"]}},
    })
    brief = root / "brief.txt"
    brief.write_text("brief\n", encoding="utf-8")
    fake_bin(bin_, "agy", "echo ok\n")
    r = subprocess.run(["bash", str(DISPATCHER)], capture_output=True, text=True, env=clean_env())
    check("인자 없음 → exit 64", r.returncode == 64)
    check("brief '..' 성분 → exit 6", dispatch(root, bin_, "t", root / ".." / "x").returncode == 6)
    (root / "v1..2-plan").mkdir()
    (root / "v1..2-plan" / "brief.txt").write_text("b", encoding="utf-8")
    check("'v1..2-plan' 폴더명은 통과", dispatch(root, bin_, "t", root / "v1..2-plan" / "brief.txt").returncode == 0)
    check("미정의 role → exit 2", dispatch(root, bin_, "nope", brief).returncode == 2)
    r = dispatch(root, bin_, "bad", brief)
    check("allowlist 밖 명령 → exit 비0 + 유효 error envelope + stderr allowlist", r.returncode != 0 and envelope(r).get("status") == "error" and "allowlist" in r.stderr, r.stderr)
    r = dispatch(root, bin_, "api-bad", brief)
    check("api.ref '..' → 거부(7)", r.returncode != 0 and envelope(r).get("exit_code") == 7, r.stdout)
    r = dispatch(root, bin_, "api-out", brief)
    check("api.ref libexec/adapters 밖 → 거부(7)", envelope(r).get("exit_code") == 7, r.stdout)
    r = dispatch(root, bin_, "api-env", brief)
    check("api required_env 없음 → error envelope(4), 스크립트 미실행", envelope(r).get("exit_code") == 4 and "필수 env" in envelope(r).get("stderr_sanitized", ""), r.stdout)
    e = clean_env()
    e["PATH"] = f"{bin_}:{e['PATH']}"
    (tmp / "brief-outside.txt").write_text("b", encoding="utf-8")
    r = subprocess.run(["bash", str(DISPATCHER), "t", str(tmp / "brief-outside.txt")], capture_output=True, text=True, env=e)
    check("MULTIAGENT_ROOT 없음 + brief가 루트 밖 → exit 3(루트 아님)", r.returncode == 3 and "루트" in r.stderr, r.stderr)
    r = subprocess.run(["bash", str(DISPATCHER), "t", str(brief)], capture_output=True, text=True, env={**e, "MULTIAGENT_SKIP_APPROVAL_GATE": "1"})
    check("MULTIAGENT_ROOT 없음 + brief가 루트 안 → brief 경로에서 루트 탐지해 실행", r.returncode == 0 and envelope(r).get("status") == "ok", r.stderr)


def test_override_and_codex(tmp: Path) -> None:
    print("D3 오버라이드 적용·codex git 플래그·CRLF·대용량 envelope")
    root, bin_ = new_root(tmp, "d3", {
        "gemini": {"model": "new-pin", "cli": {"args_template": ["--model", "@model", "--prompt", "@brief_content"]}},
        "codex-critic": None,
        "custom": {**CLI("agy", ["--custom", "@brief_content"], brief_mode="content")},
        "c": CLI("codex", ["exec", "@brief_content"], brief_mode="content"),
        "c2": CLI("codex", ["exec", "--skip-git-repo-check", "@brief_content"], brief_mode="content"),
        "big": CLI("agy", ["-p", "@brief"]),
    })
    brief = root / "brief.md"
    brief.write_text("BRIEF-BODY\n", encoding="utf-8")
    fake_bin(bin_, "agy", 'echo "ARGS: $*"\necho "PWD: $PWD"\n')
    fake_bin(bin_, "codex", 'echo "ARGS: $*"\n')
    r = dispatch(root, bin_, "gemini", brief)
    out = envelope(r).get("stdout", "")
    check("오버라이드: 핀 교체가 실제 인자에 도달(@model → new-pin)", "--model new-pin" in out and envelope(r).get("model") == "new-pin", r.stdout + r.stderr)
    check("오버라이드에 없는 키(cwd_policy isolated_tmp) 보존 — PWD가 루트가 아님", "PWD: " in out and f"PWD: {root}" not in out and f"PWD: {root.resolve()}" not in out, out)
    check("null로 지운 role → exit 2", dispatch(root, bin_, "codex-critic", brief).returncode == 2)
    r = dispatch(root, bin_, "custom", brief)
    check("커스텀 role 호출 가능", r.returncode == 0 and "--custom BRIEF-BODY" in envelope(r).get("stdout", ""), r.stdout)
    r = dispatch(root, bin_, "c", brief, env={"MULTIAGENT_CODEX_SKIP_GIT": "1"})
    check("codex 옵트아웃 → exec 뒤 --skip-git-repo-check 주입", "exec --skip-git-repo-check" in envelope(r).get("stdout", ""), r.stdout)
    r = dispatch(root, bin_, "c", brief)
    check("codex 기본(git 있음) → 플래그 없음", "--skip-git-repo-check" not in envelope(r).get("stdout", ""), r.stdout)
    r = dispatch(root, bin_, "c2", brief, env={"MULTIAGENT_CODEX_SKIP_GIT": "1"})
    check("템플릿에 이미 있으면 1회만", envelope(r).get("stdout", "").count("--skip-git-repo-check") == 1, r.stdout)
    # CRLF: jq가 CR을 내는 환경을 흉내 — args_template 값 자체에 \r 을 넣어도 인자에서 제거된다
    (root / "_local" / "backends.override.json").write_text(json.dumps({"workers": {
        "c": CLI("codex", ["exec", "-m\r", "x\r", "@brief_content"], brief_mode="content")}}), encoding="utf-8")
    r = dispatch(root, bin_, "c", brief)
    check("인자 속 CR 제거(현장 CRLF 패치)", "\r" not in envelope(r).get("stdout", "") and "-m x" in envelope(r).get("stdout", ""), repr(envelope(r).get("stdout")))
    # 대용량 stdout(≥ ARG_MAX): printf|jq 파이프라 envelope가 살아남는다
    (root / "_local" / "backends.override.json").write_text(json.dumps({"workers": {"big": CLI("agy", ["-p", "@brief"])}}), encoding="utf-8")
    fake_bin(bin_, "agy", "head -c 1500000 /dev/zero | tr '\\0' 'A'\necho\n")
    r = dispatch(root, bin_, "big", brief)
    e = envelope(r)
    check("1.5MB stdout → 유효 envelope(ARG_MAX 회피 패치)", r.returncode == 0 and e.get("status") == "ok" and len(e.get("stdout", "")) >= 1500000, r.stderr[:200])


def test_inline_and_tmp(tmp: Path) -> None:
    print("D4 @inline 전개·루트 밖 거부·임시파일 정리")
    root, bin_ = new_root(tmp, "d4", {
        "w": CLI("agy", ["--prompt", "@brief_content"], brief_mode="content", cwd_policy="isolated_tmp"),
        "slow": CLI("claude", ["--prompt", "@brief_content"], brief_mode="content", cwd_policy="isolated_tmp", timeout=30),
    })
    fake_bin(bin_, "agy", 'printf "%s" "$*"\n')
    fake_bin(bin_, "claude", "sleep 3\necho done\n")
    (root / "fact.md").write_text("SECRET-TOKEN-XYZ 는 이 파일에만 있다\n", encoding="utf-8")
    (root / "b-marker.md").write_text(f"질문에 답하라\n@inline: {root}/fact.md\n끝\n", encoding="utf-8")
    r = dispatch(root, bin_, "w", root / "b-marker.md")
    out = envelope(r).get("stdout", "")
    check("마커 brief → 전문이 프롬프트에 도달 + INLINE 헤더 + 마커 치환", r.returncode == 0 and "SECRET-TOKEN-XYZ" in out and "=== INLINE:" in out and "@inline:" not in out, r.stdout + r.stderr)
    (root / "b-plain.md").write_text("PLAIN-ONLY\n", encoding="utf-8")
    r = dispatch(root, bin_, "w", root / "b-plain.md")
    check("마커 없음 → 원문 그대로, INLINE 섹션 없음", "PLAIN-ONLY" in envelope(r).get("stdout", "") and "=== INLINE:" not in envelope(r).get("stdout", ""))
    (root / "b-missing.md").write_text(f"@inline: {root}/no-such.md\n", encoding="utf-8")
    r = dispatch(root, bin_, "w", root / "b-missing.md")
    check("인라인 대상 없음 → exit 6 + 사유", r.returncode == 6 and "인라인" in r.stderr, r.stderr)
    outside = tmp / "outside"
    outside.mkdir()
    (outside / "leak.md").write_text("OUTSIDE-SECRET\n", encoding="utf-8")
    (root / "b-outside.md").write_text(f"@inline: {outside}/leak.md\n", encoding="utf-8")
    r = dispatch(root, bin_, "w", root / "b-outside.md")
    check("루트 밖 대상 → 거부(exit 6, 전개기 8), 내용 미전개", r.returncode == 6 and "하네스 루트 밖" in r.stderr and "OUTSIDE-SECRET" not in r.stdout, r.stderr)
    r = subprocess.run(["bash", str(PLUGIN / "libexec" / "expand_brief.sh"), str(root / "b-outside.md")], capture_output=True, text=True, env={**clean_env(), "MULTIAGENT_ROOT": str(root)})
    check("expand_brief.sh 단독 exit 8", r.returncode == 8)
    r = subprocess.run(["bash", str(PLUGIN / "libexec" / "expand_brief.sh"), str(root / "b-marker.md")], capture_output=True, text=True, env=clean_env())
    check("expand_brief.sh MULTIAGENT_ROOT 없음 → brief 경로에서 루트 탐지", r.returncode == 0 and "SECRET-TOKEN-XYZ" in r.stdout, r.stderr)
    os.symlink(outside / "leak.md", root / "link.md")
    (root / "b-link.md").write_text(f"@inline: {root}/link.md\n", encoding="utf-8")
    check("밖을 가리키는 심링크 → 거부", dispatch(root, bin_, "w", root / "b-link.md").returncode == 6)
    r = dispatch(root, bin_, "w", root / "b-outside.md", env={"MULTIAGENT_INLINE_ALLOW": f"/nonexistent:{outside.resolve()}"})
    check("MULTIAGENT_INLINE_ALLOW 접두사 → 전개 허용", r.returncode == 0 and "OUTSIDE-SECRET" in envelope(r).get("stdout", ""), r.stderr)
    r = dispatch(root, bin_, "w", root / "b-marker.md", env={"EXPAND_BRIEF_MAX_BYTES": "5"})
    check("총량 초과 → exit 6(전개기 7)", r.returncode == 6 and "총량" in r.stderr, r.stderr)

    fresh = tmp / "fresh-tmp"
    fresh.mkdir()
    r = dispatch(root, bin_, "w", root / "b-marker.md", tmpdir=fresh)
    check("정상 호출 후 전용 TMPDIR 잔재 0", r.returncode == 0 and not any(fresh.iterdir()), str(list(fresh.iterdir())))
    fresh2 = tmp / "fresh-tmp2"
    fresh2.mkdir()
    e = clean_env({"TMPDIR": str(fresh2), "MULTIAGENT_ROOT": str(root), "MULTIAGENT_SKIP_APPROVAL_GATE": "1"})
    e["PATH"] = f"{bin_}:{e['PATH']}"
    p = subprocess.Popen(["bash", str(DISPATCHER), "slow", str(root / "b-plain.md")], env=e, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    p.send_signal(signal.SIGTERM)
    rc = p.wait(timeout=15)
    # trap이 정리 후 TERM을 재전달해 시그널로 죽는다 — Popen.wait는 -15, 셸은 143으로 본다
    check("TERM → 시그널 종료(-15/143) + TMPDIR 잔재 0", rc in (143, -15) and not any(fresh2.iterdir()), f"{rc} {list(fresh2.iterdir())}")


def test_gate_wiring(tmp: Path) -> None:
    print("D5 게이트 배선 + 원장(디스패처 경로) — 승인·거부·예산·우회·작업 폴더 밖")
    root, bin_ = new_root(tmp, "d5", {"gemini": CLI("agy", ["--prompt", "@brief_content"], brief_mode="content", cwd_policy="isolated_tmp")})
    fake_bin(bin_, "agy", "echo ok\n")
    t = make_task(root, "t1", "workers_approved: []\nmax_worker_calls: 2\n")
    brief = t / "workers" / "gemini" / "brief.md"
    ledger = t / "workers" / ".calls.log"
    g = {"MULTIAGENT_SKIP_APPROVAL_GATE": "0"}
    r = dispatch(root, bin_, "gemini", brief, env=g)
    check("미승인 → exit 9 + 사유, 원장 미기록", r.returncode == 9 and "workers_approved" in r.stderr and not ledger.exists(), r.stderr)
    (t / "task.md").write_text("workers_approved:\n  - worker: gemini\nmax_worker_calls: 2\n", encoding="utf-8")
    r = dispatch(root, bin_, "gemini", brief, env=g)
    lines = ledger.read_text(encoding="utf-8").splitlines()
    check("승인 → exit 0 + 원장 1줄(ISO·role·dispatcher·키)", r.returncode == 0 and len(lines) == 1 and lines[0].split("\t")[1:3] == ["gemini", "dispatcher"] and len(lines[0].split("\t")) == 4, str(lines))
    check("2번째 호출 허용(1/2)", dispatch(root, bin_, "gemini", brief, env=g).returncode == 0)
    r = dispatch(root, bin_, "gemini", brief, env=g)
    check("3번째: 원장 2줄 = 예산 소진 → exit 9", r.returncode == 9 and "예산 소진" in r.stderr and len(ledger.read_text(encoding="utf-8").splitlines()) == 2)
    r = dispatch(root, bin_, "gemini", brief, env={"MULTIAGENT_SKIP_APPROVAL_GATE": "1"})
    check("우회 스위치 → exit 0 + 경고 + 원장 기록(3줄)", r.returncode == 0 and "우회" in r.stderr and len(ledger.read_text(encoding="utf-8").splitlines()) == 3)
    check("디스패처 원장 키는 호출마다 다르다", len({l.split("\t")[3] for l in ledger.read_text(encoding="utf-8").splitlines()}) == 3)
    (root / "loose.md").write_text("b", encoding="utf-8")
    dispatch(root, bin_, "gemini", root / "loose.md", env={"MULTIAGENT_SKIP_APPROVAL_GATE": "1"})
    check("작업 폴더 밖 brief → 루트에 원장 없음", not (root / "workers").exists())
    # hook(Bash mah call)과 디스패처가 한 호출을 이중 기록하지 않는다 — hook은 Bash를 기록하지 않음(test_gate A5) + 여기 디스패처 1회
    (t / "task.md").write_text("workers_approved:\n  - worker: gemini\nmax_worker_calls: 9\n", encoding="utf-8")
    before = len(ledger.read_text(encoding="utf-8").splitlines())
    from _lib import approval, bash, is_silent  # noqa: E402
    r = approval(root, bash("mah call gemini tasks/t1/workers/gemini/brief.md", root))
    r2 = dispatch(root, bin_, "gemini", brief, env=g)
    after = len(ledger.read_text(encoding="utf-8").splitlines())
    check("hook(허용) + 디스패처 = 원장 +1 (이중 기록 없음)", is_silent(r) and r2.returncode == 0 and after == before + 1, f"{before}->{after}")


def main() -> int:
    before = tmp_count()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        test_core(tmp)
        test_guards(tmp)
        test_override_and_codex(tmp)
        test_inline_and_tmp(tmp)
        test_gate_wiring(tmp)
    check("시스템 임시폴더 잔재 없음", tmp_count() == before)
    return finish()


if __name__ == "__main__":
    sys.exit(main())

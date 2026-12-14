#!/usr/bin/env python3
"""L: CLI 스모크 — bin/mah 심링크 경유·공백 경로, root/config show/task new(한글)/call(가짜 워커)/export(임시 볼트),
명령 동적 등록, 루트 없음 exit 3, python3 없음 exit 127."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import *  # noqa: E402,F401,F403
from _lib import CLI_PY, MAH_BIN, PLUGIN, check, clean_env, envelope, fake_bin, finish, mah, make_root, tmp_count  # noqa: E402


def test_cli(tmp: Path) -> None:
    print("L1 bin/mah shim — 심링크·공백 경로·python3 부재")
    linkdir = tmp / "bin dir with space"
    linkdir.mkdir()
    link = linkdir / "mah"
    link.symlink_to(MAH_BIN)
    link2 = tmp / "mah-rel"
    os.symlink(os.path.relpath(link, tmp), link2)  # 상대 심링크 → 심링크 체인
    root = make_root(tmp, "루트 폴더/with space & 'q'")
    r = mah(["--version"], root, exe=link)
    check("심링크 경유 --version", r.returncode == 0 and r.stdout.strip() == "4.0.0", r.stdout + r.stderr)
    r = mah(["root"], root / "x" if (root / "x").mkdir() is None else root, exe=link2)
    check("상대 심링크 체인 + 하위 폴더에서 mah root", r.returncode == 0 and r.stdout.strip() == str(root.resolve()), r.stdout + r.stderr)
    r = mah(["help"], root)
    check("help에 동적 등록된 명령 전부", r.returncode == 0 and all(n in r.stdout for n in ("root", "config", "call", "task", "export")), r.stdout)
    r = mah(["nope"], root)
    check("알 수 없는 명령 → exit 2", r.returncode == 2)
    r = subprocess.run(["sh", str(MAH_BIN), "root"], capture_output=True, text=True, env=clean_env(), cwd=str(root))
    check("sh bin/mah(비실행 호출) 도 동작", r.returncode == 0 and r.stdout.strip() == str(root.resolve()), r.stderr)
    # PATH 경유(이름만으로 실행) — $0에 슬래시 없음
    r = subprocess.run(["mah", "root"], capture_output=True, text=True, env={**clean_env(), "PATH": f"{linkdir}:{os.environ.get('PATH', '')}"}, cwd=str(root))
    check("PATH 경유(이름만) 실행", r.returncode == 0 and r.stdout.strip() == str(root.resolve()), r.stderr)
    # python3 없음 → 127 + 사유
    emptybin = tmp / "nopython"
    emptybin.mkdir()
    for tool in ("sh", "readlink", "dirname", "pwd"):
        src = shutil.which(tool)
        if src:
            os.symlink(src, emptybin / tool)
    r = subprocess.run([str(link), "root"], capture_output=True, text=True, env={"PATH": str(emptybin), "HOME": str(tmp)}, cwd=str(root))
    check("python3 없음 → exit 127 + 사유", r.returncode == 127 and "python3" in r.stderr, f"{r.returncode} {r.stderr}")

    print("L2 명령 동적 등록 — commands/<name>.py 추가만으로 명령 생성")
    extra = PLUGIN / "lib" / "mah" / "commands" / "zz_probe_tmp.py"
    try:
        extra.write_text('HELP = "probe"\n\ndef run(argv):\n    print("probe-ok", argv)\n    return 7\n', encoding="utf-8")
        r = mah(["zz_probe_tmp", "a", "b"], root)
        check("새 파일 추가 → 명령 등록·실행·종료코드 전달", r.returncode == 7 and "probe-ok ['a', 'b']" in r.stdout, r.stdout + r.stderr)
        r = mah(["help"], root)
        check("help에 새 명령·HELP 노출", "zz_probe_tmp" in r.stdout and "probe" in r.stdout)
    finally:
        extra.unlink()
        shutil.rmtree(PLUGIN / "lib" / "mah" / "commands" / "__pycache__", ignore_errors=True)
    r = mah(["zz_probe_tmp"], root)
    check("파일 제거 후 명령 사라짐", r.returncode == 2)

    print("L3 루트 없음 → exit 3, task new, call, export")
    nowhere = tmp / "nowhere"
    nowhere.mkdir()
    for args in (["root"], ["config", "show"], ["task", "new", "x"], ["export", "x"], ["call", "gemini", "b.md"]):
        r = mah(args, nowhere)
        check(f"루트 없음: mah {' '.join(args)} → exit 3 + mah init 안내", r.returncode == 3 and "mah init" in r.stderr, f"{r.returncode} {r.stderr}")
    (nowhere / "b.md").write_text("b", encoding="utf-8")
    r = mah(["call", "gemini", str(nowhere / "b.md")], nowhere)
    check("call: brief가 루트 밖 → exit 3", r.returncode == 3)

    r = mah(["task", "new", "20261214-한글-작업명"], root)
    t = root / "tasks" / "20261214-한글-작업명"
    check("task new(한글) → 폴더·3파일·workers/", r.returncode == 0 and all((t / f).is_file() for f in ("task.md", "context.md", "log.md")) and (t / "workers").is_dir(), r.stderr)
    check("task.md가 템플릿과 동일", (t / "task.md").read_bytes() == (PLUGIN / "templates" / "task.md").read_bytes())
    r = mah(["task", "new", "20261214-한글-작업명"], root)
    check("이미 있으면 거부(exit 1)", r.returncode == 1 and "이미" in r.stderr)
    for bad in ("a/b", "..", "x..y", ".hidden", "a b"):
        r = mah(["task", "new", bad], root)
        check(f"부적합 task명 거부: {bad!r}", r.returncode == 2, r.stderr)
    r = mah(["task", "new", "elsewhere", "--root", str(root)], nowhere)
    check("--root 명시로 루트 밖 cwd에서도 생성", r.returncode == 0 and (root / "tasks" / "elsewhere" / "task.md").is_file(), r.stderr)

    bin_ = tmp / "fakebin"
    fake_bin(bin_, "agy", 'echo "ARGS: $*"\n')
    (t / "workers" / "gemini").mkdir()
    (t / "workers" / "gemini" / "brief.md").write_text("질문\n", encoding="utf-8")
    r = mah(["call", "gemini", "tasks/20261214-한글-작업명/workers/gemini/brief.md"], root, path_prefix=bin_)
    check("call 미승인 → exit 9", r.returncode == 9 and "workers_approved" in r.stderr, r.stderr)
    (t / "task.md").write_text("workers_approved:\n  - worker: gemini\nmax_worker_calls: 2\n", encoding="utf-8")
    r = mah(["call", "gemini", "20261214-한글-작업명/workers/gemini/brief.md"], root / "tasks", path_prefix=bin_)
    e = envelope(r)
    check("call 승인(가짜 agy, 하위 폴더 cwd) → envelope ok", r.returncode == 0 and e.get("status") == "ok" and "--prompt 질문" in e.get("stdout", ""), r.stdout + r.stderr)
    ledger = t / "workers" / ".calls.log"
    check("call → 원장 1줄(dispatcher)", ledger.is_file() and "\tdispatcher\t" in ledger.read_text(encoding="utf-8"))

    vault = tmp / "vault"
    (vault / "inbox" / "notes").mkdir(parents=True)
    (t / "workers" / "gemini" / "result.md").write_text("결과 본문\n", encoding="utf-8")
    r = mah(["export", "20261214-한글-작업명", "--vault", str(vault), "--domain", "proj"], root)
    note = vault / "inbox" / "notes" / "proj" / "harness_20261214-한글-작업명.md"
    check("export → inbox/notes/<domain> 자동 생성(현장 패치) + 노트 생성", r.returncode == 0 and note.is_file(), r.stdout + r.stderr)
    check("노트에 harness_root·결과 본문", note.is_file() and f"harness_root: {root.resolve()}" in note.read_text(encoding="utf-8") and "결과 본문" in note.read_text(encoding="utf-8"))
    (root / "_local").mkdir(exist_ok=True)
    (root / "_local" / "vault.config").write_text(f"vault={vault}\ndomain=fromcfg\n", encoding="utf-8")
    r = mah(["export", "20261214-한글-작업명"], root)
    check("_local/vault.config(vault·domain) 적용", r.returncode == 0 and (vault / "inbox/notes/fromcfg/harness_20261214-한글-작업명.md").is_file(), r.stdout + r.stderr)
    r = mah(["export", "20261214-한글-작업명", "--dry-run"], root)
    check("export --dry-run exit 0 + 본문 출력", r.returncode == 0 and "harness_task: tasks/20261214-한글-작업명" in r.stdout, r.stderr)
    r = mah(["export", "../etc", "--vault", str(vault)], root)
    check("export task명 traversal 거부", r.returncode != 0)
    r = subprocess.run([sys.executable, "-I", str(CLI_PY), "root"], capture_output=True, text=True, env=clean_env(), cwd=str(root))
    check("cli.py를 -I로 직접 실행해도 임포트 동작", r.returncode == 0 and r.stdout.strip() == str(root.resolve()), r.stderr)


def main() -> int:
    before = tmp_count()
    with tempfile.TemporaryDirectory() as d:
        test_cli(Path(d))
    check("시스템 임시폴더 잔재 없음", tmp_count() == before)
    return finish()


if __name__ == "__main__":
    sys.exit(main())

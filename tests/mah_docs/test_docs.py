#!/usr/bin/env python3
"""plugins/mah 문서 계층 검사. 표준 라이브러리만 사용, 단독 실행 가능.

    python3 tests/mah_docs/test_docs.py             # 검사. 실패 시 exit 1
    python3 tests/mah_docs/test_docs.py --selftest  # 위반 사본 6종이 각각 FAIL로 잡히는지 확인

검사 항목
  C1  skills/*/SKILL.md: 500줄 미만, frontmatter에 name·description, description 1,000자 이하
  C2  block/managed-block.md: `<!-- mah:start`로 시작, `<!-- mah:end -->`로 끝, 30줄 이하
  C3  skills/** agents/** templates/** block/**: 모델 ID 정규식 0건
  C4  agents/*.md frontmatter: `model:` 키 없음
  C5  폐기 경로 문자열 0건
  C6  orchestrate SKILL.md가 언급하는 references/<파일> 전부 존재, references/ 전 파일이 SKILL.md 색인에 등장
"""
import re
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLUGIN_REL = Path("plugins/mah")

MODEL_ID_RE = re.compile(r"claude-(fable|opus|sonnet|haiku|mythos)-[0-9]|gemini-[0-9]|gpt-[0-9]")
DEPRECATED = ["_shared/adapters/call_worker.sh", "check-invariants.sh", "VSCodeWorkspace"]
SCAN_DIRS = ["skills", "agents", "templates", "block"]


def frontmatter(text):
    """'---' 펜스 사이의 줄을 dict로. 펜스가 없으면 None."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    fm = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fm
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$", line)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return None  # 닫는 펜스 없음


def run_checks(root):
    """root 아래 plugins/mah를 검사해 실패 메시지 목록을 돌려준다(빈 목록 = PASS)."""
    plugin = root / PLUGIN_REL
    fails = []

    # C1
    skill_files = sorted(plugin.glob("skills/*/SKILL.md"))
    if not skill_files:
        fails.append("C1: skills/*/SKILL.md 없음")
    for f in skill_files:
        text = f.read_text(encoding="utf-8")
        n = len(text.splitlines())
        if n >= 500:
            fails.append(f"C1: {f.relative_to(root)} {n}줄 (500 미만이어야 함)")
        fm = frontmatter(text)
        if fm is None:
            fails.append(f"C1: {f.relative_to(root)} frontmatter 없음")
            continue
        for key in ("name", "description"):
            if not fm.get(key):
                fails.append(f"C1: {f.relative_to(root)} frontmatter에 {key} 없음")
        if len(fm.get("description", "")) > 1000:
            fails.append(f"C1: {f.relative_to(root)} description {len(fm['description'])}자 (1,000 이하)")

    # C2
    block = plugin / "block/managed-block.md"
    if not block.exists():
        fails.append("C2: block/managed-block.md 없음")
    else:
        lines = block.read_text(encoding="utf-8").rstrip("\n").splitlines()
        if not lines or not lines[0].startswith("<!-- mah:start"):
            fails.append("C2: 관리 블록이 '<!-- mah:start'로 시작하지 않음")
        if not lines or lines[-1].strip() != "<!-- mah:end -->":
            fails.append("C2: 관리 블록이 '<!-- mah:end -->'로 끝나지 않음")
        if len(lines) > 30:
            fails.append(f"C2: 관리 블록 {len(lines)}줄 (30 이하)")

    # C3 · C5
    for d in SCAN_DIRS:
        for f in sorted((plugin / d).rglob("*")):
            if not f.is_file():
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            for i, line in enumerate(text.splitlines(), 1):
                m = MODEL_ID_RE.search(line)
                if m:
                    fails.append(f"C3: {f.relative_to(root)}:{i} 모델 ID '{m.group(0)}'")
                for s in DEPRECATED:
                    if s in line:
                        fails.append(f"C5: {f.relative_to(root)}:{i} 폐기 경로 '{s}'")

    # C4
    agent_files = sorted(plugin.glob("agents/*.md"))
    if not agent_files:
        fails.append("C4: agents/*.md 없음")
    for f in agent_files:
        fm = frontmatter(f.read_text(encoding="utf-8"))
        if fm is None:
            fails.append(f"C4: {f.relative_to(root)} frontmatter 없음")
        elif "model" in fm:
            fails.append(f"C4: {f.relative_to(root)} frontmatter에 model: 키 존재")

    # C6
    skill = plugin / "skills/orchestrate/SKILL.md"
    refs_dir = plugin / "skills/orchestrate/references"
    if not skill.exists():
        fails.append("C6: skills/orchestrate/SKILL.md 없음")
    else:
        text = skill.read_text(encoding="utf-8")
        mentioned = set(re.findall(r"references/([A-Za-z0-9_.-]+\.md)", text))
        for name in sorted(mentioned):
            if not (refs_dir / name).exists():
                fails.append(f"C6: SKILL.md가 언급한 references/{name} 없음")
        # 색인 = '## 13. references 색인' 절. 절 제목에 'references 색인'이 들어가는 절을 찾는다.
        idx = re.search(r"^## .*references 색인.*$", text, re.M)
        if not idx:
            fails.append("C6: SKILL.md에 'references 색인' 절 없음")
        else:
            section = text[idx.end():]
            nxt = re.search(r"^## ", section, re.M)
            if nxt:
                section = section[:nxt.start()]
            indexed = set(re.findall(r"references/([A-Za-z0-9_.-]+\.md)", section))
            actual = {p.name for p in refs_dir.glob("*.md")} if refs_dir.exists() else set()
            if not actual:
                fails.append("C6: references/ 비어 있음")
            for name in sorted(actual - indexed):
                fails.append(f"C6: references/{name}이 SKILL.md 색인에 없음")

    return fails


# ---------------------------------------------------------------- selftest

def _copy_plugin(tmp):
    dst = tmp / PLUGIN_REL
    shutil.copytree(REPO / PLUGIN_REL, dst)
    return dst


def _append(path, text):
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(text)


def _mutations():
    """(이름, 사본을 망가뜨리는 함수, 기대 check 접두사)"""
    def c1_lines(p):
        _append(p / "skills/orchestrate/SKILL.md", "\n" * 500)

    def c1_fm(p):
        f = p / "skills/admin/SKILL.md"
        f.write_text(re.sub(r"^description:.*$", "", f.read_text(encoding="utf-8"), count=1, flags=re.M), encoding="utf-8")

    def c2(p):
        f = p / "block/managed-block.md"
        text = f.read_text(encoding="utf-8").rstrip("\n").splitlines()
        text.insert(-1, "- 추가 줄\n- 추가 줄\n- 추가 줄\n- 추가 줄")
        f.write_text("\n".join(text) + "\n", encoding="utf-8")  # 31줄 이상

    def c3(p):
        _append(p / "templates/task.md", "\n모델: claude-opus-9\n")

    def c4(p):
        f = p / "agents/claude-main.md"
        f.write_text(f.read_text(encoding="utf-8").replace("tools: '*'", "model: some-model\ntools: '*'", 1), encoding="utf-8")

    def c5(p):
        _append(p / "skills/orchestrate/references/workers.md", "\n옛 경로: bash _shared/adapters/call_worker.sh gemini x\n")

    def c6_missing_index(p):
        (p / "skills/orchestrate/references/extra.md").write_text("# extra\n", encoding="utf-8")

    def c6_dangling(p):
        _append(p / "skills/orchestrate/SKILL.md", "\n`references/ghost.md` 참조\n")

    return [
        ("C1 500줄 초과", c1_lines, "C1"),
        ("C1 description 누락", c1_fm, "C1"),
        ("C2 블록 31줄", c2, "C2"),
        ("C3 모델 ID 삽입", c3, "C3"),
        ("C4 model: 키 삽입", c4, "C4"),
        ("C5 폐기 경로 삽입", c5, "C5"),
        ("C6 색인 누락", c6_missing_index, "C6"),
        ("C6 존재하지 않는 참조", c6_dangling, "C6"),
    ]


def selftest():
    ok = True
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        clean = tmp / "clean"
        clean.mkdir()
        _copy_plugin(clean)
        fails = run_checks(clean)
        print(f"[selftest] 깨끗한 사본: {'PASS' if not fails else 'FAIL ' + str(fails)}")
        ok &= not fails
        for name, mutate, prefix in _mutations():
            case = tmp / re.sub(r"\W+", "_", name)
            case.mkdir()
            plugin = _copy_plugin(case)
            mutate(plugin)
            fails = run_checks(case)
            caught = any(f.startswith(prefix) for f in fails)
            print(f"[selftest] {name}: {'FAIL 탐지됨' if caught else '탐지 실패'}"
                  + (f" — {[f for f in fails if f.startswith(prefix)][0]}" if caught else f" — {fails}"))
            ok &= caught
    print("[selftest] " + ("PASS" if ok else "FAIL"))
    return ok


def main(argv):
    if "--selftest" in argv:
        return 0 if selftest() else 1
    fails = run_checks(REPO)
    if fails:
        for f in fails:
            print("FAIL " + f)
        print(f"FAIL ({len(fails)}건)")
        return 1
    print("PASS plugins/mah 문서 검사 6항목")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

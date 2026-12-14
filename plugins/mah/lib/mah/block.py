"""`CLAUDE.md` 관리 블록 — 정본은 `block/managed-block.md` 전문이다.

블록은 `<!-- mah:start …` 줄부터 `<!-- mah:end -->` 줄까지. 파일에 블록이 없으면 끝에 덧붙이고
(기존 내용은 바이트 보존), 있으면 그 구간만 정본으로 교체한다. 마커가 한쪽만 있거나 시작 마커가
둘 이상이면 손상으로 보고 건드리지 않는다(Damaged).

`<!-- X:start …` … `<!-- X:end -->` 꼴의 다른 마커 블록(예: knot)은 migrate가 새 CLAUDE.md로
옮기기 위해 `other_blocks()`로 추출한다.
"""
from __future__ import annotations

import re
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
BLOCK_FILE = PLUGIN_ROOT / "block" / "managed-block.md"
NAME = "mah"
_START_RE = re.compile(r"^[ \t]*<!--[ \t]*([A-Za-z0-9_-]+):start\b.*$", re.M)
_END_TMPL = r"^[ \t]*<!--[ \t]*{name}:end[ \t]*-->[ \t]*$"


class Damaged(ValueError):
    """마커가 한쪽만 있거나 중복돼 블록 경계를 정할 수 없음."""


def canonical() -> str:
    text = BLOCK_FILE.read_text(encoding="utf-8")
    return text if text.endswith("\n") else text + "\n"


def _span(text: str, name: str) -> tuple[int, int] | None:
    """name 블록의 (시작 오프셋, 끝 오프셋 — 끝 마커 줄의 개행 포함). 없으면 None."""
    starts = [m for m in _START_RE.finditer(text) if m.group(1) == name]
    ends = list(re.finditer(_END_TMPL.format(name=re.escape(name)), text, re.M))
    if not starts and not ends:
        return None
    if len(starts) != 1 or len(ends) != 1 or ends[0].start() < starts[0].start():
        raise Damaged(f"'{name}' 마커가 손상됨(start {len(starts)}개, end {len(ends)}개)")
    end = ends[0].end()
    if end < len(text) and text[end] == "\n":
        end += 1
    return starts[0].start(), end


def locate(text: str) -> tuple[int, int] | None:
    return _span(text, NAME)


def status(text: str | None) -> str:
    """'missing' | 'canonical' | 'stale'. 손상이면 Damaged."""
    if text is None:
        return "missing"
    span = locate(text)
    if span is None:
        return "missing"
    return "canonical" if text[span[0]:span[1]] == canonical() else "stale"


def apply(text: str | None) -> str:
    """블록을 넣은 새 본문. 없으면 끝에 덧붙이고(기존 바이트 보존), 있으면 구간만 교체."""
    block = canonical()
    if text is None or text == "":
        return block
    span = locate(text)
    if span is None:
        sep = "" if text.endswith("\n") else "\n"
        return text + sep + "\n" + block
    return text[:span[0]] + block + text[span[1]:]


def other_blocks(text: str) -> list[tuple[str, str]]:
    """mah가 아닌 마커 블록 [(이름, 블록 전문)] — 등장 순서. 짝이 안 맞는 것은 건너뛴다."""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for m in _START_RE.finditer(text):
        name = m.group(1)
        if name == NAME or name in seen:
            continue
        seen.add(name)
        try:
            span = _span(text, name)
        except Damaged:
            continue
        if span is not None:
            out.append((name, text[span[0]:span[1]]))
    return out

#!/usr/bin/env python3
"""유효 backends 설정 — `_shared/backends.json` 위에 `_local/backends.override.json`을 깊은 병합.

설치본마다 핀·timeout·커스텀 role을 `backends.json`에 직접 고치면 update 때 템플릿으로
되돌아간다. 로컬 차이는 `_local/backends.override.json`(git 미추적, 없어도 정상)에 두고,
디스패처(`call_worker.sh`)·승인 게이트(`approval_gate.py`)·불변식 검사(`check-invariants.sh`)가
전부 이 모듈을 통해 **병합 결과**를 읽는다. 병합 로직은 여기 한 곳뿐이다.

병합 규칙: 객체는 재귀 병합, 배열·스칼라는 교체, 값 `null`은 그 키 삭제.

사용:
    backends_effective.py --root <하네스루트>     # 유효 JSON을 stdout
종료코드: 0=정상, 2=기본 파일 없음/JSON 파싱 실패(사유는 stderr). 표준 라이브러리만 사용.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_REL = Path("_shared") / "backends.json"
OVERRIDE_REL = Path("_local") / "backends.override.json"


def deep_merge(base, override):
    """base 위에 override를 얹은 새 값을 돌려준다(입력은 바꾸지 않음)."""
    if not isinstance(base, dict) or not isinstance(override, dict):
        return override
    merged = dict(base)
    for key, val in override.items():
        if val is None:
            merged.pop(key, None)
        elif isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], val)
        else:
            merged[key] = val
    return merged


def load_effective(root: Path) -> dict:
    """루트 기준 유효 설정. 기본 파일이 없거나 깨졌으면 예외(OSError/ValueError)."""
    base = json.loads((root / BASE_REL).read_text(encoding="utf-8"))
    override_path = root / OVERRIDE_REL
    if not override_path.is_file():
        return base
    override = json.loads(override_path.read_text(encoding="utf-8"))
    if not isinstance(override, dict):
        raise ValueError(f"{override_path}: 최상위가 객체가 아님")
    return deep_merge(base, override)


def main() -> int:
    ap = argparse.ArgumentParser(description="유효 backends 설정(기본 + 로컬 오버라이드) 출력")
    ap.add_argument("--root", required=True, help="하네스 루트(_shared/backends.json 이 있는 폴더)")
    args = ap.parse_args()
    root = Path(args.root)
    try:
        data = load_effective(root)
    except (OSError, ValueError) as e:
        print(f"backends_effective: {e}", file=sys.stderr)
        return 2
    json.dump(data, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

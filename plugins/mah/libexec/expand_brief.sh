#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────────────────
# expand_brief.sh — brief 내 '@inline: <절대경로>' 마커를 파일 전문으로 전개
#
# 목적: isolated_tmp 등 격리 cwd에서 도는 워커(gemini/agy)는 격리 폴더 밖
# 파일을 read_file 하면 권한 프롬프트가 뜨고, 비대화(no_tty) 실행이라 자동
# 거부돼 죽는다. 마커로 지정한 파일을 디스패처가 프롬프트에 미리 포함시키면
# 워커가 도구(파일 읽기·셸)를 쓸 필요 자체가 없어진다.
#
# 사용: MULTIAGENT_ROOT=<하네스 루트> expand_brief.sh <brief-file>   → 전개 결과를 stdout
#  - 마커 형식: 줄 시작 '@inline: /절대/경로' (한 줄 하나)
#  - 마커 줄은 포인터 문구로 치환되고, 파일 전문은 본문 말미에
#    '=== INLINE: <경로> ===' 섹션으로 첨부된다
#  - 마커 없는 brief는 원문 그대로 출력(무해·무변경)
#  - 대상은 실경로(심링크 해석 후)가 하네스 루트(MULTIAGENT_ROOT) 안일 때만 전개한다 —
#    루트 밖 파일이 외부 모델 프롬프트에 실리는 것을 막는다. 예외는
#    MULTIAGENT_INLINE_ALLOW(콜론 구분 절대경로 접두사 목록)로 허용.
#  - 실패는 비0 exit: 파일 없음(6), 총량 초과(7; 기본 512KB,
#    EXPAND_BRIEF_MAX_BYTES로 조정), 루트 밖 대상(8), 루트 미지정(3)
# ──────────────────────────────────────────────────────────────────────────
set -euo pipefail

BRIEF="${1:?usage: expand_brief.sh <brief-file>}"
[ -f "$BRIEF" ] || { echo "expand_brief: brief 없음: $BRIEF" >&2; exit 6; }
MAX_BYTES="${EXPAND_BRIEF_MAX_BYTES:-524288}"

# 루트는 플러그인 위치와 무관하므로 환경으로 받는다(mah call / call_worker.sh가 설정).
ROOT="${MULTIAGENT_ROOT:-}"
if [ -z "$ROOT" ]; then
  SCRIPT_DIR="$(cd "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
  ROOT="$(python3 -I "$SCRIPT_DIR/../lib/mah/cli.py" root --start "$BRIEF" 2>/dev/null)" \
    || { echo "expand_brief: 하네스 루트를 찾지 못했습니다(MULTIAGENT_ROOT 미설정, brief 경로도 루트 밖)" >&2; exit 3; }
fi

# 실경로: 파일 심링크는 readlink로 따라가고, 디렉터리는 pwd -P로 해석(외부 realpath 비의존).
real_path() {
  local p="$1" n=0 t
  while [ -L "$p" ] && [ "$n" -lt 40 ]; do
    t="$(readlink -- "$p")"
    case "$t" in /*) p="$t";; *) p="$(dirname -- "$p")/$t";; esac
    n=$((n+1))
  done
  printf '%s/%s' "$(cd "$(dirname -- "$p")" && pwd -P)" "$(basename -- "$p")"
}
ROOT_REAL="$(cd "$ROOT" && pwd -P)"

# 허용 여부: 루트 안이거나 MULTIAGENT_INLINE_ALLOW 접두사 중 하나 아래.
inline_allowed() {
  local real="$1" pfx
  case "$real" in "$ROOT_REAL"/*) return 0;; esac
  local IFS=':'
  for pfx in ${MULTIAGENT_INLINE_ALLOW:-}; do
    [ -n "$pfx" ] || continue
    pfx="${pfx%/}"
    case "$real" in "$pfx"|"$pfx"/*) return 0;; esac
  done
  return 1
}

total=0
paths=()
while IFS= read -r line || [ -n "$line" ]; do
  if [[ "$line" =~ ^@inline:[[:space:]]*(/.+)$ ]]; then
    p="${BASH_REMATCH[1]}"
    if [ ! -f "$p" ]; then echo "expand_brief: 인라인 대상 없음: $p" >&2; exit 6; fi
    real="$(real_path "$p")"
    if ! inline_allowed "$real"; then
      echo "expand_brief: 인라인 대상이 하네스 루트 밖입니다(실경로 $real, 루트 $ROOT_REAL). 루트 밖 파일은 외부 모델 프롬프트에 싣지 않습니다 — 필요하면 MULTIAGENT_INLINE_ALLOW=/허용/접두사 로 예외 지정." >&2
      exit 8
    fi
    total=$(( total + $(wc -c <"$p") ))
    paths+=("$p")
    printf '(첨부: %s 전문이 아래 "=== INLINE: %s ===" 섹션에 포함됨 — 파일 읽기 도구 불필요)\n' "$p" "$p"
  else
    printf '%s\n' "$line"
  fi
done <"$BRIEF"

if [ "$total" -gt "$MAX_BYTES" ]; then
  echo "expand_brief: 인라인 총량 초과: ${total}B > ${MAX_BYTES}B (EXPAND_BRIEF_MAX_BYTES로 조정 가능)" >&2
  exit 7
fi

for p in "${paths[@]:-}"; do
  [ -n "$p" ] || continue
  printf '\n=== INLINE: %s ===\n\n' "$p"
  cat -- "$p"
  printf '\n=== END INLINE: %s ===\n' "$p"
done

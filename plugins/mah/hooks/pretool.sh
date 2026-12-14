#!/bin/sh
# pretool.sh <approval|taskfile|session> — 플러그인 hook 셸 프리필터.
#
# 이 스크립트는 사용자의 모든 프로젝트·모든 Bash/MCP/Write 호출에서 실행되고 hooks.json의
# onFailure: block 아래 있으므로, 비하네스 프로젝트에서 실패하면 모든 세션이 막힌다. 그래서:
#   - POSIX sh, 외부 명령 0(셸 내장만: [ -f ], 파라미터 확장, case, command -v), stdin을 읽지 않음,
#     set -e 없음.
#   - 아래 "루트 있을 수 있음" 분기 앞에는 실패할 수 있는 코드가 없다. 둘 다 없으면 즉시 exit 0.
#   - 하네스 루트 안에서만 python3을 exec한다(실제 판정은 lib/mah/hook.py가 stdin cwd로 다시 한다).
mode="$1"

# has_root <dir>: dir와 그 조상에 .harness/manifest.json이 있는가(셸 내장만).
has_root() {
  d="$1"
  case "$d" in */) d="${d%/}" ;; esac
  while :; do
    if [ -f "$d/.harness/manifest.json" ]; then return 0; fi
    case "$d" in ""|/|.|..) return 1 ;; esac
    case "$d" in */*) d="${d%/*}" ;; *) return 1 ;; esac
  done
}

found=0
if [ -n "${CLAUDE_PROJECT_DIR:-}" ] && has_root "$CLAUDE_PROJECT_DIR"; then found=1; fi
if [ "$found" = 0 ] && has_root "$PWD"; then found=1; fi
[ "$found" = 1 ] || exit 0

# 플러그인 경로: hook 프로세스에는 CLAUDE_PLUGIN_ROOT가 있다. 없으면 $0 기준(hooks/ 의 부모).
plugin="${CLAUDE_PLUGIN_ROOT:-}"
if [ -z "$plugin" ]; then
  case "$0" in */*) hdir="${0%/*}" ;; *) hdir="." ;; esac
  plugin="$hdir/.."
fi

if ! command -v python3 >/dev/null 2>&1; then
  case "$mode" in
    session) exit 0 ;;
    *) echo "mah hook: 하네스 루트 안인데 python3이 없어 승인·완료 판정을 할 수 없습니다 — python3을 설치하세요." >&2; exit 2 ;;
  esac
fi
exec python3 -I "$plugin/lib/mah/hook.py" "$mode"

#!/usr/bin/env bash
# call_worker.sh — 유효 backends 설정 디스패처 (cli/api 전용). `mah call <role> <brief>`가 exec한다.
# native/mcp는 오케스트레이터가 직접 호출(디스패처 비경유).
# 사용: call_worker.sh <role> <brief-file>      (환경 MULTIAGENT_ROOT 없으면 brief 경로에서 루트 탐지)
# 반환: stdout에 result envelope(JSON). exit 0=성공, 비0=실패/거부.
set -euo pipefail

# ── 임시자원: 호출 1회당 작업 디렉터리 하나, 그 안에만 임시파일 — EXIT에서 통째로 삭제 ──
_WORK="$(mktemp -d)"
cleanup() { rm -rf -- "$_WORK"; return 0; }  # 항상 0: EXIT trap이 종료코드 덮어쓰지 않도록
trap cleanup EXIT
trap 'cleanup; trap - INT;  kill -INT  $$' INT    # 정리 후 실제로 종료(시그널 재전달)
trap 'cleanup; trap - TERM; kill -TERM $$' TERM
mktmp()  { mktemp    "$_WORK/tmp.XXXXXX"; }
mktmpd() { mktemp -d "$_WORK/dir.XXXXXX"; }

die() { echo "call_worker: $1" >&2; exit "${2:-1}"; }

ROLE="${1:-}"; BRIEF="${2:-}"
[ -n "$ROLE" ] && [ -n "$BRIEF" ] || die "usage: call_worker.sh <role> <brief-file>" 64

SCRIPT_DIR="$(cd "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN="${MAH_PLUGIN_ROOT:-$(cd "$SCRIPT_DIR/.." && pwd)}"
LIB="$PLUGIN/lib/mah"

command -v jq >/dev/null 2>&1 || die "jq 필요(JSON 파싱)" 5
command -v python3 >/dev/null 2>&1 || die "python3 필요(유효 설정·승인 게이트·원장)" 5

# brief 절대경로화 + 검증 ('--'로 옵션 하이재킹 방어)
# '..'는 경로 성분일 때만 거부 — `v1..2-plan` 같은 정상 폴더명은 통과.
case "/$BRIEF/" in */../*) die "brief 경로에 '..' 성분 금지" 6;; esac
[ -f "$BRIEF" ] || die "brief 파일 없음: $BRIEF" 6
BRIEF="$(cd "$(dirname -- "$BRIEF")" && pwd)/$(basename -- "$BRIEF")"

# ── 하네스 루트: MULTIAGENT_ROOT(mah call이 설정) 또는 brief 경로에서 탐지(.harness/manifest.json) ──
ROOT="${MULTIAGENT_ROOT:-}"
if [ -z "$ROOT" ]; then
  ROOT="$(python3 -I "$LIB/cli.py" root --start "$BRIEF" 2>/dev/null)" \
    || die "하네스 루트가 아님(.harness/manifest.json 없음): $BRIEF — \`mah init\`" 3
fi
export MULTIAGENT_ROOT="$ROOT"

# timeout: coreutils timeout/gtimeout 우선, 없으면 portable python 러너(둘 다 유한 보장)
TIMEOUT_BIN=""
command -v timeout  >/dev/null 2>&1 && TIMEOUT_BIN=timeout
[ -z "$TIMEOUT_BIN" ] && command -v gtimeout >/dev/null 2>&1 && TIMEOUT_BIN=gtimeout
run_limited() {  # run_limited <secs> -- <cmd...>
  local t="$1"; shift; [ "$1" = "--" ] && shift
  if [ -n "$TIMEOUT_BIN" ]; then "$TIMEOUT_BIN" -k 5 "$t" "$@"; return $?; fi
  python3 "$SCRIPT_DIR/_run.py" "$t" "$@"; return $?
}

# ── 유효 설정: 플러그인 기본(또는 동거 루트의 _shared/backends.json) + _local/backends.override.json ──
# 병합 로직은 lib/mah/config.py 한 곳. 실패하면 조용히 기본값으로 가지 않고 명확히 죽는다.
BACKENDS_JSON="$(python3 -I "$LIB/cli.py" config show --root "$ROOT")" \
  || die "유효 backends 설정을 만들지 못했습니다(사유는 위)" 5

rec="$(printf '%s' "$BACKENDS_JSON" | jq -c --arg r "$ROLE" '.workers[$r] // empty')"
[ -n "$rec" ] || die "role 미정의: $ROLE" 2

# ── 승인 게이트(기계적 강제) — 판정 정본은 lib/mah/gate.py ──
if [ "${MULTIAGENT_SKIP_APPROVAL_GATE:-0}" = "1" ]; then
  echo "call_worker: 경고 — 승인 게이트를 우회했습니다(MULTIAGENT_SKIP_APPROVAL_GATE=1)." >&2
else
  grc=0; python3 -I "$LIB/gate.py" --root "$ROOT" --role "$ROLE" --brief "$BRIEF" >&2 || grc=$?
  [ "$grc" -eq 0 ] || die "승인 게이트가 이 호출을 거부했습니다(사유는 위)." 9
fi

# ── brief 인라인 전개 ──
# '@inline: /절대/경로' 마커가 있으면 파일 전문을 프롬프트에 포함시킨다(expand_brief.sh).
BRIEF_ORIG="$BRIEF"
if grep -qE '^@inline:[[:space:]]*/' "$BRIEF"; then
  BRIEF_EXPANDED="$(mktmp)"
  MULTIAGENT_ROOT="$ROOT" bash "$SCRIPT_DIR/expand_brief.sh" "$BRIEF" >"$BRIEF_EXPANDED" \
    || die "brief 인라인 전개 실패(사유는 위)" 6
  BRIEF="$BRIEF_EXPANDED"
fi

# 폴백 가용성 사전 점검(경고만): primary가 죽고 나서야 폴백 불가를 아는 것을 방지
while IFS= read -r _fe; do
  [ -n "$_fe" ] && [ -z "${!_fe:-}" ] && \
    echo "call_worker: 경고 — 폴백 필수 env 미설정: $_fe (primary 실패 시 폴백 불가)" >&2
done < <(printf '%s' "$rec" | jq -r '.fallbacks[]?.api.required_env[]? // empty')

redact() { sed -E 's/[A-Za-z0-9_-]{32,}/[REDACTED]/g'; }

# 실패도 반드시 유효한 envelope로 낸다.
err_envelope() {  # err_envelope <exit_code> <backend> <model> <msg>
  echo "call_worker: $4" >&2
  jq -n --argjson exit "$1" --arg backend "$2" --arg model "$3" --arg msg "$4" \
    '{status:"error", exit_code:$exit, backend:$backend, model:$model,
      duration_s:0, stdout:"", stderr_sanitized:$msg}'
}

# brief 경로에서 작업 폴더 유도: tasks/<task>/workers/<role>/brief.md → tasks/<task>. 못 찾으면 ROOT.
task_dir_from_brief() {
  local d; d="$(dirname -- "${BRIEF_ORIG:-$BRIEF}")"
  while [ "$d" != "/" ]; do
    if [ "$(basename -- "$(dirname -- "$d")")" = "tasks" ]; then printf '%s' "$d"; return 0; fi
    d="$(dirname -- "$d")"
  done
  printf '%s' "$ROOT"
}

# 단일 backend 실행 → envelope(JSON)을 stdout, exit code 반환
run_backend() {
  local spec="$1" ctype bmode tmo cwdp model wd out err errd rc start dur
  ctype="$(printf '%s' "$spec" | jq -r '.call_type')"
  model="$(printf '%s' "$spec" | jq -r '.model // "?"')"
  case "$ctype" in
    native|mcp)
      err_envelope 3 "$ctype" "$model" \
        "call_type=${ctype}는 디스패처가 실행하지 않는다(오케스트레이터가 직접 호출). 이 항목은 건너뛴다."
      return 3 ;;
    cli|api) ;;
    *) err_envelope 7 "$ctype" "$model" "잘못된 call_type: $ctype"; return 7 ;;
  esac
  bmode="$(printf '%s' "$spec" | jq -r '.brief_mode // "content"')"
  tmo="$(printf '%s' "$spec" | jq -r '.timeout // 300')"
  cwdp="$(printf '%s' "$spec" | jq -r '.cwd_policy // "repo_root"')"

  case "$cwdp" in
    isolated_tmp) wd="$(mktmpd)";;
    target)       wd="${TARGET_REPO:-$ROOT}";;
    task_dir)     wd="$(task_dir_from_brief)";;
    *)            wd="$ROOT";;
  esac

  local -a cmd=()
  if [ "$ctype" = "cli" ]; then
    local command_bin args_json a
    command_bin="$(printf '%s' "$spec" | jq -r '.cli.command')"
    case "$command_bin" in agy|codex|claude) ;;
      *) err_envelope 7 "$ctype" "$model" "command allowlist 위반: $command_bin"; return 7;; esac
    if [ "$model" = "?" ] && printf '%s' "$spec" | jq -e '.cli.args_template | index("@model")' >/dev/null; then
      err_envelope 7 "$ctype" "$model" "args_template에 @model 자리표시가 있는데 model 키가 없다"; return 7
    fi
    cmd+=("$command_bin")
    # `@model` 자리표시는 이 항목의 model로 치환(폴백 항목은 자기 model). 리터럴 모델명도 그대로 동작.
    # Windows jq는 CRLF를 내므로 CR을 제거한다 — 없으면 "-m<CR>"이 플래그로 안 읽혀 codex가 즉사한다(현장 2026-10-15).
    args_json="$(printf '%s' "$spec" | jq -r --arg m "$model" '.cli.args_template[] | if . == "@model" then $m else . end' | tr -d '\r')"
    while IFS= read -r a; do
      case "$a" in
        "@brief")         cmd+=("$BRIEF");;
        "@brief_content") cmd+=("$(cat -- "$BRIEF")");;
        *)                cmd+=("$a");;
      esac
    done <<<"$args_json"
    # codex 워커: 기본은 git 요구(안전망). git 없으면 명확히 실패. 옵트아웃 시에만 우회.
    # args_template에 --skip-git-repo-check가 이미 있으면 둘 다 건너뜀.
    local _has_skip=0 _y
    for _y in "${cmd[@]}"; do [ "$_y" = "--skip-git-repo-check" ] && _has_skip=1; done
    if [ "$command_bin" = "codex" ] && [ "$_has_skip" = 0 ]; then
      if [ "${MULTIAGENT_CODEX_SKIP_GIT:-0}" = "1" ]; then
        local -a _nc=(); local _ins=0 _x
        for _x in "${cmd[@]}"; do
          _nc+=("$_x")
          if [ "$_ins" = 0 ] && [ "$_x" = "exec" ]; then _nc+=("--skip-git-repo-check"); _ins=1; fi
        done
        cmd=("${_nc[@]}")
      elif ! command -v git >/dev/null 2>&1; then
        err_envelope 8 "$ctype" "$model" \
          "codex 워커는 git이 필요합니다. git 설치 후 재시도하거나, 위험을 감수하면 MULTIAGENT_CODEX_SKIP_GIT=1 로 우회하세요."
        return 8
      fi
    fi
  else
    local ref reqenv brief_pass ref_base
    ref="$(printf '%s' "$spec" | jq -r '.api.ref')"
    # api.ref는 플러그인 libexec/ 안의 스크립트만. 레거시 표기 `adapters/<이름>`도 같은 파일로 해석한다.
    case "$ref" in adapters/*|libexec/*) ;;
      *) err_envelope 7 "$ctype" "$model" "api.ref는 libexec/ 내부만(레거시 adapters/ 허용): $ref"; return 7;; esac
    case "$ref" in *..*)
      err_envelope 7 "$ctype" "$model" "api.ref에 '..' 금지"; return 7;; esac
    ref_base="${ref#adapters/}"; ref_base="${ref_base#libexec/}"
    case "$ref_base" in */*)
      err_envelope 7 "$ctype" "$model" "api.ref는 하위 폴더 없이 파일명만: $ref"; return 7;; esac
    if [ ! -f "$SCRIPT_DIR/$ref_base" ]; then
      err_envelope 4 "$ctype" "$model" "api 스크립트 없음: $ref"; return 4
    fi
    while IFS= read -r reqenv; do
      [ -n "$reqenv" ] || continue
      if [ -z "${!reqenv:-}" ]; then
        jq -n --arg model "$model" --arg e "$reqenv" \
          '{status:"error", exit_code:4, backend:"api", model:$model,
            duration_s:0, stdout:"", stderr_sanitized:("필수 env 없음: " + $e + " — 폴백 사용 불가")}'
        return 4
      fi
    done < <(printf '%s' "$spec" | jq -r '.api.required_env[]? // empty')
    brief_pass="$(printf '%s' "$spec" | jq -r '.api.brief_pass // "arg1"')"
    cmd+=("bash" "$SCRIPT_DIR/$ref_base")
    [ "$brief_pass" = "arg1" ] && cmd+=("$BRIEF")
    [ "$brief_pass" = "stdin" ] && bmode="stdin"
  fi

  out="$(mktmp)"; err="$(mktmp)"; errd="$(mktmp)"
  start=$(date +%s)
  rc=0
  (
    cd "$wd" || exit 70
    export CI=1 DEBIAN_FRONTEND=noninteractive
    if [ "$bmode" = "stdin" ]; then
      run_limited "$tmo" -- "${cmd[@]}" <"$BRIEF"
    else
      run_limited "$tmo" -- "${cmd[@]}" </dev/null
    fi
  ) >"$out" 2>"$err" || rc=$?
  dur=$(( $(date +%s) - start ))

  local status="ok" ret="$rc"
  [ "$rc" -ne 0 ] && status="error"
  [ "$rc" -eq 124 ] && status="timeout"
  # exit 0인데 stdout이 비었거나 공백뿐이면 실패다(agy가 권한 프롬프트를 못 띄워 0바이트로 끝나는 경우).
  if [ "$rc" -eq 0 ] && ! grep -q '[^[:space:]]' "$out"; then
    status="error"; ret=10
    { echo "empty_output: 워커가 exit 0에 빈 stdout을 반환했습니다(폴백 대상)."; cat "$err"; } >"$err.e"
    mv -f "$err.e" "$err"
  fi

  redact <"$err" >"$errd"
  jq -n --arg status "$status" --argjson exit "$rc" \
        --rawfile stdout "$out" --rawfile stderr "$errd" \
        --argjson dur "$dur" --arg backend "$ctype" --arg model "$model" \
        '{status:$status, exit_code:$exit, backend:$backend, model:$model,
          duration_s:$dur, stdout:$stdout, stderr_sanitized:$stderr}'
  return "$ret"
}

# ── 호출 원장: tasks/<task>/workers/.calls.log (기록기는 lib/mah/ledger.py 한 곳) ──
# 디스패처 경유 호출은 여기서만 기록한다(hook은 Bash 호출을 기록하지 않음 — 이중 기록 방지).
# 작업 폴더 밖 brief는 미기록.
TASK_DIR="$(task_dir_from_brief)"
if [ "$TASK_DIR" != "$ROOT" ]; then
  python3 -I "$LIB/ledger.py" record --task-dir "$TASK_DIR" --role "$ROLE" --origin dispatcher \
    || echo "call_worker: 경고 — 호출 원장 기록 실패: $TASK_DIR/workers/.calls.log" >&2
fi

# envelope 병합은 printf | jq 파이프로 — envelope는 워커 stdout 전체를 담아 수십 KB~MB가 되므로
# 명령행 인자(--argjson)로 넘기면 ARG_MAX를 넘어 `jq: Argument list too long`으로 죽는다(현장 2026-08-31).
prc=0; env_primary="$(run_backend "$rec")" || prc=$?
if [ "$prc" -eq 0 ]; then
  printf '%s' "$env_primary" | jq '. + {fallback_used:false}'
  exit 0
fi
prim_note='{}'
[ "$prc" -eq 3 ] && prim_note="$(jq -n --arg t "$(printf '%s' "$rec" | jq -r '.call_type')" '{skipped_primary:$t}')"

nf="$(printf '%s' "$rec" | jq '.fallbacks | length')"
env_fb=""; i=0
while [ "$i" -lt "${nf:-0}" ]; do
  fb="$(printf '%s' "$rec" | jq -c --argjson i "$i" '.fallbacks[$i]')"
  frc=0; env_fb="$(run_backend "$fb")" || frc=$?
  if [ "$frc" -eq 0 ]; then
    printf '%s' "$env_fb" | jq --argjson n "$prim_note" '. + {fallback_used:true} + $n'
    exit 0
  fi
  i=$((i+1))
done
final="${env_fb:-$env_primary}"
[ -n "$final" ] || final="$(err_envelope 1 "none" "?" "백엔드를 실행하지 못했고 envelope도 없음")"
fb_used=false; [ -n "$env_fb" ] && fb_used=true
printf '%s' "$final" | jq --argjson fb "$fb_used" --argjson n "$prim_note" \
   '. + {fallback_used:$fb} + $n'
exit 1

#!/usr/bin/env bash
# B1: 디스패처 임시파일 누수 없음 — 정상 종료·INT 모두 호출 작업 디렉터리가 통째로 사라진다.
# (구 mktmp는 $(…) 서브셸에서 _TMPS+= 를 해 cleanup이 무효였다.) INT trap은 정리 후 실제로 종료한다.
. "$(dirname "$0")/_lib.sh"
echo "B1 디스패처 임시파일 정리"

ROOT="$(new_root <<'JSON'
{"schema_version":"1","flavor":"claude","workers":{
  "w":{"call_type":"cli","model":"m","approval_class":"worker","result_capture":"envelope",
       "timeout":10,"brief_mode":"content","cwd_policy":"isolated_tmp",
       "cli":{"command":"agy","args_template":["--prompt","@brief_content"]}},
  "slow":{"call_type":"cli","model":"m","approval_class":"worker","result_capture":"envelope",
       "timeout":30,"brief_mode":"content","cwd_policy":"isolated_tmp",
       "cli":{"command":"claude","args_template":["--prompt","@brief_content"]}}}}
JSON
)"
echo "fact" > "$ROOT/fact.md"
printf '본문\n@inline: %s/fact.md\n' "$ROOT" > "$ROOT/brief.md"   # 인라인 전개 → 임시파일 경로도 사용
fake_bin "$ROOT" agy 0
fake_bin "$ROOT" claude 0 3   # 3초 걸리는 워커(INT 테스트용)

# 1) 정상 종료: 전용 TMPDIR이 실행 후 비어 있어야(작업 디렉터리·brief 사본·out/err 전부)
FRESH="$(mktemp -d)"
OUT="$(TMPDIR="$FRESH" MULTIAGENT_ROOT="$ROOT" PATH="$ROOT/_shared/bin:$PATH" bash "$DISPATCHER" w "$ROOT/brief.md" 2>/dev/null)"; RC=$?
assert_eq "정상 호출 exit 0" 0 "$RC"
assert_eq "전용 TMPDIR 잔재 0" 0 "$(ls -A "$FRESH" | wc -l | tr -d ' ')"

# 2) TERM: 워커가 도는 동안 디스패처에 TERM → 정리 후 비0(143)으로 실제 종료, 잔재 0
#    (구 trap은 cleanup만 하고 계속 진행해 exit 0으로 끝났다)
FRESH2="$(mktemp -d)"
( TMPDIR="$FRESH2" MULTIAGENT_ROOT="$ROOT" PATH="$ROOT/_shared/bin:$PATH" exec bash "$DISPATCHER" slow "$ROOT/brief.md" ) >/dev/null 2>&1 &
pid=$!
sleep 1; kill -TERM "$pid" 2>/dev/null
wait "$pid"; trc=$?
assert_eq "TERM → 비0 종료(143)" 143 "$trc"
assert_eq "TERM 후 TMPDIR 잔재 0" 0 "$(ls -A "$FRESH2" | wc -l | tr -d ' ')"

# 3) INT: 비대화형 셸의 백그라운드 작업은 SIGINT를 무시하므로 잡 제어(set -m)를 켜서 보낸다
FRESH3="$(mktemp -d)"
set -m
( TMPDIR="$FRESH3" MULTIAGENT_ROOT="$ROOT" PATH="$ROOT/_shared/bin:$PATH" exec bash "$DISPATCHER" slow "$ROOT/brief.md" ) >/dev/null 2>&1 &
pid=$!
sleep 1; kill -INT "$pid" 2>/dev/null
wait "$pid"; irc=$?
set +m
assert_eq "INT → 비0 종료(130)" 130 "$irc"
assert_eq "INT 후 TMPDIR 잔재 0" 0 "$(ls -A "$FRESH3" | wc -l | tr -d ' ')"

rm -rf "$ROOT" "$FRESH" "$FRESH2" "$FRESH3"
finish

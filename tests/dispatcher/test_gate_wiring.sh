#!/usr/bin/env bash
# B6 + A5(c): 디스패처의 게이트 배선 — 게이트 파일 없으면 경고 후 계속, 있으면 거부/허용,
# 허용 호출은 tasks/<task>/workers/.calls.log 원장에 1줄 append, 원장으로 예산 소진이 잡힌다.
. "$(dirname "$0")/_lib.sh"
echo "B6/A5c 게이트 배선 + 호출 원장"

ROOT="$(new_root <<'JSON'
{"schema_version":"1","flavor":"claude","workers":{
  "gemini":{"call_type":"cli","model":"m","approval_class":"worker","result_capture":"envelope",
       "timeout":10,"brief_mode":"content","cwd_policy":"isolated_tmp",
       "cli":{"command":"agy","args_template":["--prompt","@brief_content"]}}}}
JSON
)"
fake_bin "$ROOT" agy 0
mkdir -p "$ROOT/tasks/t1/workers/gemini"
echo "brief" > "$ROOT/tasks/t1/workers/gemini/brief.md"
printf 'workers_approved:\n  - worker: gemini\nmax_worker_calls: 2\n' > "$ROOT/tasks/t1/task.md"

# 1) 게이트 파일 없음 → 경고 후 계속(차단 아님)
dispatch "$ROOT" gemini "$ROOT/tasks/t1/workers/gemini/brief.md"
assert_eq       "게이트 없음 → exit 0(계속)"  0 "$RC"
assert_contains "게이트 없음 stderr 경고"     "승인 게이트" "$ERR"
assert_eq       "게이트 없어도 원장 1줄"       1 "$(wc -l < "$ROOT/tasks/t1/workers/.calls.log" | tr -d ' ')"
rm -f "$ROOT/tasks/t1/workers/.calls.log"

# 2) 게이트 설치 → 미승인 거부(9), 승인 허용(0) + 원장 append
mkdir -p "$ROOT/_shared/hooks" "$ROOT/_shared/adapters"
cp "$REPO/_shared/hooks/approval_gate.py" "$ROOT/_shared/hooks/"
cp "$REPO/_shared/adapters/backends_effective.py" "$ROOT/_shared/adapters/"
printf 'workers_approved: []\nmax_worker_calls: 2\n' > "$ROOT/tasks/t1/task.md"
dispatch "$ROOT" gemini "$ROOT/tasks/t1/workers/gemini/brief.md"
assert_eq       "미승인 → exit 9"             9 "$RC"
assert_contains "거부 사유"                   "workers_approved" "$ERR"
assert_eq       "거부 시 원장 미기록"          0 "$([ -f "$ROOT/tasks/t1/workers/.calls.log" ] && wc -l < "$ROOT/tasks/t1/workers/.calls.log" | tr -d ' ' || echo 0)"

printf 'workers_approved:\n  - worker: gemini\nmax_worker_calls: 2\n' > "$ROOT/tasks/t1/task.md"
dispatch "$ROOT" gemini "$ROOT/tasks/t1/workers/gemini/brief.md"
assert_eq       "승인 → exit 0"               0 "$RC"
line="$(tail -1 "$ROOT/tasks/t1/workers/.calls.log")"
assert_eq       "원장 1줄"                    1 "$(wc -l < "$ROOT/tasks/t1/workers/.calls.log" | tr -d ' ')"
case "$line" in *T*Z*gemini*brief.md) echo "  PASS: 원장 형식(ISO시각, role, 경로)"; PASS=$((PASS+1));;
  *) echo "  FAIL: 원장 형식 [$line]"; FAIL=$((FAIL+1));; esac
dispatch "$ROOT" gemini "$ROOT/tasks/t1/workers/gemini/brief.md"
assert_eq       "2번째 호출 허용(1/2)"         0 "$RC"
dispatch "$ROOT" gemini "$ROOT/tasks/t1/workers/gemini/brief.md"
assert_eq       "3번째 호출: 원장 2줄 = 예산 소진 → exit 9" 9 "$RC"
assert_contains "예산 소진 사유"               "예산 소진" "$ERR"
assert_eq       "소진 후 원장 그대로 2줄"       2 "$(wc -l < "$ROOT/tasks/t1/workers/.calls.log" | tr -d ' ')"

# 3) 우회 스위치 → 경고 + 진행(원장은 여전히 기록)
OUT="$(MULTIAGENT_SKIP_APPROVAL_GATE=1 MULTIAGENT_ROOT="$ROOT" PATH="$ROOT/_shared/bin:$PATH" bash "$DISPATCHER" gemini "$ROOT/tasks/t1/workers/gemini/brief.md" 2>"$ROOT/err.txt")"; RC=$?
assert_eq       "우회 스위치 → exit 0"         0 "$RC"
assert_contains "우회 경고"                   "우회" "$(cat "$ROOT/err.txt")"
assert_eq       "우회 호출도 원장 기록(3줄)"    3 "$(wc -l < "$ROOT/tasks/t1/workers/.calls.log" | tr -d ' ')"

# 4) 작업 폴더 밖 brief → 원장 미생성(루트에 workers/ 를 만들지 않음)
echo "b" > "$ROOT/loose-brief.md"
OUT="$(MULTIAGENT_SKIP_APPROVAL_GATE=1 MULTIAGENT_ROOT="$ROOT" PATH="$ROOT/_shared/bin:$PATH" bash "$DISPATCHER" gemini "$ROOT/loose-brief.md" 2>/dev/null)"
assert_eq       "작업 폴더 밖 brief → 루트에 원장 없음" no "$([ -e "$ROOT/workers/.calls.log" ] && echo yes || echo no)"

rm -rf "$ROOT"
finish

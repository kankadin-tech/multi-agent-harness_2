#!/usr/bin/env bash
# B5: _local/backends.override.json 이 _shared/backends.json 위에 깊은 병합돼 디스패처에 적용된다.
. "$(dirname "$0")/_lib.sh"
echo "B5 로컬 오버라이드 계층"

ROOT="$(new_root <<'JSON'
{"schema_version":"1","flavor":"claude","workers":{
  "g":{"call_type":"cli","model":"old-pin","approval_class":"worker","result_capture":"envelope",
       "timeout":10,"brief_mode":"content","cwd_policy":"isolated_tmp",
       "cli":{"command":"agy","args_template":["--model","old-pin","--prompt","@brief_content"]}},
  "gone":{"call_type":"cli","model":"m","approval_class":"worker","result_capture":"envelope",
       "timeout":10,"brief_mode":"content","cli":{"command":"agy","args_template":["--prompt","@brief_content"]}}}}
JSON
)"
echo "BRIEF-BODY" > "$ROOT/brief.md"
printf '#!/usr/bin/env bash\necho "ARGS: $*"\necho "PWD: $PWD"\n' > "$ROOT/_shared/bin/agy"; chmod +x "$ROOT/_shared/bin/agy"

# 오버라이드 없음 → 기본 핀
dispatch "$ROOT" g "$ROOT/brief.md"
assert_contains "오버라이드 없음 → 기본 핀 인자" "--model old-pin" "$(jq -r '.stdout' <<<"$OUT")"
assert_eq       "기본 model 필드"               old-pin            "$(jq -r '.model' <<<"$OUT")"

mkdir -p "$ROOT/_local"
cat > "$ROOT/_local/backends.override.json" <<'JSON'
{"workers":{
  "g":{"model":"new-pin","cli":{"args_template":["--model","new-pin","--prompt","@brief_content"]}},
  "gone":null,
  "custom":{"call_type":"cli","model":"c","approval_class":"worker","result_capture":"envelope",
            "timeout":10,"brief_mode":"content","cli":{"command":"agy","args_template":["--custom","@brief_content"]}}}}
JSON
dispatch "$ROOT" g "$ROOT/brief.md"
assert_eq       "오버라이드 → exit 0"           0                  "$RC"
assert_contains "핀 교체가 실제 인자에 도달"      "--model new-pin"  "$(jq -r '.stdout' <<<"$OUT")"
assert_eq       "model 필드도 교체"             new-pin            "$(jq -r '.model' <<<"$OUT")"
# 오버라이드에 없는 키(cwd_policy: isolated_tmp)가 병합으로 보존됐으면 워커 PWD는 루트가 아니다
case "$(jq -r '.stdout' <<<"$OUT")" in
  *"PWD: $ROOT"*|*"PWD: $(cd "$ROOT" && pwd -P)"*) echo "  FAIL: 오버라이드가 레코드를 통째로 교체(cwd_policy 유실)"; FAIL=$((FAIL+1));;
  *"PWD: "*) echo "  PASS: 오버라이드에 없는 키(cwd_policy) 보존 — 깊은 병합"; PASS=$((PASS+1));;
  *) echo "  FAIL: PWD 출력 없음"; FAIL=$((FAIL+1));;
esac
dispatch "$ROOT" gone "$ROOT/brief.md"
assert_eq       "null 로 지운 role → 미정의(exit 2)" 2             "$RC"
dispatch "$ROOT" custom "$ROOT/brief.md"
assert_eq       "오버라이드에서 추가한 커스텀 role 호출 가능" 0   "$RC"
assert_contains "커스텀 role 인자"               "--custom"         "$(jq -r '.stdout' <<<"$OUT")"

# 깨진 오버라이드 → 조용히 무시하지 않고 명확히 실패(exit 5)
echo '{broken' > "$ROOT/_local/backends.override.json"
dispatch "$ROOT" g "$ROOT/brief.md"
assert_eq       "깨진 오버라이드 → exit 5"      5                  "$RC"
assert_contains "사유 표면화"                  "backends"          "$ERR"

rm -rf "$ROOT"
finish

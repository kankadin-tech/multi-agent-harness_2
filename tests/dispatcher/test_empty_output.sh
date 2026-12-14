#!/usr/bin/env bash
# B2: 워커가 exit 0에 빈(공백뿐인) stdout을 내면 성공이 아니라 error(empty_output) — 폴백 체인을 탄다.
. "$(dirname "$0")/_lib.sh"
echo "B2 빈 stdout = 실패"

ROOT="$(new_root <<'JSON'
{"schema_version":"1","flavor":"claude","workers":{
  "t":{"call_type":"cli","model":"primary","approval_class":"worker","result_capture":"envelope",
       "timeout":10,"brief_mode":"path","cli":{"command":"agy","args_template":["-p","@brief"]},
       "fallbacks":[{"call_type":"cli","model":"fb","approval_class":"worker","result_capture":"envelope",
         "timeout":10,"brief_mode":"path","cli":{"command":"claude","args_template":["-p","@brief"]}}]},
  "nofb":{"call_type":"cli","model":"primary","approval_class":"worker","result_capture":"envelope",
       "timeout":10,"brief_mode":"path","cli":{"command":"agy","args_template":["-p","@brief"]}}}}
JSON
)"
echo "brief" > "$ROOT/brief.txt"
# 공백·개행만 내고 exit 0 하는 가짜 agy (권한 프롬프트를 못 띄운 agy의 실측 증상)
printf '#!/usr/bin/env bash\nprintf "  \\n\\t\\n"\nexit 0\n' > "$ROOT/_shared/bin/agy"; chmod +x "$ROOT/_shared/bin/agy"
fake_bin "$ROOT" claude 0

dispatch "$ROOT" t "$ROOT/brief.txt"
assert_eq "폴백 있음 → exit 0"           0    "$RC"
assert_eq "빈 출력 primary 건너뛰고 폴백" true "$(jq -r '.fallback_used' <<<"$OUT")"
assert_eq "폴백 모델로 실행"              fb   "$(jq -r '.model' <<<"$OUT")"

dispatch "$ROOT" nofb "$ROOT/brief.txt"
assert_eq       "폴백 없음 → exit 비0"       nonzero "$([ "$RC" -ne 0 ] && echo nonzero || echo zero)"
assert_eq       "status=error"              error   "$(jq -r '.status' <<<"$OUT")"
assert_contains "사유 empty_output"          empty_output "$(jq -r '.stderr_sanitized' <<<"$OUT")"
assert_eq       "워커 실제 exit_code(0) 보존" 0       "$(jq -r '.exit_code' <<<"$OUT")"

rm -rf "$ROOT"
finish

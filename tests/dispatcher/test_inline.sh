#!/usr/bin/env bash
# A8: brief @inline 전개 — 마커 전개가 명령 인자에 도달, 마커 없으면 무변경, 실패 경로 명확.
. "$(dirname "$0")/_lib.sh"
echo "A8 brief @inline 전개"

ROOT="$(new_root <<'JSON'
{"schema_version":"1","flavor":"claude","workers":{
  "w":{"call_type":"cli","model":"m","approval_class":"worker","result_capture":"envelope",
       "timeout":10,"brief_mode":"content","cwd_policy":"isolated_tmp",
       "cli":{"command":"agy","args_template":["--prompt","@brief_content"]}}}}
JSON
)"
# 인자 덤프 fake agy — 받은 프롬프트를 그대로 stdout으로 (전개 내용 도달 검증용)
printf '#!/usr/bin/env bash\nprintf "%%s" "$*"\n' > "$ROOT/_shared/bin/agy"
chmod +x "$ROOT/_shared/bin/agy"

echo "SECRET-TOKEN-XYZ 는 이 파일에만 있다" > "$ROOT/fact.md"

# 1) 마커 brief → 파일 전문이 프롬프트 인자에 포함, 마커 줄은 치환됨
printf '질문에 답하라\n@inline: %s/fact.md\n끝\n' "$ROOT" > "$ROOT/b-marker.md"
dispatch "$ROOT" w "$ROOT/b-marker.md"
assert_eq "마커 brief → exit 0" 0 "$RC"
assert_contains "인라인 전문이 프롬프트에 도달" "SECRET-TOKEN-XYZ" "$OUT"
assert_contains "INLINE 섹션 헤더 존재" "=== INLINE:" "$OUT"
case "$OUT" in *"@inline:"*) echo "  FAIL: 마커 줄이 치환되지 않음"; FAIL=$((FAIL+1));;
  *) echo "  PASS: 마커 줄 치환됨"; PASS=$((PASS+1));; esac

# 2) 마커 없는 brief → 원문 그대로(무변경 경로), INLINE 섹션 없음
printf '마커 없는 본문 PLAIN-ONLY\n' > "$ROOT/b-plain.md"
dispatch "$ROOT" w "$ROOT/b-plain.md"
assert_eq "마커 없음 → exit 0" 0 "$RC"
assert_contains "원문 그대로 전달" "PLAIN-ONLY" "$OUT"
case "$OUT" in *"=== INLINE:"*) echo "  FAIL: 무마커인데 INLINE 섹션 생성"; FAIL=$((FAIL+1));;
  *) echo "  PASS: 무마커 무변경"; PASS=$((PASS+1));; esac

# 3) 없는 파일 마커 → 백엔드 호출 전 exit 6, 사유 표면화
printf '@inline: %s/no-such-file.md\n' "$ROOT" > "$ROOT/b-missing.md"
dispatch "$ROOT" w "$ROOT/b-missing.md"
assert_eq "인라인 대상 없음 → exit 6" 6 "$RC"
assert_contains "실패 사유 표면화" "인라인" "$ERR"

# 4) C: 하네스 루트 밖 파일은 전개 거부(exit 8) — 외부 모델 프롬프트에 실리지 않는다
OUTSIDE="$(mktemp -d)"
echo "OUTSIDE-SECRET" > "$OUTSIDE/leak.md"
printf '@inline: %s/leak.md\n' "$OUTSIDE" > "$ROOT/b-outside.md"
dispatch "$ROOT" w "$ROOT/b-outside.md"
assert_eq       "루트 밖 대상 → exit 6(디스패처) / 전개기 exit 8" 6 "$RC"
assert_contains "루트 밖 사유"                "하네스 루트 밖" "$ERR"
case "$OUT" in *OUTSIDE-SECRET*) echo "  FAIL: 루트 밖 내용이 프롬프트에 실림"; FAIL=$((FAIL+1));;
  *) echo "  PASS: 루트 밖 내용 미전개"; PASS=$((PASS+1));; esac
bash "$REPO/_shared/adapters/expand_brief.sh" "$ROOT/b-outside.md" >/dev/null 2>&1
assert_eq       "expand_brief.sh 단독 실행 exit 8"  8 "$?"

# 5) 루트 안 심링크가 밖을 가리키면 실경로 기준으로 거부
ln -s "$OUTSIDE/leak.md" "$ROOT/link.md"
printf '@inline: %s/link.md\n' "$ROOT" > "$ROOT/b-link.md"
dispatch "$ROOT" w "$ROOT/b-link.md"
assert_eq "밖을 가리키는 심링크 → 거부" 6 "$RC"

# 6) MULTIAGENT_INLINE_ALLOW 접두사(콜론 구분)로 예외 허용
OUT="$(MULTIAGENT_INLINE_ALLOW="/nonexistent:$(cd "$OUTSIDE" && pwd -P)" MULTIAGENT_ROOT="$ROOT" PATH="$ROOT/_shared/bin:$PATH" bash "$DISPATCHER" w "$ROOT/b-outside.md" 2>/dev/null)"; RC=$?
assert_eq       "허용 접두사 → exit 0"        0 "$RC"
assert_contains "허용 접두사 → 전개됨"        "OUTSIDE-SECRET" "$OUT"

rm -rf "$ROOT" "$OUTSIDE"
finish
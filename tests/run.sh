#!/usr/bin/env bash
# v2 자동화 테스트 러너 — 결정적/오프라인 테스트만 (외부·유료 모델 호출 없음).
# 종료코드 0 = 전부 PASS, 비0 = 하나라도 FAIL.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fail=0

echo "== python tests =="
for t in "$HERE"/test_*.py; do
  [ -f "$t" ] || continue
  echo "-- $(basename "$t")"
  python3 "$t" || fail=1
done

echo
echo "== dispatcher tests =="
for t in "$HERE"/dispatcher/test_*.sh; do
  [ -f "$t" ] || continue
  echo "-- $(basename "$t")"
  bash "$t" || fail=1
done

echo
echo "== mah plugin tests (runtime · admin · docs) =="
for t in "$HERE"/mah_runtime/test_*.py "$HERE"/mah_admin/test_*.py "$HERE"/mah_docs/test_*.py; do
  [ -f "$t" ] || continue
  echo "-- $(basename "$(dirname "$t")")/$(basename "$t")"
  python3 "$t" || fail=1
done

REPO="$(cd "$HERE/.." && pwd)"
echo
echo "== system invariants (정본 루트) =="
inv_out="$(bash "$REPO/_shared/check-invariants.sh")"; inv_rc=$?
printf '%s\n' "$inv_out" | tail -2
[ "$inv_rc" -eq 0 ] || fail=1

echo
echo "== templates/claude drift (sync check) =="
python3 "$REPO/plugins/multi-agent-starter/skills/configure-multiagent/generator/sync_claude_template.py" || fail=1

echo
if [ "$fail" -eq 0 ]; then echo "ALL TESTS PASS"; else echo "SOME TESTS FAILED"; fi
exit "$fail"

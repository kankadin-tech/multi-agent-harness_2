# Log — [작업명]

<!-- append-only. 기존 줄 수정·삭제는 hook이 거부한다. -->
<!-- 형식: [YYYY-MM-DD HH:MM] [TAG] 내용 -->
<!-- TAG: DECISION | WORKER_CALL | VERIFICATION | ERROR | APPROVAL | COMPLETE -->
<!-- timestamp 명령어: date +"%Y-%m-%d %H:%M" -->

<!--
========================================
형식 예시 — 이 HTML 주석 안의 줄은 실제 호출로 세지 않는다. 사용 시 블록째 삭제해도 된다.
========================================
[YYYY-MM-DD HH:MM] [DECISION] routing 참조 → codex-main(구현) + codex-critic(검증) 선택. gemini 제외 (이미지 없음)
[YYYY-MM-DD HH:MM] [APPROVAL] codex-main 사용자 승인. purpose: 설계 기반 구현·테스트 (engineer)
[YYYY-MM-DD HH:MM] [WORKER_CALL] codex-main brief 전달. input: context.md + sources/spec.md
[YYYY-MM-DD HH:MM] [VERIFICATION] codex-main result 검토 — output_format OK, constraints OK, paths OK
[YYYY-MM-DD HH:MM] [DECISION] codex-critic 호출 결정. 산출물 리뷰·비평 필요
[YYYY-MM-DD HH:MM] [COMPLETE] 작업 완료. 교훈: _local/learnings.md
========================================
-->

<!-- 이 아래부터 실제 로그 기록 -->

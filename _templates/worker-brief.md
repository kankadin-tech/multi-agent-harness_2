# Brief — [worker-role] / [작업명]

<!-- HARD LIMIT: 1200자 한글 / 240단어 영문 (wc -m / wc -w). 파일 내용 inline 금지. 경로만 전달. -->
<!-- worker가 추론할 수 있는 것은 쓰지 말 것. -->
<!-- 아래 첫 평문 1줄 = 이 brief의 한 줄 목적. mat 모니터가 이 줄을 워커 목적으로 표시(KI-1 fix). 반드시 실제 목적으로 교체할 것 — placeholder 방치 금지. -->

[한 줄 목적 — 이 worker가 이 작업에서 완료해야 하는 것]

## Worker 행동 규약 (고정 — 모든 brief에 그대로 유지, 삭제 금지)

- 요청 범위만 최소로. 사변적 추상화·기능 추가 금지
- 외과수술식 수정: 기존 스타일 유지, 무관 코드 비접촉
- 사용자 대화 채널 없음: 가정은 명시하고, 불확실·불일치는 result의 Issues/Caveats에 표면화

## Execution Context (codex-main / codex-critic 필수)

```yaml
target_repo: /absolute/path/to/repo    # 작업 대상 절대 경로 (없으면 N/A)
write_scope: none             # none | tasks-only | "src/**, tests/**" 등 패턴
                              # 외부 repo 쓰기는 task.md workers_approved에 별도 승인 필요
```

## Objective

한 문장. 이 worker가 완료해야 하는 것.

## Input

```
# 파일 경로로만 참조. 내용을 여기에 붙여넣지 말 것.
task:    tasks/<task-name>/task.md
context: tasks/<task-name>/context.md
sources: tasks/<task-name>/sources/<file>
# gemini 등 격리 cwd 워커가 읽어야 하는 텍스트 파일: '@inline: /절대/경로' 한 줄(줄 시작).
#   디스패처가 전문을 프롬프트에 전개한다(파일 읽기 도구 불요). 근거: isolated_tmp에서
#   격리 밖 read_file은 권한 프롬프트→비대화 자동 거부로 사망(온디바이스 실측 2026-08-23).
# gemini 이미지/PDF 검수: 분석 대상의 절대경로를 본문에 직접 적는다(아래 예). --add-dir 쓰지 말 것.
#   단 격리 cwd에서 미디어 경로 접근도 거부될 수 있음 — 실패 시 task_dir 정책 워커나 오케스트레이터 경유로 대체.
# image: /absolute/path/to/thumb.png
```

## Constraints

- 제약 1
- 제약 2

## Output Format

결과물 형식을 정확히 명시:
- 파일 위치: `tasks/<task-name>/workers/<role>/result.md`
- 형식: Markdown | JSON | Code | Diff
- 구조: (예: 섹션명 또는 코드 블록 형식)

## Do NOT

- 하지 말아야 할 것 1
- 하지 말아야 할 것 2

## Prior Results (해당 시)

```
# 선행 worker 결과가 있으면 경로만 명시
claude-main result: tasks/<task-name>/workers/claude-main/result.md
```

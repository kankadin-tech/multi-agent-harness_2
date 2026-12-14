# 볼트 브리지 — 하네스 산출물 → LLM Wiki 볼트

하네스 task 산출물을 기존 LLM Wiki 볼트(knot 계열)에 **기록 → 분류 → 분석 → 연결**하기 위한
단방향 브리지. 명령은 `mah export`.

## 철학: 볼트 무수정, inbox만 사용

knot 계열 볼트의 데이터 흐름은 이미 외부 산출물을 받도록 설계돼 있다:

```
inbox → /inbox 트리아지 → raw → /ingest → wiki → graphify
 (기록)      (분류)             (분석·연결)
```

`inbox/`는 캡처 마찰 0인 곳이다(frontmatter 강제 없음). 그래서 브리지는 **inbox에 capture 파일만
떨군다.** 볼트의 스킬·설정·지침 파일은 건드리지 않고, 분류·분석·연결은 볼트가 자기 페이스로 한다.

| 요구 | 담당 | 수단 |
|---|---|---|
| 기록 | 하네스 브리지 | `mah export` → `inbox/notes/<도메인>/` |
| 분류 | 볼트 `/inbox` | 도메인 판정(브리지는 지정 도메인 또는 `_misc`로 두고 위임) |
| 분석 | 볼트 `/ingest` | raw → wiki 페이지화 |
| 연결 | 볼트 wiki/graphify | 양방향 링크·그래프 |

## 사용법 (task 완료 시 자동 + 수동 보조)

task가 `done`이 되면 Lifecycle 완료 단계가 `mah export <task>` 1건을 실행한다. 아래는 그 자동 경로가
쓰는 명령이자 재전송·옵션 지정을 위한 수동 형태다:

```bash
mah export <task>                      # 1건
mah export <task-a> <task-b>           # 여러 건
mah export --all                       # tasks/ 전체 배치
mah export <task> --dry-run            # 미리보기(쓰지 않음)
mah export <task> --domain <도메인>     # 목적지 폴더·frontmatter 도메인을 함께 유도
mah export <task> --media copy         # 이미지·PDF를 볼트로 복사(기본은 경로 참조)
```

그 다음 **볼트에서**(별도 세션): `cd <vault> && claude` → `/inbox` → `/ingest`.

**fail-open**: 볼트가 없거나 export가 비0으로 끝나면 건너뛰고 그 사실만 사용자에게 보고한다.
export 실패가 task 완료를 막지 않는다. 성공하면 `log.md`에 `[DECISION] 볼트 export: <inbox 경로>`.

## 볼트 경로·목적지 설정

- **볼트 경로**: `--vault` > `KNOT_VAULT` > `_local/vault.config`(`vault=`) > 기본값. `~`/`$HOME` 확장.
- **목적지 하위경로**: `--inbox-dir` > `_local/vault.config`(`inbox_dir=`) > `inbox/notes/_misc`.
  볼트 `/inbox` 규약상 `inbox/{타입}/{도메인}` 구조 권장 — 예: `inbox_dir=inbox/notes/co-work`
  → type=notes, domain=co-work로 트리아지돼 기존 `/inbox`·`/ingest` 그대로 동작.
  절대경로·`..` 금지(볼트 밖 탈출 차단).
- **기본 도메인**: `_local/vault.config`의 `domain=`이 `--domain` 누락 시 안전망.
- 목적지가 `inbox/notes/<도메인>`이면 볼트에 `inbox/notes/`가 있을 때 그 도메인 폴더를 만든다(ingest가 비운
  도메인 폴더를 정리하기 때문). 그 밖의 경로(`--inbox-dir`로 지정한 것 등)는 없으면 거부된다 —
  `mkdir -p` 후 재실행.

프로젝트마다 다른 볼트·목적지를 쓰려면 `_local/vault.config`만 고친다(없으면 동거 루트의
`_shared/vault.config`를 차선으로 읽는다).

## 떨어지는 파일

- 노트: `<vault>/inbox/notes/<도메인>/harness_<slug>.md`(날짜는 파일명이 아니라 frontmatter에)
  - 파일명이 안정적이라 **재export는 같은 노트를 in-place 갱신**(중복 파편화 없음)
  - **no-clobber**: 대상이 하네스 산출물이 아니면(`source: harness` 없음) 거부(사용자 파일 보호)
  - slug은 유니코드 보존 — 한글 task명도 안전
- frontmatter: 볼트 note 규약(`type/date_created/domain/topics/tags/status/related`)
  + provenance(`source: harness`, `harness_task`, `harness_root`, `exported_at`)
- 본문: task Goal + 워커별 `result.md` 전문 + artifacts
- 명시한 task가 없거나(`../` 등 잘못된 이름 포함) 실패하면 비0 종료

### `--media` 처리

- `ref`(기본): 모든 아티팩트를 절대경로 참조만. 볼트로 blob 복사 없음(가장 안전)
- `copy`: 볼트 규약대로 분류 복사 + Obsidian 임베드·링크
  - 이미지(png/jpg/svg…) → 노트와 같은 폴더에 복사, `![[..]]` 임베드. 이미지는 볼트 `.gitignore`에
    보통 미포함이라 git 추적될 수 있다 — 원치 않으면 기본 `ref`
  - PDF·오피스 문서(pdf/docx/pptx/xlsx) → `inbox/papers/_misc/`에 복사(볼트 PDF 홈), `[[..]]` 링크.
    그 폴더가 없으면 볼트 폴더를 만들지 않고 경로 참조로 폴백
  - 텍스트·기타(md/csv/json…) → 복사하지 않고 경로 참조

## 경계

- **단방향**: 하네스 → 볼트 inbox. 역방향 쓰기 없음
- **볼트 쓰기 범위**: inbox 노트 폴더(+ `--media copy` 시 papers 폴더)의 **신규 파일뿐**.
  기존 파일·다른 폴더·볼트 스킬/설정은 손대지 않음
- **안전 실패**: 볼트·대상 폴더가 없으면 쓰지 않고 에러로 중단

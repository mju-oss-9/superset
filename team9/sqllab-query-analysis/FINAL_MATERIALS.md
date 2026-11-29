# SQL Lab 쿼리 사전 분석 — 최종 보고서용 자료

최종 보고서에 옮겨 쓸 자료를 한곳에 모았다: 화면 캡처, 수정·추가한 파일, 테스트 결과, 중간보고서 설계와 달라진 점. 2026-11-29 기준이다. 더 자세한 경과는 `REPORT.md`와 `PROGRESS.md`에, 기능 설명은 `team9/features/sqllab-query-analysis.md`에, 시연 순서는 `DEMO.md`에 있다.

## 1. 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 기능 | SQL Lab에서 Run을 누르면 실행 전에 SQL을 정적으로 분석해 위험한 패턴(조건 없는 JOIN, 조건 없는 UPDATE/DELETE 등)을 알려 주고, 위험 수준이면 확인을 받는다 |
| 대상 | Apache Superset 6.1.0, 기능 플래그 `SQLLAB_QUERY_ANALYSIS`(기본 꺼짐) |
| 저장소·브랜치 | `leejin727/superset`, `feature/sqllab-query-analysis` |
| 규모 | 기능 코드와 테스트 32개 파일, 7,540줄 추가·22줄 삭제. 그중 테스트 파일 13개가 4,798줄 |
| 규칙 | R1 조건 없는 JOIN(위험), R2 WHERE 없는 SELECT(정보), R3 `SELECT *`(정보), R4 LIMIT 없는 SELECT(정보, 기본 끔), R5 조건 없는 UPDATE/DELETE(위험) |
| 분석 방식 | sqlglot으로 파싱한 구문 트리만 본다. 분석 자체는 대상 DB에 아무것도 보내지 않는다 |

## 2. 화면 캡처

모두 `team9/sqllab-query-analysis/screenshots/`에 있다. 실제 브라우저(Playwright, Chromium, 1440×900)로 examples DB에 대고 찍었다.

| 파일 | 화면 | 보고서에서 쓸 곳 |
| --- | --- | --- |
| `00-toolbar.png` | 편집기 툴바의 분석(벌레)·설정(톱니) 버튼 | 화면 구성 |
| `01-clean-query.png` | 정상 쿼리. 배너 없이 실행됨 | 동작: 문제 없는 쿼리 |
| `02-select-star-info-banner.png` | `SELECT *`. 편집기 아래 파란 정보 배너, 실행됨 | 동작: 정보 수준 |
| `03-banner-collapsed.png` | 배너를 접은 모습 | 화면 구성 |
| `04-danger-confirm-modal.png` | 쉼표 조인. 빨간 배너와 "Run this query anyway?" 모달 | 동작: 위험 수준 (대표 화면) |
| `05-danger-after-cancel.png` | 모달에서 Cancel한 뒤. 실행되지 않음 | 동작: 취소 |
| `06-danger-run-anyway.png` | Run anyway 뒤. 90행 | 동작: 확인 후 실행 |
| `07-settings-modal.png` | 설정 모달. 규칙별 스위치와 수준, 확인 기준 | 설정 |
| `08-r1-off-runs-directly.png` | R1을 끈 뒤 쉼표 조인. 모달 없이 실행, 정보 배너 | 설정 반영 |
| `09-dont-ask-again.png` | 모달의 "Don't ask again in this tab" | 설정 |
| `10-hotkey-two-statements-modal.png` | 두 문장 중 한 문장을 단축키로 실행. 모달이 문장 번호를 알려 줌 | 단축키, 여러 문장 |
| `11-flag-off.png` | 플래그를 끈 화면(프론트에서 끔). 버튼·배너·모달 없음 | 플래그 끔 |
| `12-r1-cte-first-runs.png` | 한 행짜리 CTE를 앞에 쓴 CROSS JOIN. 배너 없이 실행 | R1 판정 방식 |
| `13-r1-on-true-confirm.png` | `JOIN ... ON TRUE`. 빨간 배너와 모달 | R1 판정 방식 |
| `14-server-flag-off.png` | 서버에서 플래그를 끈 화면. 버튼 없음, 쉼표 조인이 바로 실행됨 | 플래그 끔 |

찍은 날: 00~11번은 11-24, 12·13번은 11-25, 14번은 11-29. 그 사이 프론트엔드 코드는 바뀌지 않았다.

## 3. 수정·추가한 파일

`git diff --numstat 6.1.0..HEAD` 기준이다(`team9/` 문서 제외).

백엔드

| 구분 | 파일 | 줄 수 | 내용 |
| --- | --- | --- | --- |
| 신규 | `superset/sql/analyze.py` | 1,353 | 규칙 엔진. 규칙 5개, 수준, 결과 구조, `analyze_script()`·`analyze_sql()` |
| 신규 | `superset/commands/sql_lab/analyze.py` | 134 | `QueryAnalysisCommand`. DB 조회, 템플릿 렌더링, 규칙 설정 합치기 |
| 수정 | `superset/sqllab/api.py` | +90 | `POST /api/v1/sqllab/analyze/` |
| 수정 | `superset/sqllab/schemas.py` | +32 −1 | 요청 스키마 |
| 수정 | `superset/config.py` | +24 | 기능 플래그, 규칙 기본값 |
| 수정 | `docs/static/feature-flags.json` | +6 | 기능 플래그 문서 데이터(스크립트로 생성) |
| 신규 | `tests/unit_tests/sql/test_analyze.py` | 2,017 | 규칙 엔진 테스트 |
| 신규 | `tests/unit_tests/commands/sql_lab/test_analyze.py` | 362 | 커맨드·스키마 테스트 |
| 수정 | `tests/integration_tests/sql_lab/api_tests.py` | +166 | API 통합 테스트 7개 |

프론트엔드 (`superset-frontend/` 아래)

| 구분 | 파일 | 줄 수 | 내용 |
| --- | --- | --- | --- |
| 신규 | `src/SqlLab/components/AnalyzeQueryButton/index.tsx` | 67 | 분석 버튼 |
| 신규 | `src/SqlLab/components/QueryAnalysisPanel/index.tsx` | 170 | 결과 배너 |
| 신규 | `src/SqlLab/components/QueryAnalysisConfirmModal/index.tsx` | 95 | 확인 모달 |
| 신규 | `src/SqlLab/components/QueryAnalysisSettingsModal/index.tsx` | 200 | 설정 모달 |
| 신규 | `src/SqlLab/utils/queryAnalysisSettings.ts` | 167 | 설정 기본값·저장·검증 |
| 수정 | `src/SqlLab/components/SqlEditor/index.tsx` | +179 −9 | Run 가로채기, 툴바 버튼, 배너, 모달 |
| 수정 | `src/SqlLab/actions/sqlLab.ts` | +114 −3 | `analyzeQuery()`, 설정 액션 |
| 수정 | `src/SqlLab/reducers/sqlLab.ts` | +46 | 액션 처리 |
| 수정 | `src/SqlLab/reducers/getInitialState.ts` | +3 | 초기 상태 |
| 수정 | `src/SqlLab/types.ts` | +41 | 타입 |
| 수정 | `src/SqlLab/middlewares/persistSqlLabStateEnhancer.ts` | +12 −9 | 분석 상태를 localStorage 저장에서 제외 |
| 수정 | `src/SqlLab/utils/reduxStateToLocalStorageHelper.ts` | +8 | 제외할 키 목록 |
| 수정 | `packages/superset-ui-core/src/utils/featureFlags.ts` | +1 | `FeatureFlag.SqllabQueryAnalysis` |
| 신규 | 테스트 7개(`*.test.ts(x)`) | 1,788 | 컴포넌트 4개, SqlEditor 통합, 미들웨어, 설정 유틸 |
| 수정 | 테스트 3개 | +465 | 액션, 리듀서, 초기 상태 |

문서와 확인 도구 (`team9/`, 24개 파일): 기능 문서, `REPORT.md`, `PROGRESS.md`, `DEMO.md`, 이 문서, 지시서 `TASK.md`, 브라우저 확인 스크립트 3개, 화면 캡처 15장.

## 4. 테스트 결과

2026-11-29에 최종 코드로 다시 돌린 결과다. 모두 Docker 컨테이너 안에서 실행했다.

| 대상 | 결과 |
| --- | --- |
| 규칙 엔진 (`tests/unit_tests/sql/test_analyze.py`) | 716 통과 |
| 커맨드·스키마 (`tests/unit_tests/commands/sql_lab/test_analyze.py`) | 22 통과 |
| 기존 SQL 파서 테스트 (`tests/unit_tests/sql/parse_tests.py`, 회귀 확인) | 489 통과 |
| API 통합 (`tests/integration_tests/sql_lab/api_tests.py` 전체) | 23 통과 (새로 쓴 것 7) |
| 백엔드 단위 테스트 전체 (`tests/unit_tests`) | 5,284 통과, 8 실패, 4 건너뜀. 실패 8개는 모두 `tests/unit_tests/scripts/tag_latest_release_test.py`다. 릴리스 태그용 셸 스크립트를 git 저장소 안에서 돌려 보는 테스트인데, 컨테이너에는 `.git`이 없어서 실패한다. 이 기능이 건드린 파일이 아니다 |
| 프론트엔드 Jest (SQL Lab 관련 17개 파일) | 276 통과, 1 건너뜀(원래 건너뛰게 돼 있던 테스트). 새로 쓴 것 121 |
| 프론트엔드 타입 검사 (개발 서버의 전체 검사) | `No typescript errors found.` |
| 브라우저 자동 확인 (`check.js` / `r1check.js` / `flagcheck.js`) | 54 / 16 / 7 통과 (앞의 둘은 11-25, 마지막은 11-29). `flagcheck.js`는 서버에서 플래그를 끈 상태를 본다. 이때 분석 API는 404를 돌려준다 |
| 린트 (`pre-commit run --all-files`) | 이 브랜치가 바꾼 파일에는 문제 없음. 훅별 결과는 아래 |

새로 쓴 자동 테스트는 백엔드 745개(716 + 22 + 7), 프론트엔드 121개다.

pre-commit 훅별 결과 (11-29, 컨테이너 안의 임시 복제본에서 실행)

- 통과: auto-walrus, mypy 두 가지, ruff, ruff-format, 파일 끝·공백·YAML·디버그 구문·큰 파일 검사, 금지 함수 검사, DB 엔진 스펙 검사, 기능 플래그 문서 동기화. 훅이 고친 파일은 없다.
- pylint 훅은 실패로 나온다. 이 훅은 로컬 `master`와 비교해 바뀐 파일을 검사하는데, 이 브랜치는 6.1.0 태그에서 갈라져서 6.1.0 릴리스 쪽 파일 117개가 대상이 된다. 메시지 80개는 모두 이 브랜치가 바꾸지 않은 파일 4개의 기존 경고(W9001)다. 이 브랜치가 바꾼 Python 파일 5개만 같은 옵션으로 돌리면 10.00/10이고 메시지가 없다.
- 프론트엔드 훅은 Node가 필요해서 프론트 컨테이너에서 바뀐 파일 23개에 대해 따로 돌렸다. prettier 통과, oxlint 오류 0(경고 21개는 모두 기존 줄), custom rules 오류 0. 타입 검사는 개발 서버의 전체 검사로 대신했다.
- helm-docs 훅은 Go 도구가 필요해서 건너뛰었다. helm 파일은 바꾸지 않았다.

그 밖의 확인

- R1 판정: 지시서의 예 36개가 모두 맞다. 구현을 보지 않은 검토자가 두 차례 약 1,100개 쿼리로 반례를 찾았고, 나온 버그는 고치고 나머지는 한계로 적었다(`REPORT.md` 11절).
- 분석 API 응답 시간(실제 서버): 보통 쿼리는 중앙값 9~26ms. 조인이 있는 UNION 200개짜리 19KB 쿼리는 중앙값 144ms, p95 379ms로 p95가 목표 0.3초를 넘는다(대부분 파싱 시간이다).

돌리지 않은 것: 백엔드 통합 테스트 전체(SQL Lab API 파일만 돌렸다), 프론트엔드 전체 테스트와 전체 타입 명령(메모리 한계), PostgreSQL 외 DB에 실제로 연결한 확인.

## 5. 중간보고서 설계와 달라진 점

규칙

| 항목 | 중간보고서 설계 | 실제 구현 | 이유 |
| --- | --- | --- | --- |
| R1 판정 방식 | 조인마다 본다. `CROSS JOIN`이면 바로 해당, 그 외는 WHERE에 두 테이블을 잇는 등호가 없을 때 해당 | SELECT·UPDATE·DELETE마다 두 단계로 본다. (1) 한 행임이 증명된 소스는 빼고 (2) 나머지 소스가 조건으로 모두 이어져 있는지 본다. 적는 순서와 조인 문법은 결과를 바꾸지 않는다 | 설계대로면 `CROSS JOIN ... WHERE a.id = b.id`나 한 행짜리 집계 서브쿼리와의 조인 같은 안전한 쿼리에 매번 모달이 뜨고, `ON TRUE`나 두 덩어리로 나뉜 조인은 놓친다 |
| R1 연결 조건 | WHERE 안의 등호, 양쪽이 모두 열 | ON·WHERE에서 두 소스의 열을 함께 쓰는 조건(함수로 감싼 비교, 범위 조건 포함), `USING`, `NATURAL`. `NOT`·`<>`와 한쪽 가지만 잇는 OR는 제외. 외부 조인의 ON은 남는 쪽 테이블끼리 잇지 않는다 | 등호만 보면 `BETWEEN` 같은 정상 범위 조인이 걸리고, ON이 있다는 것만 보면 `ON TRUE`를 놓친다 |
| R1 제외 대상 | `LATERAL`, `UNNEST`는 제외 | 무조건 제외하지 않는다. 다른 테이블의 열을 읽으면 그 테이블과 이어진 것으로 본다. 테이블 함수, `CROSS APPLY`, ClickHouse `ARRAY JOIN`도 같다 | 다른 테이블을 읽지 않는 `generate_series(1, 3)` 같은 것은 실제로 행을 곱한다 |
| R1 이름 비교 | 언급 없음 | CTE 이름과 별칭을 DB 방언의 대소문자·따옴표 규칙대로 비교한다 | PostgreSQL에서 `"M"`과 `m`은 다른 이름이다 |
| R2·R3·R4 범위 | SELECT 문 | 가장 바깥 SELECT만 본다(UNION이면 각 가지) | `EXISTS (SELECT * ...)` 같은 흔한 관용구에 걸리지 않게 |
| R4 | `get_limit_value()`가 None | FROM이 없는 쿼리는 제외하고 `FETCH FIRST n ROWS`도 제한으로 인정한다 | `SELECT 1`에 LIMIT을 요구할 이유가 없다 |
| R5 | UPDATE·DELETE에 WHERE가 없음 | JOIN 조건으로 걸러지는 문장(`UPDATE a JOIN b ON ... SET`)과 `MERGE` 안의 UPDATE는 제외 | 독립 검토에서 나온 오탐 |
| 분석 실패 | 파싱 실패는 "분석 불가" 항목 | 규칙 하나가 예외를 내도 나머지 규칙의 결과는 돌려주고, 파서의 예외와 템플릿 렌더링 실패도 "분석 불가"로 돌려준다 | "분석 실패가 실행을 막지 않는다"를 모든 경로에서 지키려고 |

API

| 항목 | 중간보고서 설계 | 실제 구현 | 이유 |
| --- | --- | --- | --- |
| 플래그가 꺼졌을 때 | 언급 없음 | 엔드포인트가 404를 돌려준다 | "꺼지면 기존과 같다"를 백엔드에서도 지키려고 |
| 함수 구성 | `analyze_script()` | `analyze_sql()`, `analysis_unavailable()` 추가. `analyze_script()`는 그대로 | 파싱 실패 처리를 한곳에 모으려고 |
| DB 접근 권한 | `estimate`와 같은 확인 | 같은 호출을 쓰지만, 6.1.0의 그 호출은 DB만 넘기면 아무것도 거부하지 않는다. 실제 관문은 SQL Lab 읽기 권한과 DB 존재 여부다 | 상위 코드의 동작이다. 분석 결과는 보낸 SQL에만 의존하므로 데이터가 새는 경로는 아니다 |

프론트엔드

| 항목 | 중간보고서 설계 | 실제 구현 | 이유 |
| --- | --- | --- | --- |
| 실행할 SQL | 분석이 끝나면 기존 실행 함수를 그대로 호출 | Run을 누른 순간의 SQL을 잡아 두고, 그 SQL을 분석하고 실행한다 | Ctrl+Shift+Enter는 문장을 선택 → 실행 → 선택 해제를 한 번에 한다. 분석을 기다리는 동안 선택이 풀리면 편집기 전체가 실행된다 |
| 고친 파일 | 설계 표의 파일 | 표에 없는 `persistSqlLabStateEnhancer.ts`도 고쳤다 | 분석 결과를 localStorage에 저장하지 않으려면 실제로 저장하는 이 파일에서 걸러야 한다 |
| 분석 요청 | 언급 없음 | 재시도 없이 5초에서 끊고, 실패하면 쿼리를 그대로 실행한다. 분석을 기다리는 동안의 두 번째 Run은 무시한다 | 기본 설정은 3번 재시도라 Run이 3초 넘게 멈출 수 있고, 연타하면 쿼리가 두 번 실행된다 |
| 배너 | 편집기 아래 배너 | 제목 한 줄과 최대 3줄 목록의 압축형 | 처음 구현은 항목 3개일 때 편집기를 거의 가렸다(브라우저에서 발견) |
| 설정 모달 | 자동 분석, 확인 기준, 규칙별 설정 | 기능 전체 스위치를 추가 | 설정 타입의 `enabled`를 바꿀 수단이 필요했다 |
| 수동 분석 | 분석 버튼 | 문제가 없으면 토스트로 알린다 | 배너가 안 뜨면 버튼을 눌러도 반응이 없어 보인다 |

하지 않은 것

| 항목 | 이유 |
| --- | --- |
| EXPLAIN 연동 | 설계에서 확장 단계로 둔 범위 밖 항목이다. 응답의 `explain`은 항상 `null`이다 |
| 배너 항목을 눌러 해당 문장으로 커서 이동 | 설계가 "어려우면 생략"으로 둔 항목. 범위 밖 파일을 고쳐야 했다. 대신 "Statement 2:"처럼 문장 번호를 붙였다 |
| 서버 기본 규칙을 SQL Lab 화면에 반영 | 범위 밖 파일을 고쳐야 해서, 한계로 적기로 결정했다. `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES`는 `rules`를 보내지 않는 API 호출에만 적용된다 |

## 6. 알려진 한계

보고서의 한계 절에 쓸 것만 추렸다. 전체는 기능 문서 8절에 있다.

- 정적 분석이라 실제 행 수, 인덱스, 기본키를 모른다. 한 행임을 SQL만으로 증명할 수 없으면 여러 행으로 본다.
- R1은 범위 조건과 한정자 없는 열을 넉넉하게 연결로 봐서 놓치는 곱이 있고, 조건 안의 서브쿼리는 연결로 보지 않아서 상관 서브쿼리로 붙이는 최신 행 조인은 곱이 아닌데 걸린다.
- 배너는 마지막 분석 결과다. SQL을 고쳐도 다음 분석 전까지 남는다.
- 화면 문구는 영어뿐이다.
- 사용자 설정은 브라우저에 저장된다. 서버 기본 규칙은 SQL Lab 화면에 반영되지 않는다.

# SQL Lab 쿼리 사전 분석

SQL Lab에서 Run을 누르면 쿼리를 실행하기 전에 SQL을 정적으로 분석해 위험한 패턴을 알려 주는 기능이다. 분석은 SQL 문자열을 파싱한 구문 트리(sqlglot AST)만 보고 판단하며, 분석 자체는 대상 데이터베이스에 아무것도 보내지 않는다.

- 대상: Apache Superset 6.1.0, 브랜치 `feature/sqllab-query-analysis`
- 기능 플래그: `SQLLAB_QUERY_ANALYSIS` (기본 꺼짐). 꺼져 있으면 SQL Lab은 6.1.0과 똑같이 동작한다.

## 1. 화면에서 보이는 것

| 위치 | 내용 |
| --- | --- |
| 편집기 툴바 | 벌레 모양 아이콘 = 분석 버튼(실행하지 않고 분석만), 톱니 아이콘 = 설정 |
| 편집기 바로 아래 | 분석 결과 배너. 수준에 따라 파랑(정보) / 노랑(주의) / 빨강(위험). 제목 한 줄과 항목 목록(최대 3줄, 넘으면 스크롤), 오른쪽에 "Hide details / Show details" |
| 확인 모달 | 결과가 확인 기준(기본: 위험) 이상이면 "Run this query anyway?" 모달이 뜬다. "Run anyway"를 눌러야 실행되고 "Cancel"이면 실행하지 않는다. "Don't ask again in this tab"을 체크하면 그 탭에서는 새로고침 전까지 다시 묻지 않는다 |
| 설정 모달 | 기능 켬/끔, 실행 시 자동 분석, 확인 기준, 규칙별 사용 여부와 수준, 기본값 복원 |

화면 캡처는 `team9/sqllab-query-analysis/screenshots/`에 있다.

## 2. 규칙

| ID | 규칙 | 걸리는 경우 | 기본 수준 | 기본 사용 |
| --- | --- | --- | --- | --- |
| R1 | 조건 없는 JOIN | `FROM a, b`, `a JOIN b`, `a CROSS JOIN b`에 두 테이블을 잇는 등호 조건이 없음. 세 형태를 같은 기준으로 보고, 방언에 따라 달라지지 않는다 | 위험 | 켬 |
| R2 | WHERE 없는 SELECT | FROM은 있는데 WHERE가 없음 | 정보 | 켬 |
| R3 | `SELECT *` | 열 목록에 `*` 또는 `t.*` | 정보 | 켬 |
| R4 | LIMIT 없는 SELECT | FROM은 있는데 LIMIT(또는 TOP, FETCH FIRST)이 없음 | 정보 | 끔 |
| R5 | 조건 없는 UPDATE/DELETE | WHERE가 없고 JOIN 조건으로 걸러지지도 않음 | 위험 | 켬 |

걸리지 않는 대표 사례

- R1: `FROM a, b WHERE a.id = b.id`, `a CROSS JOIN b WHERE a.id = b.id`, 한 행만 돌려주는 집계 서브쿼리나 CTE와의 조인(`CROSS JOIN (SELECT max(x) FROM t) m`, `WITH m AS (SELECT max(x) FROM t) ... CROSS JOIN m`), `NATURAL JOIN`, `JOIN ... USING`, `LATERAL`, `UNNEST`, 테이블 함수(`generate_series` 등)
- R2: `SELECT 1`처럼 FROM이 없는 쿼리
- R3: `SELECT COUNT(*) FROM t`
- R5: INSERT, CREATE, DROP, TRUNCATE, `MERGE ... WHEN MATCHED THEN UPDATE`, `UPDATE a JOIN b ON ... SET ...`

R1의 "한 행만 돌려주는 집계 서브쿼리"는 모든 선택 열이 집계 함수이고 GROUP BY가 없는 서브쿼리다. `COALESCE(max(x), 0)`, `max(x) - min(x)`처럼 집계만으로 만든 식도 집계 열로 본다. GROUP BY가 있거나, 집계가 아닌 열이 섞여 있거나(`SELECT k, max(x)`, `SELECT max(x), 1`), 윈도 함수(`max(x) OVER ()`)면 그대로 걸린다. 같은 쿼리를 CTE로 정의하고 그 이름으로 조인해도 똑같이 본다. CTE 이름은 가장 가까운 WITH 절에서 찾고, 스키마를 붙인 이름(`public.m`)은 CTE가 아니라 실제 테이블로 본다.

R2·R3·R4는 가장 바깥 SELECT만 본다(UNION이면 각 가지). CTE나 서브쿼리 안쪽은 보지 않는다. R1과 R5는 CTE·서브쿼리까지 문장 전체를 본다.

파싱할 수 없는 SQL은 오류를 내지 않고 "분석 불가"(`rule_id: "PARSE"`, 정보 수준) 항목 하나만 돌려준다.

수준은 `info < warning < danger` 순서이고, 쿼리 전체 수준은 항목 중 가장 높은 수준이다.

## 3. 동작 흐름

1. Run 버튼이나 단축키(Ctrl+R, Ctrl+Enter, Ctrl+Shift+Enter)를 누르면, 그 순간 실행될 SQL(선택 영역이 있으면 선택 영역)을 잡아 둔다.
2. 그 SQL을 `/api/v1/sqllab/analyze/`로 보낸다.
3. 결과가 확인 기준 미만이면 바로 실행하고, 항목이 있으면 배너를 보여 준다.
4. 확인 기준 이상이면 모달을 띄우고, "Run anyway"를 누르면 1번에서 잡아 둔 바로 그 SQL을 실행한다.
5. 분석 요청이 실패하면(서버 오류, 네트워크 오류, 5초 초과 등) 실행을 막지 않고 그대로 실행한다. 배너에는 분석하지 못했다고 표시된다.

분석을 거치지 않는 경로: 페이지를 열 때의 자동 실행(autorun), "CREATE TABLE AS" / "CREATE VIEW AS".

## 4. 켜는 방법

기능 플래그 `SQLLAB_QUERY_ANALYSIS`를 켠다. 둘 중 하나를 쓴다.

```python
# superset_config.py
FEATURE_FLAGS = {"SQLLAB_QUERY_ANALYSIS": True}
```

```bash
# 환경 변수
SUPERSET_FEATURE_SQLLAB_QUERY_ANALYSIS=true
```

로컬 Docker(light 구성)에서는 Git이 무시하는 `docker/.env-local`에 위 환경 변수 줄을 넣고 백엔드만 다시 만든다.

```bash
docker compose -f docker-compose-light.yml up -d --no-deps superset-light
```

끄려면 그 줄을 지우고 같은 명령을 실행한다.

## 5. 설정

### 사용자 설정 (브라우저)

툴바의 톱니 아이콘으로 연다. "Save"를 눌러야 적용되고 브라우저 localStorage의 `sqlLab.queryAnalysisSettings` 키에 JSON으로 저장된다. 사용자·브라우저별로 따로 저장된다.

| 항목 | 기본값 | 설명 |
| --- | --- | --- |
| Analyze queries | 켬 | 기능 전체. 끄면 분석 버튼과 배너가 사라지고 Run은 바로 실행된다 |
| Analyze automatically when a query is run | 켬 | 끄면 Run은 바로 실행되고, 분석 버튼으로만 분석한다 |
| Ask for confirmation before running | Danger findings | 확인 모달 기준: 위험 / 주의 이상 / 묻지 않음 |
| Rules | 위 표와 같음 | 규칙별 사용 여부와 수준 |

저장된 값이 손상돼 있으면 손상된 항목만 기본값으로 대체한다.

### 서버 기본값

`superset/config.py`의 `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES`. 이 값은 `rules`를 보내지 않는 API 호출에만 적용된다(일부 규칙이나 키만 보낸 호출에서는 빠진 부분에 적용된다). SQL Lab 화면은 요청마다 다섯 규칙의 사용자 설정을 모두 보내므로, 이 값을 바꿔도 SQL Lab 화면의 동작은 바뀌지 않는다. 화면의 기본값은 프론트엔드 코드(`src/SqlLab/utils/queryAnalysisSettings.ts`)에 따로 있다. 알려진 한계이며 코드는 그대로 두기로 했다(2026-11-24).

## 6. API

`POST /api/v1/sqllab/analyze/` — `can read on SQLLab` 권한이 있으면 호출할 수 있다(새 권한을 만들지 않았다).

요청

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `database_id` | integer | 예 | 대상 DB. SQL 방언을 정하는 데 쓴다 |
| `sql` | string | 예 | 분석할 SQL. 여러 문장 가능 |
| `catalog`, `schema` | string | 아니오 | |
| `template_params` | object | 아니오 | Jinja 템플릿 변수. 값이 있을 때만 템플릿을 렌더링한다 |
| `rules` | object | 아니오 | 규칙 ID별 `{enabled, level}`. 빠진 규칙·키는 서버 기본값 |
| `with_explain` | boolean | 아니오 | EXPLAIN 연동용으로 자리만 잡아 둔 필드. 아무 효과가 없다 |

예시

```bash
curl -X POST http://localhost:8088/api/v1/sqllab/analyze/ \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"database_id": 1, "sql": "SELECT * FROM bart_lines, project_management"}'
```

```json
{
  "result": {
    "level": "danger",
    "statement_count": 1,
    "findings": [
      {
        "rule_id": "R1",
        "level": "danger",
        "statement_index": 0,
        "message": "\"project_management\" is joined without a join condition, which produces a Cartesian product.",
        "detail": { "tables": ["bart_lines", "project_management"] }
      },
      {
        "rule_id": "R2",
        "level": "info",
        "statement_index": 0,
        "message": "The query has no WHERE clause, so every row is read.",
        "detail": { "tables": ["bart_lines"] }
      },
      {
        "rule_id": "R3",
        "level": "info",
        "statement_index": 0,
        "message": "SELECT * returns every column. List only the columns you need.",
        "detail": {}
      }
    ],
    "explain": null
  }
}
```

상태 코드

| 코드 | 경우 |
| --- | --- |
| 200 | 분석 완료. 항목이 없으면 `level: null`, `findings: []`. 파싱이나 템플릿 렌더링에 실패한 SQL도 200이며 `PARSE` 항목 하나가 온다 |
| 400 | 필수 필드 누락, 잘못된 수준 이름 등 요청 형식 오류 |
| 403 | SQL Lab 권한 없음 |
| 404 | DB가 없음. 기능 플래그가 꺼져 있을 때도 404 |

## 7. 수정·추가한 파일

백엔드

| 구분 | 파일 | 내용 |
| --- | --- | --- |
| 신규 | `superset/sql/analyze.py` | 규칙 엔진: `AnalysisLevel`, `Finding`, `AnalysisResult`, `QueryRule`과 규칙 5개, `analyze_script()`, `analyze_sql()`, `analysis_unavailable()` |
| 신규 | `superset/commands/sql_lab/analyze.py` | `QueryAnalysisCommand` |
| 수정 | `superset/sqllab/api.py` | `SqlLabRestApi.analyze_query()` |
| 수정 | `superset/sqllab/schemas.py` | `AnalyzeQuerySchema`, `QueryAnalysisRuleSchema` |
| 수정 | `superset/config.py` | 기능 플래그, `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES` |
| 수정 | `docs/static/feature-flags.json` | 기능 플래그 문서 데이터(스크립트로 생성) |
| 신규 | `tests/unit_tests/sql/test_analyze.py` | 규칙 엔진 테스트 |
| 신규 | `tests/unit_tests/commands/sql_lab/test_analyze.py` | 커맨드·스키마 테스트 |
| 수정 | `tests/integration_tests/sql_lab/api_tests.py` | API 통합 테스트 7개 추가 |

프론트엔드 (`superset-frontend/` 아래)

| 구분 | 파일 | 내용 |
| --- | --- | --- |
| 수정 | `packages/superset-ui-core/src/utils/featureFlags.ts` | `FeatureFlag.SqllabQueryAnalysis` |
| 수정 | `src/SqlLab/types.ts` | 분석 관련 타입, `sqlLab.queryAnalyses`, `sqlLab.queryAnalysisSettings` |
| 수정 | `src/SqlLab/actions/sqlLab.ts` | `analyzeQuery()`, `setQueryAnalysisSettings()`, 액션 타입 4개, `runQueryFromSqlEditor()`에 선택 인자 `sql` |
| 수정 | `src/SqlLab/reducers/sqlLab.ts`, `reducers/getInitialState.ts` | 액션 처리, 초기 상태 |
| 신규 | `src/SqlLab/utils/queryAnalysisSettings.ts` | 설정 기본값·읽기·쓰기·검증, 표시 이름 |
| 수정 | `src/SqlLab/utils/reduxStateToLocalStorageHelper.ts`, `src/SqlLab/middlewares/persistSqlLabStateEnhancer.ts` | 분석 상태를 Redux localStorage 저장에서 제외 |
| 신규 | `src/SqlLab/components/AnalyzeQueryButton/` | 분석 버튼 |
| 신규 | `src/SqlLab/components/QueryAnalysisPanel/` | 결과 배너 |
| 신규 | `src/SqlLab/components/QueryAnalysisConfirmModal/` | 확인 모달 |
| 신규 | `src/SqlLab/components/QueryAnalysisSettingsModal/` | 설정 모달 |
| 수정 | `src/SqlLab/components/SqlEditor/index.tsx` | `runQueryWithAnalysis()`, 툴바 버튼, 배너, 모달 |

테스트 파일은 각 구현 파일 옆에 있다(`*.test.ts`, `*.test.tsx`). SqlEditor 통합 테스트는 `SqlEditor/SqlEditorQueryAnalysis.test.tsx`.

## 8. 한계

- EXPLAIN 연동은 구현하지 않았다. 응답의 `explain`은 항상 `null`이다.
- 정적 분석이라 실제 행 수나 인덱스는 모른다. `SELECT * FROM t LIMIT 10`도 R2·R3에 걸린다.
- R1은 등호 조건만 연결 조건으로 본다. `a.ts BETWEEN b.start AND b.end` 같은 범위 조인은 걸린다.
- R1의 한 행 예외는 조인 대상(JOIN이나 쉼표의 오른쪽)만 본다. 한 행짜리 서브쿼리나 CTE라도 FROM의 첫 소스로 쓰면(`FROM m CROSS JOIN a`) 뒤에 조인된 테이블이 걸린다. 한 행짜리 CTE를 `SELECT * FROM m`으로 다시 감싼 CTE는 따라가지 않는다. `SELECT 1`이나 `LIMIT 1` 서브쿼리도 예외가 아니다.
- 배너는 마지막 분석 결과를 보여 준다. SQL을 고쳐도 다음 분석 전까지 그대로 남는다.
- 화면 문구는 영어뿐이다(번역 파일은 넣지 않았다).
- 서버 설정 `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES`는 `rules`를 보내지 않는 API 호출에만 적용된다. SQL Lab 화면은 항상 사용자 설정을 보내므로 이 값의 영향을 받지 않는다(5절 참고).

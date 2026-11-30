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
| R1 | 조건 없는 JOIN | 여러 행을 돌려줄 수 있는 소스들이 조건으로 이어지지 않아 행이 곱해짐(아래 "R1 판정 방식") | 위험 | 켬 |
| R2 | WHERE 없는 SELECT | FROM은 있는데 WHERE가 없음 | 정보 | 켬 |
| R3 | `SELECT *` | 열 목록에 `*` 또는 `t.*` | 정보 | 켬 |
| R4 | LIMIT 없는 SELECT | FROM은 있는데 LIMIT(또는 TOP, FETCH FIRST)이 없음 | 정보 | 끔 |
| R5 | 조건 없는 UPDATE/DELETE | WHERE가 없고 JOIN 조건으로 걸러지지도 않음 | 위험 | 켬 |

걸리지 않는 대표 사례

- R1: `FROM a, b WHERE a.id = b.id`, `a CROSS JOIN b WHERE a.id = b.id`, 한 행만 돌려주는 서브쿼리나 CTE와의 조인(`CROSS JOIN (SELECT max(x) FROM t) m`, 어느 위치에 적어도), `NATURAL JOIN`, `JOIN ... USING`, 다른 테이블의 열을 읽는 `LATERAL`·`UNNEST`·테이블 함수
- R2: `SELECT 1`처럼 FROM이 없는 쿼리
- R3: `SELECT COUNT(*) FROM t`
- R5: INSERT, CREATE, DROP, TRUNCATE, `MERGE ... WHEN MATCHED THEN UPDATE`, `UPDATE a JOIN b ON ... SET ...`

### R1 판정 방식

R1은 "서로 이어지지 않은 소스들의 행이 곱해지는가"를 본다. 소스는 `FROM`과 `JOIN`에 적힌 테이블, 서브쿼리, CTE, `VALUES`, 테이블 함수다. SELECT(그리고 UPDATE·DELETE)마다 따로, 두 가지만 묻는다.

**1단계. 이 소스는 최대 한 행인가?**

아래 중 하나면 "최대 한 행"이라고 증명된 것으로 본다. 증명하지 못하면 여러 행으로 본다.

| 최대 한 행으로 보는 것 | 예 |
| --- | --- |
| GROUP BY 없이 집계 함수를 쓰는 SELECT | `SELECT max(num) AS mx FROM birth_names` |
| LIMIT·TOP·FETCH FIRST가 1 이하 | `SELECT project FROM project_management ORDER BY start_time DESC LIMIT 1` |
| FROM이 없는 SELECT, 한 행짜리 VALUES, Oracle·MySQL의 `DUAL` | `SELECT 0.1 AS rate` |
| 모든 소스가 최대 한 행인 SELECT | `SELECT * FROM m` (m이 한 행일 때) |
| CTE·서브쿼리는 그 본문을 같은 기준으로 판단 | `WITH m AS (SELECT max(num) ...)`를 조인한 `m` |

여러 행으로 보는 것: 실제 테이블, 윈도 함수(`max(x) OVER ()`), GROUP BY, UNION 같은 집합 연산, 재귀 CTE, 테이블 함수, SELECT 목록의 집합 반환 함수(`generate_series`, `unnest`). sqlglot이 모르는 함수가 집계 바깥에 있어도 여러 행으로 본다(집합 반환 함수일 수 있어서).

한 행짜리 소스는 다른 소스의 행 수를 늘리지 않으므로 곱을 만들지 않는다. SEMI JOIN·ANTI JOIN의 오른쪽도 왼쪽 행을 거르기만 하고 늘리지 않으므로 세지 않는다.

**2단계. 여러 행 소스가 모두 이어져 있는가?**

소스를 점으로, "두 소스의 열을 함께 쓰는 조건"을 선으로 그린다. 여러 행 소스가 들어 있는 묶음이 두 개 이상이면 R1이다.

| 선으로 보는 것 | 선으로 보지 않는 것 |
| --- | --- |
| ON·WHERE에서 AND로 나뉜 조건 중 두 소스의 열을 함께 쓰는 것. 함수로 감싼 비교와 범위 조건도 포함(`lower(a.email) = lower(b.email)`, `a.ts BETWEEN b.start_ts AND b.end_ts`) | `ON TRUE`, `ON 1 = 1`, 한 소스만 쓰는 조건(`ON b.active`, `a.id = a.parent_id`) |
| `USING`, `NATURAL JOIN` | `NOT`, `<>`, `IS DISTINCT FROM`, `NOT EXISTS`, `NOT IN`, ANTI JOIN의 조건 |
| 다른 소스의 열을 읽는 `LATERAL`, `UNNEST`, 테이블 함수(`FROM t, unnest(t.arr)`) | 모든 가지가 같은 두 소스를 잇지 않는 OR(`a.id = b.id OR a.x = 1`) |
| 한 행짜리 소스나 바깥 쿼리의 행을 거친 연결(`a.x = m.mx AND b.y = m.mx`) | 조건 안의 서브쿼리가 읽는 열(`a.id IN (SELECT c.id FROM c WHERE c.x = c.y)`, `EXISTS (SELECT ...)`). 서브쿼리가 두 테이블을 함께 읽어도 잇지 않는다 |

테이블 한정자가 없는 열(`WHERE id = other_id`)은 어느 소스의 열인지 알 수 없다. 그런 조건 하나는 묶음 두 개를 잇는다고 본다.

조인 종류에 따라 다르게 보는 것

- **외부 조인**은 한쪽의 모든 행을 남긴다(LEFT·FULL은 왼쪽, RIGHT는 오른쪽). 그래서 ON 조건은 남는 쪽의 소스끼리는 잇지 않고, 다른 쪽을 남는 쪽의 소스 하나에만 잇는다. 그 하나는 남는 쪽에서 여러 행일 수 있는 첫 소스다(한 행짜리 설정값 CTE를 앞에 적어도 결과가 같게). 예를 들어 `orders o CROSS JOIN customers c LEFT JOIN regions r ON o.cid = c.id AND r.id = c.rid`는 o–c 조건을 LEFT JOIN의 ON에 잘못 적은 경우다. orders × customers가 그대로 남으므로 걸린다. 같은 조건을 WHERE에 적으면 걸리지 않는다.
- **`USING`·`NATURAL JOIN`**은 같은 FROM 항목 안(쉼표는 JOIN보다 느슨하게 묶인다)에서 왼쪽 소스와 잇는다. `USING` 열을 가진 서브쿼리·CTE가 있으면 그것과, 아니면 가장 가까운 여러 행 소스와 잇는다. 그 사이의 한 행짜리 소스는 건너뛴다.
- **서브쿼리**: 조건 안의 서브쿼리가 읽는 열은 바깥 쿼리의 연결로 치지 않는다. 서브쿼리 자체는 따로 판정한다. 그 안에서 바깥 쿼리의 열은 모두 "바깥 행" 하나를 가리키는 한 행짜리 소스로 본다(서브쿼리가 도는 동안 바깥 행은 하나로 정해져 있다). 예외는 `LATERAL`이다. FROM에 쓴 LATERAL·UNNEST·테이블 함수는 다른 소스의 열을 읽으면 그 소스와 이어진다.
- **UPDATE·DELETE**의 대상 테이블도 소스다(PostgreSQL `UPDATE t ... FROM u`는 t와 u의 조인이다). 단, T-SQL `UPDATE o ... FROM orders o`나 MySQL `DELETE FROM o USING orders o`처럼 대상이 FROM·USING의 항목을 가리키면 같은 소스로 본다. 대상에 별칭을 붙였으면(`UPDATE orders o ... FROM orders`) 다른 복사본이다.

FROM에 적은 순서와 내부 조인의 문법(쉼표, `CROSS JOIN`, `JOIN ... ON`)은 결과를 바꾸지 않는다(외부 조인은 어느 쪽을 남기느냐가 뜻이므로 예외다). 쿼리 안의 서브쿼리, CTE 본문, UNION의 각 가지, `INSERT ... SELECT`도 각각 따로 판정한다. 바깥 SELECT가 집계여도(`SELECT count(*) FROM a, b`) FROM의 곱은 걸린다.

CTE 이름과 별칭은 방언의 규칙대로 비교한다. PostgreSQL에서 `WITH m ... JOIN M`은 같은 CTE이고, `WITH "M" ... JOIN m`은 다른 이름(실제 테이블 m)이다. Snowflake는 반대로 따옴표 없는 이름을 대문자로 맞춘다. 스키마를 붙인 이름(`public.m`)은 CTE가 아니라 실제 테이블이다.

**예 (examples DB, 2026-11-25 실제 API로 확인)**

걸리지 않는 쿼리

| 쿼리 | 이유 |
| --- | --- |
| `WITH m AS (SELECT max(num) AS mx FROM birth_names) SELECT name, num, m.mx FROM m CROSS JOIN birth_names WHERE state = 'CA' LIMIT 10` | m은 한 행. 앞에 적어도 같다 |
| `WITH m AS (SELECT max(num) AS mx FROM birth_names), w AS (SELECT * FROM m) SELECT name, num, w.mx FROM birth_names CROSS JOIN w WHERE state = 'CA' LIMIT 10` | w의 소스(m)가 모두 한 행 |
| `SELECT l.name, p.project FROM bart_lines l CROSS JOIN (SELECT project FROM project_management ORDER BY start_time DESC LIMIT 1) p WHERE l.name IS NOT NULL` | LIMIT 1 |
| `SELECT l.name, r.rate FROM bart_lines l CROSS JOIN (SELECT 0.1 AS rate) r WHERE l.name IS NOT NULL` | FROM 없는 SELECT |
| `SELECT p1.project, p2.project FROM project_management p1 JOIN project_management p2 ON p1.start_time < p2.start_time AND p1.end_time > p2.start_time WHERE p1.project <> p2.project` | 범위 조건도 선 |
| `SELECT p.project, b.name, b.num FROM project_management p LEFT JOIN LATERAL (SELECT b2.name, b2.num FROM birth_names b2 WHERE b2.name = p.project ORDER BY b2.num DESC LIMIT 1) b ON TRUE WHERE p.status IS NOT NULL` | LATERAL이 p의 열을 읽고 LIMIT 1이라 한 행(그룹별 최신 행을 붙이는 권장 형태) |

걸리는 쿼리

| 쿼리 | 이유 |
| --- | --- |
| `SELECT l.name, p.project FROM bart_lines l JOIN project_management p ON TRUE WHERE l.name IS NOT NULL` | `ON TRUE`는 두 테이블을 잇지 않는다 |
| `SELECT * FROM birth_names b, bart_lines l, project_management p, hierarchical_dataset h WHERE b.name = l.name AND p.project = h.name` | 묶음이 {b, l}과 {p, h} 두 개 |
| `SELECT l.name, p.project FROM bart_lines l, project_management p WHERE l.name = p.project OR p.status = 'done'` | OR의 한쪽 가지가 두 테이블을 잇지 않는다 |
| `SELECT count(*) FROM bart_lines, project_management` | 바깥이 집계여도 FROM의 곱은 곱 |
| `WITH m AS (SELECT max(num) AS mx FROM birth_names) SELECT l.name FROM m CROSS JOIN bart_lines l CROSS JOIN project_management p WHERE l.name IS NOT NULL` | m을 빼도 bart_lines × project_management가 남는다 |
| `SELECT l.name, p.project, h.name FROM bart_lines l CROSS JOIN project_management p LEFT JOIN hierarchical_dataset h ON l.name = p.project AND h.name = p.project WHERE l.name IS NOT NULL` | l–p 조건을 LEFT JOIN의 ON에 적어서 l × p가 남는다 |

결과에는 "첫 묶음과 이어지지 않은 묶음"마다 항목이 하나 나온다. 메시지에는 그 묶음에서 처음 적힌 여러 행 소스의 이름이 들어가고, `detail.tables`에는 그 소스까지 적힌 소스 이름이 들어간다.

R1 판정 방식의 한계는 8절에 있다.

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
- R1 판정 방식(2절)의 한계. 모두 "SQL 문장만 보고, 스키마와 데이터는 보지 않는다"에서 온다.
  - **한 행임을 SQL만으로 증명할 수 없으면 여러 행으로 본다.** 기본키로 한 행만 거르는 서브쿼리(`WHERE id = 1`)나 행이 하나뿐인 설정 테이블과의 조인도 걸린다. 어느 열이 기본키인지 모르기 때문이다.
  - **범위 조건과 함수로 감싼 비교도 연결로 본다.** `a.x > b.y`처럼 곱에 가까운 조인도 걸리지 않는다. 등호만 인정하면 `BETWEEN` 같은 정상적인 범위 조인이 위험으로 걸린다.
  - **한 행짜리 소스나 바깥 쿼리의 열을 거친 연결은 등호가 아니어도 인정한다.** `a.x > m.v AND b.y < m.v`는 사실상 a × b인데 걸리지 않는다. 규칙을 단순하게 두려고 이렇게 했다.
  - **조건 안의 서브쿼리는 테이블을 잇지 않는다.** 그래서 상관 서브쿼리로 그룹별 최신 행을 붙이는 조인(`JOIN orders o ON o.id = (SELECT max(o2.id) FROM orders o2 WHERE o2.cid = c.id)`)과 연결 테이블로 거르는 `EXISTS (SELECT 1 FROM c WHERE c.a_id = a.id AND c.b_id = b.id)`는 곱이 아닌데도 걸린다. 서브쿼리를 통한 연결을 인정해 보았다가(1차 검토 후) 되돌렸다. `(SELECT COUNT(*) ...) = 0` 같은 반(反)조인 표현, 서브쿼리 안의 OR, 두 테이블을 따로 읽는 서브쿼리의 곱을 놓쳤고, 이런 표현을 모두 가려낼 방법이 없었다. 최신 행은 `LEFT JOIN LATERAL (... ORDER BY ... LIMIT 1)`로 쓰면 걸리지 않는다.
  - **LATERAL은 다른 소스의 열을 읽기만 해도 잇는 것으로 본다.** 그 열을 조건이 아니라 SELECT 목록에서만 읽어도(`CROSS JOIN LATERAL (SELECT o.*, u.name FROM orders o)`), 두 테이블을 따로 읽어도(`LATERAL (SELECT * FROM c, d WHERE c.k = a.k AND d.k = b.k)`) 마찬가지다. 이런 쿼리는 곱인데 걸리지 않는다.
  - **OR는 그 OR만 보고 판단한다.** 다른 조건으로 이미 이어진 테이블들을 가지마다 다르게 이어도(`a JOIN b ON a.id = b.id JOIN c ON (c.x = a.x OR c.x = b.x)`) 연결로 보지 않아서 걸린다.
  - **WHERE가 외부 조인을 내부 조인으로 바꾸는 경우는 모른다.** `a CROSS JOIN b LEFT JOIN c ON c.aid = a.id AND c.bid = b.id WHERE c.id IS NOT NULL`은 실제로는 a와 b가 c로 이어지는데 걸린다.
  - **테이블 한정자가 없는 열이 있는 조건은 묶음 두 개를 잇는다고 가정한다.** 실제로는 한 테이블 안의 비교라면 곱을 놓친다. 열이 어느 테이블에 있는지 모르기 때문이다. OR 안에서는 이런 열을 연결로 보지 않는다.
  - **sqlglot이 모르는 함수가 집계 바깥에 있으면 한 행으로 보지 않는다.** 집합 반환 함수일 수 있어서다. 사용자 정의 집계 함수도 집계로 보지 않는다.
  - **다른 테이블을 읽지 않는 테이블 함수는 곱으로 본다.** `generate_series(1, 12)`로 날짜 축을 만드는 의도적인 곱도 걸린다(Run anyway로 실행하면 된다).
  - **MySQL 이름은 대소문자를 구분해 비교한다(sqlglot의 규칙).** 서버 설정(`lower_case_table_names`)에 따라 실제와 다를 수 있다. 틀려도 덜 거는 쪽이 아니라 더 거는 쪽이다.
  - **한 행으로 알아보지 못하는 표현이 있다.** `QUALIFY ROW_NUMBER() OVER (ORDER BY ...) = 1`, Oracle `ROWNUM = 1`, `GROUP BY ()`, `GROUP BY ALL`은 여러 행으로 본다. 이런 서브쿼리와의 조인은 걸린다.
  - **NULL끼리 같다고 손으로 쓴 조건은 연결로 보지 않는다.** `a.id = b.id OR (a.id IS NULL AND b.id IS NULL)`은 걸린다(OR의 두 번째 가지가 두 테이블을 잇지 않는다). 같은 뜻인 `a.id IS NOT DISTINCT FROM b.id`는 걸리지 않는다.
  - **열처럼 보이는 이름은 열로 본다.** MySQL `UTC_TIMESTAMP`, Oracle `USER`, ClickHouse `WITH (...) AS m`의 `m`처럼 괄호 없는 키워드나 상수 이름은 "어느 테이블인지 모르는 열"이 되어 묶음 두 개를 이을 수 있다.
  - **방언별로 sqlglot이 다르게 읽는 문법.** DuckDB에서 `LATERAL` 없이 쓴 상관 서브쿼리, Snowflake의 `(+)` 외부 조인 표기, ClickHouse `PASTE JOIN`은 걸린다. ClickHouse `LIMIT 1 BY k LIMIT 1`, T-SQL `UPDATE TOP (n)`·`DELETE FROM o FROM ...`, PostgreSQL 16의 `JOIN ... USING (id) AS j` 같은 일부 문법은 파싱하지 못해 "분석 불가"가 된다(실행은 막지 않는다).
  - **SEMI JOIN의 오른쪽에 괄호로 묶은 조인을 쓰면**(`a SEMI JOIN (b CROSS JOIN c) ON ...`) 그 안의 곱(b × c)은 세지 않는다.
- 배너는 마지막 분석 결과를 보여 준다. SQL을 고쳐도 다음 분석 전까지 그대로 남는다.
- 화면 문구는 영어뿐이다(번역 파일은 넣지 않았다).
- 서버 설정 `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES`는 `rules`를 보내지 않는 API 호출에만 적용된다. SQL Lab 화면은 항상 사용자 설정을 보내므로 이 값의 영향을 받지 않는다(5절 참고).

# 진행 상황
마지막 갱신: 2026-11-24 02:15 KST

## 체크리스트
- [x] 0단계 환경 확인과 준비
- [x] 1단계 백엔드 규칙 엔진 (단위 테스트 153개 통과)
- [ ] 2단계 분석 API
- [ ] 3단계 프론트엔드 연결과 배너
- [ ] 4단계 Run 가로채기와 확인 모달
- [ ] 5단계 설정 모달
- [ ] 6단계 품질 점검
- [ ] 7단계 (선택) 브라우저 자동 확인
- [ ] 8단계 마무리 문서

## 지금 하는 일 / 다음에 할 일
- 지금: 2단계 분석 API (스키마, 커맨드, 엔드포인트, 기능 플래그)
- 다음: 3단계 프론트엔드 연결과 배너

## 결정 사항 (무엇을, 왜)
- **examples 역할/DB를 직접 만들었다.** `db-light` 볼륨에 `examples` 역할과 DB가 없어서 `superset-init-light`가 `Exited (1)`로 죽어 있었다(백엔드는 `Created` 상태로 한 번도 뜨지 못함). 원인은 저장소의 `docker/docker-entrypoint-initdb.d/examples-init.sh`가 `psql`을 DB 이름 없이 불러 기본 DB `superset`에 붙으려 하는데, light 구성의 DB 이름은 `superset_light`라서 최초 초기화 때 실패한 것. 볼륨을 지우지 않고, 같은 스크립트를 `PGDATABASE=superset_light`로 한 번 실행해 역할과 DB만 추가했다. 그 뒤 `up -d`로 초기화가 `Exited (0)`으로 끝났다.
- **`superset-node-light`를 한 번 다시 띄웠다.** `up -d` 직후 예시 데이터 적재와 타입 검사가 동시에 돌면서 Docker 메모리(7.7GB)를 넘겨 OOM으로 죽었다. 초기화가 끝난 뒤 `up -d superset-node-light`로 다시 띄웠다.
- `docker/.env-local` 변경으로 `up -d`가 light 컨테이너 4개를 재생성(Recreate)했다. 지시서가 시킨 명령의 결과이고, 볼륨과 예전 `superset_*` 컨테이너는 그대로다. `--remove-orphans`는 쓰지 않았다.
- 예전 `superset_*` 컨테이너는 이미 모두 정지 상태여서 `docker stop`을 실행할 필요가 없었다.

- **프론트엔드 타입 검사는 메모리가 빠듯하다.** `superset-node-light`의 최초 타입 검사가 혼자서 약 6.8GB까지 쓴다(webpack 설정의 검사기 한도가 8GB, Docker 전체가 7.7GB). 백엔드와 같이 떠 있으면 OOM으로 컨테이너가 죽는다. 백엔드를 잠깐 내리고(`stop superset-light`) 프론트만 띄워 최초 검사를 통과시킨 뒤(이후 2.7GB로 내려감) 백엔드를 다시 올리는 순서로 해결했다. 저장소 파일(`webpack.config.js`)은 건드리지 않았다. 절차는 "환경 메모"에 있다.

## 설계와 달라진 점
규칙 엔진 (`superset/sql/analyze.py`). 컨테이너에서 sqlglot 28.10.0 AST를 직접 찍어 보고 정했다.

- **R1, 쉼표 조인이 CROSS로 파싱되는 방언.** SQLite·BigQuery·ClickHouse·Databricks·Hive·Spark 방언은 `FROM a, b`를 `CROSS JOIN`과 똑같은 AST(`kind=CROSS`)로 만든다. 그래서 이 방언에서는 "CROSS이면 바로 해당" 규칙을 쓰면 `FROM a, b WHERE a.id = b.id`가 위험으로 잘못 걸린다. 이 여섯 방언에서는 CROSS도 WHERE 연결 조건 검사를 거치게 했다(위험 오탐을 피하는 쪽). PostgreSQL·MySQL 등 나머지는 설계대로 명시적 CROSS JOIN이면 바로 해당.
- **R1, 연결 조건의 범위를 조금 넓혔다.** 설계는 "WHERE 안의 `exp.EQ`, 양쪽이 모두 열"인데, (1) 양쪽이 열을 감싼 식이어도 인정(`CAST(a.id AS TEXT) = LOWER(b.code)`), (2) `IS NOT DISTINCT FROM`(`exp.NullSafeEQ`)도 등호로 인정, (3) 같은 SELECT 안 다른 JOIN의 ON 절에 있는 등호도 인정(`FROM a, b JOIN c ON c.a_id = a.id AND c.b_id = b.id`). 모두 위험 오탐을 줄이는 방향. `a.id > b.id` 같은 부등호 조건은 설계대로 연결 조건으로 보지 않는다.
- **R1, 제외 대상.** 설계의 LATERAL·UNNEST 외에 FROM 절의 테이블 함수(`generate_series`, `jsonb_array_elements`, Snowflake `TABLE(FLATTEN(...))`), ClickHouse `ARRAY JOIN`, T-SQL `CROSS APPLY`, ASOF/POSITIONAL 조인도 제외했다. 실제로 검사하는 대상은 조인 상대가 일반 테이블·서브쿼리·VALUES인 경우뿐이다.
- **R1, `detail.tables`.** 조인 왼쪽에 있는 소스들과 조인된 테이블을 순서대로 넣는다(`FROM a, b, c` → `["a","b"]`, `["a","b","c"]` 두 건). 별칭이 아니라 테이블 이름을 쓴다.
- **R2·R3·R4는 "최상위 SELECT"만 본다.** 문장 자체가 SELECT이거나, UNION 등 집합 연산의 각 가지, 괄호로 감싼 경우. CTE나 서브쿼리 안쪽은 보지 않는다(`EXISTS (SELECT * ...)` 같은 흔한 관용구에 걸리지 않게). 문장당 규칙별로 한 건만 만든다. R1과 R5는 문장 전체(CTE·서브쿼리 포함)를 본다.
- **R4.** FROM이 없는 `SELECT 1`은 제외. `FETCH FIRST n ROWS ONLY`는 `get_limit_value()`가 None을 돌려주지만 제한이 있는 것으로 본다.
- **R5.** `MERGE ... WHEN MATCHED THEN UPDATE`의 UPDATE는 WHERE가 없는 게 정상이라 제외. `WITH d AS (DELETE FROM t RETURNING *) ...`처럼 CTE 안의 DELETE/UPDATE는 포함.
- **`analyze_sql(sql, engine, rule_settings)` 추가.** 설계에는 `analyze_script(script, rule_settings)`만 있는데, 파싱 실패(`SupersetParseError`)는 `SQLScript`를 만드는 순간 나므로 "파싱 → 실패 시 PARSE 항목" 처리를 묶은 함수를 하나 더 뒀다. 커맨드는 이 함수를 부른다. `analyze_script`는 설계 그대로 있다.
- **`QueryRule.default_enabled`, `RuleSetting`(TypedDict), `PARSE_RULE_ID` 추가.** R4의 "기본 끔"을 표현하고 설정 타입을 명시하려고.
- **규칙 하나가 예외를 내도 분석은 계속한다.** `analyze_script`가 규칙별로 예외를 잡아 로그만 남기고 넘어간다("분석 실패가 실행을 막지 않는다" 원칙).
- Kusto KQL처럼 sqlglot으로 파싱하지 않는 엔진은 규칙을 적용하지 않고 findings 없음으로 돌려준다.

## 건너뛴 것과 이유
(아직 없음)

## 환경 메모 (실제로 동작한 명령, examples DB 테이블)
- 시작 시점: 브랜치 `feature/sqllab-query-analysis`, HEAD `c83fb2bb1d` (= 태그 `6.1.0`), 작업 커밋 없음.
- 컨테이너 도구: Python 3.11.14, sqlglot 28.10.0, `ruff`·`pytest` 있음, **`mypy` 없음**.
- examples DB: `database_id = 1`, 엔진 `postgresql`, 스키마 `public`.
- 시험에 쓸 테이블 (행 수):
  - `birth_names` (75,691) — 열: ds, gender, name, num, state, num_boys, num_girls
  - `bart_lines` (5) — 열: name, color, path_json, polyline
  - `project_management` (18) — 열: start_time, end_time, project, phase, description, status, priority
  - `hierarchical_dataset` (12) — 열: id, parent, name, count
- API 호출 방법: 컨테이너 안에서 `requests`로 `/api/v1/security/login` (JWT) → `/api/v1/security/csrf_token/` → `Authorization`, `X-CSRFToken`, `Referer` 헤더와 세션 쿠키를 같이 보낸다. `POST /api/v1/sqllab/execute/`에 `SELECT 1` → HTTP 200, `data: [{"one": 1}]` 확인.
- 백엔드 단위 테스트: `docker compose -f docker-compose-light.yml exec -T superset-light pytest tests/unit_tests/sql/test_analyze.py -q -p no:cacheprovider`
- ruff: `docker compose -f docker-compose-light.yml exec -T superset-light sh -c 'cd /app && ruff format <파일> && ruff check --fix <파일>'`
- **프론트 컨테이너가 OOM으로 죽었을 때 살리는 순서** (`docker inspect superset-superset-node-light-1 --format '{{.State.OOMKilled}}'`가 true):
  1. `docker compose -f docker-compose-light.yml stop superset-light`
  2. `docker compose -f docker-compose-light.yml up -d --no-deps superset-node-light`
  3. 로그에 `No typescript errors found.`가 나올 때까지 대기(약 2~3분)
  4. `docker compose -f docker-compose-light.yml start superset-light`
- examples 역할 복구에 쓴 명령:
  `docker compose -f docker-compose-light.yml exec -T -e PGDATABASE=superset_light db-light bash /docker-entrypoint-initdb.d/examples-init.sh`

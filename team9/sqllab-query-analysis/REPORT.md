# SQL Lab 쿼리 사전 분석 — 야간 작업 결과 보고

작성: 2026-11-24 03:30 KST (작업 01:50 ~ 03:30)

## 1. 한 줄 결론

0~8단계를 모두 끝냈다. 기능은 `http://localhost:9001`에 켜진 상태로 떠 있고, 자동 테스트(백엔드 197개, 프론트엔드 276개 중 새로 쓴 것 121개)와 실제 브라우저 확인 54개 항목이 모두 통과했다. GitHub에는 아무것도 올리지 않았다.

아침에 먼저 알아야 할 것 세 가지

1. **Docker 메모리(7.7GB)가 빠듯하다.** 백엔드와 프론트 개발 서버가 같이 떠 있는 지금 상태에서 `superset-frontend/` 아래 파일을 고치면, 타입 재검사가 메모리를 넘겨 프론트 컨테이너가 죽는다. 고치기 전에 3절의 "프론트 파일을 고칠 때" 순서를 따른다.
2. **플래그를 켜고 끌 때는 백엔드만 다시 만든다**(3절 명령). `up -d`만 치면 컨테이너 넷이 모두 재생성되면서 같은 메모리 문제가 난다.
3. **서버 설정 `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES`는 SQL Lab 화면에 반영되지 않는다.** 설계대로 화면이 사용자 설정을 매번 다 보내기 때문이다. 고치려면 설계 범위 밖 파일을 건드려야 해서 그대로 뒀다(9절 1번, 결정이 필요하다).

## 2. 단계별 결과

| 단계 | 상태 | 근거 |
| --- | --- | --- |
| 0. 환경 준비 | 완료 | 초기화가 실패해 있던 원인을 고쳐 스택을 띄움. `/api/v1/sqllab/execute/`로 `SELECT 1` 실행 확인 |
| 1. 규칙 엔진 | 완료 | `tests/unit_tests/sql/test_analyze.py` 168개 통과 |
| 2. 분석 API | 완료 | 커맨드·스키마 단위 22개, 통합 7개 통과. 실제 서버 호출로 200/400/404 확인. 응답 중앙값 4~5ms |
| 3. 프론트 연결·배너 | 완료 | Jest 통과, 브라우저에서 배너 위치·크기 확인 |
| 4. Run 가로채기·확인 모달 | 완료 | Jest 통과, 브라우저에서 취소/그래도 실행/단축키 확인 |
| 5. 설정 모달 | 완료 | Jest 통과, 브라우저에서 저장·새로고침 후 유지 확인 |
| 6. 품질 점검 | 완료 | ruff, mypy, prettier, oxlint, 독립 검토 1회와 그 지적 반영 |
| 7. 브라우저 자동 확인 | 완료 | Playwright 공식 이미지로 54개 항목 통과, 화면 12장 저장 |
| 8. 문서 | 완료 | 이 보고서, `team9/features/sqllab-query-analysis.md`, `PROGRESS.md` |

부분적으로만 한 것: 배너 항목을 클릭하면 해당 문장으로 커서를 옮기는 기능은 **만들지 않았다**(지시서에서 "어려우면 생략"으로 둔 항목). 백엔드가 문장의 위치를 돌려주지 않고, 편집기 핸들을 밖에서 꺼내 쓰는 공개 함수가 없어서 설계 범위 밖 파일을 고쳐야 했다. 대신 문장이 여러 개면 항목 앞에 "Statement 2:"처럼 번호를 붙였다.

## 3. 직접 확인하는 방법

### 지금 떠 있는 상태

`db-light`, `superset-light`(healthy), `superset-node-light` 세 개가 실행 중이다. `http://localhost:9001` → `admin` / `admin` → 상단 메뉴 SQL → SQL Lab.

컴퓨터를 재시작했거나 프론트 컨테이너가 죽어 있으면(`docker compose -f docker-compose-light.yml ps -a`에서 `superset-node-light`가 Exited) 이 순서로 살린다. 프론트의 최초 타입 검사가 혼자 약 6.8GB를 쓰기 때문에 백엔드를 잠깐 내려야 한다.

```bash
docker compose -f docker-compose-light.yml stop superset-light
docker compose -f docker-compose-light.yml up -d --no-deps superset-node-light
# 아래 로그에 "No typescript errors found." 가 나올 때까지 2~3분 기다린다
docker compose -f docker-compose-light.yml logs --tail 5 superset-node-light
docker compose -f docker-compose-light.yml start superset-light
```

### 해 볼 것 (examples DB, 왼쪽에서 `examples` 선택)

툴바에서 벌레 아이콘이 분석 버튼, 톱니 아이콘이 설정이다.

| # | 입력 | 기대 결과 |
| --- | --- | --- |
| 1 | `SELECT name, num FROM birth_names WHERE state = 'CA' LIMIT 10` 을 넣고 Run | 배너 없음, 바로 실행 |
| 2 | `SELECT * FROM birth_names WHERE gender = 'boy' LIMIT 10` 을 넣고 Run | 편집기 아래 파란 정보 배너("SELECT *"), 실행됨 |
| 3 | `SELECT * FROM bart_lines, project_management` 를 넣고 Run | 빨간 배너(항목 3개) + "Run this query anyway?" 모달 |
| 3a | 모달에서 Cancel | 실행되지 않음. 결과 창이 바뀌지 않는다 |
| 3b | 다시 Run → Run anyway | 실행됨 (5 × 18 = 90행) |
| 4 | 톱니 → "Join without a join condition" 스위치 끔 → Save → 3번 쿼리 Run | 모달 없이 바로 실행, 배너는 파란색(항목 2개) |
| 4a | 톱니 → Restore defaults → Save | 원래대로 |
| 5 | `DELETE FROM bart_lines` 를 넣고 **벌레 아이콘**(Run이 아님) | 실행하지 않고 빨간 배너만 뜬다. examples DB는 DML이 막혀 있어(`allow_dml: false`) Run anyway를 눌러도 Superset이 거부하지만, 확인은 분석 버튼으로 하는 편이 안전하다 |
| 6 | 두 문장 `SELECT 1;` 과 3번 쿼리를 줄을 바꿔 넣고, 둘째 줄에 커서를 두고 Ctrl+Shift+Enter | 둘째 문장만 분석되고 모달이 뜬다. Run anyway를 누르면 둘째 문장만 실행된다 |

### 플래그를 끄고 기존과 같은지 보기

`docker/.env-local`에서 `SUPERSET_FEATURE_SQLLAB_QUERY_ANALYSIS=true` 줄을 지우고 **백엔드만** 다시 만든다. 1분쯤 뒤 새로고침하면 벌레·톱니 아이콘이 없고 3번 쿼리가 바로 실행된다.

```bash
docker compose -f docker-compose-light.yml up -d --no-deps superset-light
```

다시 켤 때는 줄을 되살리고 같은 명령을 실행한다. 이 절차는 밤에 실제로 한 번 해 봤다(끈 상태에서 API 404, 화면 확인 7개 항목 통과, 다시 켠 뒤 54개 항목 통과). 지금 파일에는 줄이 들어 있다.

### 프론트 파일을 고칠 때

백엔드를 먼저 내리고(`stop superset-light`), 파일을 고치고, 로그에 `No typescript errors found.`가 다시 나온 뒤 백엔드를 올린다(`start superset-light`). 테스트만 돌릴 때는 개발 서버 없이 4절의 `run --rm --no-deps` 명령을 쓰면 된다.

## 4. 테스트 결과

모두 컨테이너 안에서 실행했다. 명령은 저장소 루트 기준이다.

| 대상 | 명령 | 결과 |
| --- | --- | --- |
| 규칙 엔진 | `docker compose -f docker-compose-light.yml exec -T superset-light pytest tests/unit_tests/sql/test_analyze.py -q -p no:cacheprovider` | 168 통과 |
| 커맨드·스키마 | 같은 방식으로 `tests/unit_tests/commands/sql_lab/test_analyze.py` | 22 통과 |
| 기존 파서 테스트(회귀 확인) | 같은 방식으로 `tests/unit_tests/sql/parse_tests.py` | 489 통과 |
| API 통합 | `docker compose -f docker-compose-light.yml run --rm pytest-runner pytest tests/integration_tests/sql_lab/api_tests.py -k analyze -p no:cacheprovider -q` | 7 통과 (`-k "analyze or estimate or format_sql or access_denied"`로는 13 통과) |
| 프론트엔드 Jest | `docker compose -f docker-compose-light.yml run --rm --no-deps superset-node-light sh -c "cd /app/superset-frontend && npx cross-env NODE_ENV=test jest --maxWorkers=1 src/SqlLab/middlewares src/SqlLab/reducers src/SqlLab/actions src/SqlLab/utils src/SqlLab/components/AnalyzeQueryButton src/SqlLab/components/QueryAnalysisPanel src/SqlLab/components/QueryAnalysisConfirmModal src/SqlLab/components/QueryAnalysisSettingsModal src/SqlLab/components/SqlEditor/ src/SqlLab/components/EstimateQueryCostButton src/SqlLab/components/RunQueryActionButton src/SqlLab/components/SqlEditorTopBar"` | 17개 파일, 276 통과, 1 건너뜀(기존에 건너뛰게 돼 있던 테스트). 이 중 새로 쓴 테스트가 121개 |
| 프론트엔드 타입 | 개발 서버의 전체 검사 | `No typescript errors found.` (테스트 파일은 이 검사에서 제외된다) |
| 프론트엔드 타입(테스트 포함) | 바뀐 파일만 넣은 임시 tsconfig로 `tsc -p` (`PROGRESS.md` 환경 메모) | 오류 0 |
| 실제 브라우저 | 아래 명령 | 54개 항목 통과 |

브라우저 확인 명령 (Playwright 공식 이미지, 일회성 컨테이너. 개발 서버가 `localhost`와 `*.local` 호스트만 받아서 `superset.local` 이름을 붙여 접속한다)

```bash
IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' superset-superset-node-light-1)
docker run --rm --network superset_default --add-host "superset.local:$IP" \
  -v "$PWD/team9/sqllab-query-analysis/browser-check":/work:ro \
  -v "$PWD/team9/sqllab-query-analysis/screenshots":/out \
  -v "$PWD/superset-frontend/node_modules":/node_modules:ro \
  -e NODE_PATH=/node_modules -e BASE_URL=http://superset.local:9000 \
  mcr.microsoft.com/playwright:v1.58.2-noble node /work/check.js
```

브라우저에서 확인한 내용: 정상 쿼리(배너 없음), `SELECT *`(정보 배너, 실행), 배너 위치(편집기 바로 아래, 창 밖으로 넘치지 않음, 가로 스크롤 없음), 접기·펴기, 쉼표 조인(모달, 취소 시 미실행, 그래도 실행), 분석 버튼(실행 안 함), 설정 저장·R1 끄기·새로고침 후 유지·기본값 복원, 다시 묻지 않기, 실제 편집기에서 Ctrl+Enter와 Ctrl+Shift+Enter(선택이 풀린 뒤에도 분석한 문장만 실행), 프론트에서 플래그를 끈 경우.

린트

| 도구 | 결과 |
| --- | --- |
| ruff format / ruff check | 바꾼 Python 파일 전부 통과 |
| mypy 1.15.0 | pre-commit과 같은 조건(별도 venv에 mypy와 스텁만)에서 바꾼 Python 7개 파일 오류 0 |
| prettier | 바꾼 프론트 파일 전부 적용 |
| oxlint | 오류 0. 경고는 모두 내가 건드리지 않은 기존 줄의 것 |

**돌리지 않은 것**

- `npm run test`(프론트 전체)와 `npm run type`(전체 타입 검사): 지시서가 금지. SQL Lab 관련 파일만 지정해서 돌렸다.
- 백엔드 전체 테스트: 관련 파일만 돌렸다.
- `pre-commit run --all-files`: 호스트에 pre-commit이 없고 `.git/hooks`에도 훅이 설치돼 있지 않아서, 커밋할 때 훅이 돌지 않았다(`--no-verify`를 쓸 일도 없었다). 훅이 하는 검사 중 ruff·mypy·prettier·oxlint·기능 플래그 문서 동기화는 컨테이너에서 직접 했다. **PR을 올리기 전에는 `pre-commit run --all-files`를 한 번 돌려야 한다.**
- pre-commit의 프론트 타입 훅(`scripts/check-type.js`)은 돌리지 못했다. 개발 서버의 전체 검사와 바뀐 파일 대상 검사로 대신했다.

## 5. 자동으로 확인하지 못한 것

사람이 봐야 하는 부분이다.

- **보기 좋은지.** 배너 색·간격, 아이콘이 의미에 맞는지(분석 버튼이 벌레 아이콘이다), 문구. 화면 캡처 12장은 `team9/sqllab-query-analysis/screenshots/`에 있고, 그중 내가 직접 열어 본 것은 02, 04, 05, 07, 10번이다.
- **항목이 3개를 넘을 때의 배너.** 목록이 3줄을 넘으면 배너 안에서 스크롤된다. 긴 메시지가 두 줄로 접히면 세 번째 항목이 스크롤해야 보인다(05번 캡처). 스크롤 막대가 눈에 띄는지는 OS 설정에 따라 다르다.
- **작은 화면.** 1440×900에서만 확인했다. 이 크기에서 편집기 높이는 배너가 없을 때 약 180px, 항목 1개짜리 배너가 뜨면 111px, 3개짜리면 약 70px이다. 더 작은 화면에서는 편집기와 결과 창 사이 경계를 끌어내려야 할 수 있다.
- 다크 테마, Chrome 외 브라우저, macOS의 Cmd 단축키(리눅스 헤드리스 Chromium의 Ctrl 조합으로만 확인).
- 탭을 여러 개 열었을 때 탭별로 결과와 "다시 묻지 않기"가 따로 유지되는지. 코드와 Jest로는 확인했지만 브라우저에서는 탭 하나로만 했다.
- PostgreSQL 외의 DB에 실제로 연결한 상태. 방언별 판정은 단위 테스트(postgresql, mysql, sqlite, mssql, trino, bigquery, clickhouse)로만 확인했다.
- 비동기 실행(`allow_run_async`)을 켠 DB, Jinja 템플릿을 켠 환경(`ENABLE_TEMPLATE_PROCESSING`이 이 환경에서는 꺼져 있다).
- 백엔드에서 플래그를 끈 화면은 밤에 한 번 확인했지만 그 캡처는 남아 있지 않다(`11-flag-off.png`는 프론트에서 플래그를 끈 경우다).

## 6. 커밋 목록

`git log --oneline 6.1.0..HEAD` (마지막 문서 커밋 포함 8개, 모두 로컬)

```
(문서 커밋)  docs(sqllab): add query analysis docs and report
aa9b2fecba chore(sqllab): lint and review fixes
cef7776313 feat(sqllab): add query analysis settings
dd19ce9746 feat(sqllab): confirm before running risky queries
0e29f8ea9a feat(sqllab): show query analysis results in the editor
0a756e84da feat(sqllab): add query analysis API endpoint
9717abf57d feat(sqllab): add static query analysis rules
ea0f5fb6d8 chore(sqllab): add query analysis task docs
```

커밋 작성자는 이미 설정돼 있던 Git 사용자 정보를 그대로 썼다(저장소 설정을 바꾸지 않았다). `superset-frontend/package-lock.json`은 내가 시작하기 전부터 수정돼 있었고, 건드리지도 커밋하지도 않았다.

## 7. 수정·추가한 파일

기능 코드와 테스트 32개(5,700줄가량 추가, 그중 테스트가 약 3,600줄). 파일별 설명은 `team9/features/sqllab-query-analysis.md` 7절에 있다.

- 백엔드 신규: `superset/sql/analyze.py`, `superset/commands/sql_lab/analyze.py`
- 백엔드 수정: `superset/sqllab/api.py`, `superset/sqllab/schemas.py`, `superset/config.py`, `docs/static/feature-flags.json`
- 백엔드 테스트: `tests/unit_tests/sql/test_analyze.py`(신규), `tests/unit_tests/commands/sql_lab/test_analyze.py`(신규), `tests/integration_tests/sql_lab/api_tests.py`(추가)
- 프론트 신규: `src/SqlLab/utils/queryAnalysisSettings.ts`, `src/SqlLab/components/{AnalyzeQueryButton,QueryAnalysisPanel,QueryAnalysisConfirmModal,QueryAnalysisSettingsModal}/index.tsx`
- 프론트 수정: `packages/superset-ui-core/src/utils/featureFlags.ts`, `src/SqlLab/types.ts`, `src/SqlLab/actions/sqlLab.ts`, `src/SqlLab/reducers/sqlLab.ts`, `src/SqlLab/reducers/getInitialState.ts`, `src/SqlLab/utils/reduxStateToLocalStorageHelper.ts`, `src/SqlLab/middlewares/persistSqlLabStateEnhancer.ts`, `src/SqlLab/components/SqlEditor/index.tsx`
- 프론트 테스트: 위 파일 옆의 `*.test.ts(x)` 10개(신규 7, 추가 3)
- 문서: `team9/features/sqllab-query-analysis.md`, `team9/sqllab-query-analysis/`의 `TASK.md`(옮김), `PROGRESS.md`, `REPORT.md`, `browser-check/`, `screenshots/`

Git 밖에서 바뀐 것

- `docker/.env-local`: `SUPERSET_FEATURE_SQLLAB_QUERY_ANALYSIS=true` 한 줄 추가(Git이 무시하는 파일).
- `db-light` 볼륨: `examples` 역할과 DB를 만들었다(아래 8절). `pytest-runner`가 공식 방식대로 `test` DB를 만들었다.
- Docker 이미지 `mcr.microsoft.com/playwright:v1.58.2-noble`(3.66GB)를 받았다. 이미지 삭제는 금지 사항이라 지우지 않았다. 필요 없으면 `docker rmi mcr.microsoft.com/playwright:v1.58.2-noble`.
- admin 계정의 SQL Lab: 확인 과정에서 쿼리 기록이 수십 건 쌓였고, 탭 "Untitled Query 1"에 1번 쿼리가 들어 있다.
- 호스트에는 아무것도 설치하지 않았다. mypy는 일회성 컨테이너 안에만 설치했고 컨테이너와 함께 사라졌다.

## 8. 중간보고서 설계와 달라진 점과 이유

전체 목록과 근거는 `PROGRESS.md`의 "설계와 달라진 점", "결정 사항"에 있다. 발표나 보고서에 영향을 줄 만한 것만 추린다.

환경

- **초기화가 실패해 있었다.** `db-light`에 `examples` 역할과 DB가 없어서 `superset-init-light`가 이틀 전부터 `Exited (1)`이었고 백엔드는 한 번도 뜨지 못한 상태였다. 원인은 저장소의 `examples-init.sh`가 DB 이름 없이 `psql`을 불러 light 구성(`superset_light`)에서 실패하는 것. 볼륨을 지우지 않고 같은 스크립트를 `PGDATABASE=superset_light`로 한 번 실행해 고쳤다.

규칙

- **쉼표 조인이 CROSS로 파싱되는 방언이 있다.** SQLite·BigQuery·ClickHouse·Databricks·Hive·Spark에서는 sqlglot이 `FROM a, b`와 `a CROSS JOIN b`를 똑같은 구문 트리로 만든다. 설계대로 "CROSS면 바로 위험"으로 하면 이 방언들에서 `FROM a, b WHERE a.id = b.id`가 위험으로 잘못 걸린다. 그래서 이 여섯 방언에서는 CROSS도 WHERE 연결 조건을 확인한다. PostgreSQL·MySQL 등은 설계 그대로다.
- **R1의 연결 조건을 조금 넓게 본다.** `CAST(a.id AS TEXT) = b.code`처럼 열을 식으로 감싼 등호, `IS NOT DISTINCT FROM`, 같은 SELECT 안 다른 JOIN의 ON 절에 있는 등호도 연결로 인정한다. 구조체 필드(`e.payload.user_id`)와 이름이 같은 테이블도 처리한다. 모두 위험 오탐을 줄이는 방향이다.
- **R1 제외 대상을 늘렸다.** LATERAL·UNNEST 외에 테이블 함수, ClickHouse `ARRAY JOIN`, T-SQL `CROSS APPLY`, ASOF 조인.
- **R5는 JOIN 조건으로 걸러지는 UPDATE/DELETE를 제외한다**(`UPDATE a JOIN b ON a.id = b.id SET ...`). 독립 검토에서 나온 위험 오탐이었다. `MERGE`의 UPDATE도 제외한다.
- **R2·R3·R4는 가장 바깥 SELECT만 본다.** `EXISTS (SELECT * ...)` 같은 관용구에 걸리지 않게.
- **R4는 FROM이 없는 쿼리를 제외하고, `FETCH FIRST n ROWS`를 제한으로 인정한다.**

API

- **플래그가 꺼져 있으면 엔드포인트가 404를 돌려준다.** "꺼지면 기존과 같다"를 백엔드에서도 지키려고 추가했다.
- **템플릿 렌더링 실패도 PARSE 항목으로 돌려준다**(500 대신).
- **`analyze_sql()`, `analysis_unavailable()`을 추가했다.** 파싱 실패 처리를 한곳에 모으려고. 설계의 `analyze_script()`는 그대로 있다.
- **DB 접근 권한 확인은 사실상 동작하지 않는다.** 설계대로 `estimate`와 같은 `security_manager.raise_for_access(database=...)`를 호출하는데, 6.1.0의 이 함수는 DB만 넘기면 아무것도 거부하지 않는다(기존 `estimate`도 마찬가지인 상위 코드의 동작). 실제 관문은 SQL Lab 읽기 권한과 DB 존재 여부다. 분석 결과는 사용자가 보낸 SQL에만 의존하므로 데이터가 새는 경로는 아니다.

프론트엔드

- **Run을 누른 순간의 SQL을 잡아 둔다.** Ctrl+Shift+Enter는 문장을 선택 → 실행 → 선택 해제를 한 번에 하는데, 분석을 기다리는 동안 선택이 풀려서 그대로 두면 문장 하나가 아니라 편집기 전체가 실행된다. 그래서 `analyzeQuery()`와 `runQueryFromSqlEditor()`에 선택 인자 `sql`을 추가했다. 인자를 안 주면 기존과 똑같다.
- **설계 표에 없는 파일 하나를 고쳤다**: `src/SqlLab/middlewares/persistSqlLabStateEnhancer.ts`. `queryAnalyses`를 localStorage에 저장하지 않으려면 실제로 저장을 하는 이 파일에서 걸러야 한다.
- **분석 요청은 재시도 없이 5초에서 끊는다.** 기본 설정은 서버 오류 시 3번 재시도라 Run이 3초 넘게 멈출 수 있다.
- **분석 대기 중의 두 번째 Run은 무시한다.** 그러지 않으면 연타 시 쿼리가 두 번 실행된다.
- **배너를 압축형으로 만들었다.** 처음 구현은 항목 3개일 때 편집기를 거의 다 가렸다(브라우저에서 발견).
- **설정 모달에 기능 전체 스위치를 넣었다.** 설정 타입의 `enabled`를 바꿀 수단이 필요해서.
- **수동 분석에서 문제가 없으면 토스트로 알린다.** 배너가 안 뜨니 버튼을 눌러도 반응이 없어 보이기 때문.

## 9. 알려진 문제와 남은 일

결정이 필요한 것

1. **서버 기본 규칙이 SQL Lab 화면에 반영되지 않는다.** 관리자가 `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES`에서 R4를 켜도, 화면이 자체 기본값으로 다섯 규칙을 모두 보내기 때문에 바뀌지 않는다. 고치려면 `superset/views/base.py`의 `FRONTEND_CONF_KEYS`에 이 설정을 넣어 화면이 서버 기본값을 받게 해야 하는데, 지시서가 금지한 "2절에 없는 폴더"라서 하지 않았다. 한 줄 추가와 프론트 기본값 로직 변경으로 30분 정도의 일이다. 그대로 두려면 보고서에 "서버 기본값은 API 직접 호출에만 적용"이라고 적는 편이 정확하다.
2. **명시적 CROSS JOIN을 항상 위험으로 볼 것인가.** 설계대로 했지만, 독립 검토는 `CROSS JOIN (SELECT max(x) ...) m` 같은 흔하고 안전한 쿼리에도 매번 모달이 뜬다고 지적했다. 쉼표 조인처럼 WHERE 연결 조건을 확인하게 하거나 수준을 주의로 낮추는 방법이 있다.

알려진 한계

3. R1은 "연결 조건이 하나라도 있는가"만 본다. `FROM a, b, c, d WHERE a.id = b.id AND c.id = d.id`(두 덩어리가 서로 이어지지 않음)는 놓친다. 범위 조건(`a.ts BETWEEN b.s AND b.e`)만 있는 조인은 위험으로 걸린다.
4. SQL을 고쳐도 배너는 다음 분석 전까지 이전 결과를 보여 준다. 배너를 닫는 버튼은 없고 접기만 된다.
5. Jinja 템플릿은 `template_params`가 있을 때만 렌더링한다(`estimate`와 같은 방식). 파라미터 없이 `{% if %}`를 쓴 쿼리는 "분석 불가"로 나온다. 파라미터가 있으면 템플릿 매크로가 DB를 조회할 수 있다.
6. 배너 항목 클릭으로 커서 이동은 없다(2절).
7. `with_explain`은 받기만 하고 무시한다. EXPLAIN 연동은 범위 밖이다.
8. 화면 문구는 영어뿐이다.

PR을 올리게 되면 할 일

9. `pre-commit run --all-files`.
10. `team9/` 아래 Markdown에는 ASF 라이선스 헤더가 없다. 그대로 올리면 라이선스 검사(RAT)에 걸리므로 `.rat-excludes`에 넣거나 PR에서 뺀다.
11. `UPDATING.md`와 `docs/`의 사용자 문서는 고치지 않았다(기본이 꺼진 실험 기능이고, 지시서 범위가 `team9/` 문서였다).

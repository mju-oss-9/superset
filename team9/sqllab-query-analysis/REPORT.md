# SQL Lab 쿼리 사전 분석 — 야간 작업 결과 보고

작성: 2026-11-24 03:30 KST (작업 01:50 ~ 03:30)
갱신: 2026-11-24 09:42 KST — 아침에 받은 결정 두 가지를 반영했다. 15:15 KST — 요청에 따라 R1 예외에 CTE를 넣었다. 두 갱신의 내용은 10절에 있고, 바뀐 곳은 R1 판정(백엔드만), 테스트 수, 8·9절이다. 프론트엔드 파일은 건드리지 않았다.
갱신: 2026-11-25 — R1 판정 방식을 다시 짰다(11절). 바뀐 곳은 R1 판정(백엔드만), 테스트 수, 3·4·8·9절이다. 프론트엔드 파일은 이번에도 건드리지 않았다.
갱신: 2026-11-29 — 테스트를 다시 돌리고, 최종 보고서용 자료(`FINAL_MATERIALS.md`)와 시연 순서(`DEMO.md`)를 만들었다(12절). 코드는 바뀌지 않았다. 지시를 받아 작업 브랜치를 GitHub(`leejin727/superset`)에 올렸다.

## 1. 한 줄 결론

0~8단계를 모두 끝냈다. 기능은 `http://localhost:9001`에 켜진 상태로 떠 있고, 자동 테스트(백엔드 745개, 프론트엔드 276개 중 새로 쓴 것 121개)와 실제 브라우저 확인 70개 항목(기존 54개 + R1 16개)이 모두 통과했다. GitHub에는 11-29까지 아무것도 올리지 않았고, 11-29에 지시를 받아 작업 브랜치를 올렸다(12절).

아침에 먼저 알아야 할 것 세 가지

1. **Docker 메모리(7.7GB)가 빠듯하다.** 백엔드와 프론트 개발 서버가 같이 떠 있는 지금 상태에서 `superset-frontend/` 아래 파일을 고치면, 타입 재검사가 메모리를 넘겨 프론트 컨테이너가 죽는다. 고치기 전에 3절의 "프론트 파일을 고칠 때" 순서를 따른다.
2. **플래그를 켜고 끌 때는 백엔드만 다시 만든다**(3절 명령). `up -d`만 치면 컨테이너 넷이 모두 재생성되면서 같은 메모리 문제가 난다.
3. **서버 설정 `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES`는 SQL Lab 화면에 반영되지 않는다.** 이 값은 `rules`를 보내지 않는 API 호출에만 적용되고, SQL Lab 화면은 항상 사용자 설정을 보낸다. 코드는 그대로 두고 한계로 적기로 결정됐다(9절 3번).

## 2. 단계별 결과

| 단계 | 상태 | 근거 |
| --- | --- | --- |
| 0. 환경 준비 | 완료 | 초기화가 실패해 있던 원인을 고쳐 스택을 띄움. `/api/v1/sqllab/execute/`로 `SELECT 1` 실행 확인 |
| 1. 규칙 엔진 | 완료 | `tests/unit_tests/sql/test_analyze.py` 716개 통과(밤 168개 → 11-24 424개 → 11-25 R1 재설계로 716개) |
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
| 7 | `SELECT b.name FROM bart_lines b CROSS JOIN project_management p WHERE b.name = p.project` 를 넣고 Run | 배너 없음, 바로 실행(CROSS JOIN이지만 WHERE가 두 테이블을 잇는다) |
| 8 | `SELECT name, num, m.mx FROM birth_names CROSS JOIN (SELECT max(num) AS mx FROM birth_names) m WHERE state = 'CA' LIMIT 10` 을 넣고 Run | 배너 없음, 바로 실행(조인 대상이 한 행짜리 집계 서브쿼리) |
| 8a | 8번의 서브쿼리 끝에 `GROUP BY state` 를 붙이고 Run | 빨간 배너 + 모달(서브쿼리가 여러 행) |
| 8b | `WITH m AS (SELECT max(num) AS mx FROM birth_names) SELECT name, num, m.mx FROM birth_names CROSS JOIN m WHERE state = 'CA' LIMIT 10` 을 넣고 Run | 배너 없음, 바로 실행(8번을 CTE로 쓴 것) |
| 9 | `WITH m AS (SELECT max(num) AS mx FROM birth_names) SELECT name, num, m.mx FROM m CROSS JOIN birth_names WHERE state = 'CA' LIMIT 10` 을 넣고 Run | 배너 없음, 바로 실행(한 행짜리 CTE를 앞에 적어도 같다) |
| 10 | `WITH m AS (SELECT max(num) AS mx FROM birth_names), w AS (SELECT * FROM m) SELECT name, num, w.mx FROM birth_names CROSS JOIN w WHERE state = 'CA' LIMIT 10` 을 넣고 Run | 배너 없음, 바로 실행(m을 감싼 CTE w도 한 행) |
| 11 | `SELECT l.name, p.project FROM bart_lines l JOIN project_management p ON TRUE WHERE l.name IS NOT NULL` 을 넣고 Run | 빨간 배너 + 모달(`ON TRUE`는 두 테이블을 잇지 않는다). Cancel |
| 12 | `SELECT * FROM birth_names b, bart_lines l, project_management p, hierarchical_dataset h WHERE b.name = l.name AND p.project = h.name` 을 넣고 **벌레 아이콘** | 빨간 배너(묶음이 {b, l}과 {p, h} 두 개). 실행하면 결과가 커질 수 있어 분석 버튼으로 본다 |

7·8·8a·8b는 API 호출로만 확인했다. 9~12와 LIMIT 1 서브쿼리 하나는 11-25에 브라우저 자동 확인(`browser-check/r1check.js`, 16개 항목)으로 확인했다.

### 플래그를 끄고 기존과 같은지 보기

`docker/.env-local`에서 `SUPERSET_FEATURE_SQLLAB_QUERY_ANALYSIS=true` 줄을 지우고 **백엔드만** 다시 만든다. 1분쯤 뒤 새로고침하면 벌레·톱니 아이콘이 없고 3번 쿼리가 바로 실행된다.

```bash
docker compose -f docker-compose-light.yml up -d --no-deps superset-light
```

다시 켤 때는 줄을 되살리고 같은 명령을 실행한다. 이 절차는 11-24 밤과 11-29에 실제로 해 봤다(끈 상태에서 API 404, 화면 확인 7개 항목 통과. 11-29에는 백엔드가 다시 뜨는 데 35초 걸렸다). 지금 파일에는 줄이 들어 있다.

### 프론트 파일을 고칠 때

백엔드를 먼저 내리고(`stop superset-light`), 파일을 고치고, 로그에 `No typescript errors found.`가 다시 나온 뒤 백엔드를 올린다(`start superset-light`). 테스트만 돌릴 때는 개발 서버 없이 4절의 `run --rm --no-deps` 명령을 쓰면 된다.

## 4. 테스트 결과

모두 컨테이너 안에서 실행했다. 명령은 저장소 루트 기준이다.

| 대상 | 명령 | 결과 |
| --- | --- | --- |
| 규칙 엔진 | `docker compose -f docker-compose-light.yml exec -T superset-light pytest tests/unit_tests/sql/test_analyze.py -q -p no:cacheprovider` | 716 통과 |
| 커맨드·스키마 | 같은 방식으로 `tests/unit_tests/commands/sql_lab/test_analyze.py` | 22 통과 |
| 기존 파서 테스트(회귀 확인) | 같은 방식으로 `tests/unit_tests/sql/parse_tests.py` | 489 통과 |
| API 통합 | `docker compose -f docker-compose-light.yml run --rm pytest-runner pytest tests/integration_tests/sql_lab/api_tests.py -k analyze -p no:cacheprovider -q` | 7 통과 (`-k "analyze or estimate or format_sql or access_denied"`로는 13 통과, `-k` 없이 파일 전체는 23 통과) |
| 프론트엔드 Jest | `docker compose -f docker-compose-light.yml run --rm --no-deps superset-node-light sh -c "cd /app/superset-frontend && npx cross-env NODE_ENV=test jest --maxWorkers=1 src/SqlLab/middlewares src/SqlLab/reducers src/SqlLab/actions src/SqlLab/utils src/SqlLab/components/AnalyzeQueryButton src/SqlLab/components/QueryAnalysisPanel src/SqlLab/components/QueryAnalysisConfirmModal src/SqlLab/components/QueryAnalysisSettingsModal src/SqlLab/components/SqlEditor/ src/SqlLab/components/EstimateQueryCostButton src/SqlLab/components/RunQueryActionButton src/SqlLab/components/SqlEditorTopBar"` | 17개 파일, 276 통과, 1 건너뜀(기존에 건너뛰게 돼 있던 테스트). 이 중 새로 쓴 테스트가 121개 |
| 프론트엔드 타입 | 개발 서버의 전체 검사 | `No typescript errors found.` (테스트 파일은 이 검사에서 제외된다) |
| 프론트엔드 타입(테스트 포함) | 바뀐 파일만 넣은 임시 tsconfig로 `tsc -p` (`PROGRESS.md` 환경 메모) | 오류 0 |
| 실제 브라우저 | 아래 명령 | `check.js` 54개 항목 통과, `r1check.js` 16개 항목 통과 (둘 다 11-25 R1 재설계 뒤에 다시 돌림) |

백엔드 행과 브라우저 행은 11-25 R1 재설계(11절) 뒤에 다시 돌린 결과다. 프론트엔드 Jest·타입 행은 밤의 결과 그대로이며, 프론트엔드 파일이 바뀌지 않아 다시 돌리지 않았다.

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

R1 사례만 볼 때는 마지막 줄의 `check.js`를 `r1check.js`로 바꾼다. 두 스크립트 모두 `/out`에 화면을 저장하므로, 저장소의 캡처를 덮어쓰고 싶지 않으면 `screenshots` 대신 임시 폴더를 `/out`에 연결한다(11-25에는 그렇게 돌렸다).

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
- 백엔드 통합 테스트 전체: SQL Lab API 파일만 돌렸다. 단위 테스트 전체는 11-29에 돌렸다(12절).
- `pre-commit run --all-files`: 호스트에 pre-commit이 없고 `.git/hooks`에도 훅이 설치돼 있지 않아서, 커밋할 때 훅이 돌지 않았다(`--no-verify`를 쓸 일도 없었다). 훅이 하는 검사 중 ruff·mypy·prettier·oxlint·기능 플래그 문서 동기화는 컨테이너에서 직접 했다. 11-29에 컨테이너 안에서 `pre-commit run --all-files`를 돌렸다(12절).
- pre-commit의 프론트 타입 훅(`scripts/check-type.js`)은 돌리지 못했다. 개발 서버의 전체 검사와 바뀐 파일 대상 검사로 대신했다.

## 5. 자동으로 확인하지 못한 것

사람이 봐야 하는 부분이다.

- **보기 좋은지.** 배너 색·간격, 아이콘이 의미에 맞는지(분석 버튼이 벌레 아이콘이다), 문구. 화면 캡처 15장은 `team9/sqllab-query-analysis/screenshots/`에 있고, 그중 내가 직접 열어 본 것은 02, 04, 05, 07, 10, 12, 13, 14번이다(12·13번은 11-25에 추가한 R1 화면, 14번은 11-29에 찍은 서버 플래그 끔 화면).
- **항목이 3개를 넘을 때의 배너.** 목록이 3줄을 넘으면 배너 안에서 스크롤된다. 긴 메시지가 두 줄로 접히면 세 번째 항목이 스크롤해야 보인다(05번 캡처). 스크롤 막대가 눈에 띄는지는 OS 설정에 따라 다르다.
- **작은 화면.** 1440×900에서만 확인했다. 이 크기에서 편집기 높이는 배너가 없을 때 약 180px, 항목 1개짜리 배너가 뜨면 111px, 3개짜리면 약 70px이다. 더 작은 화면에서는 편집기와 결과 창 사이 경계를 끌어내려야 할 수 있다.
- 다크 테마, Chrome 외 브라우저, macOS의 Cmd 단축키(리눅스 헤드리스 Chromium의 Ctrl 조합으로만 확인).
- 탭을 여러 개 열었을 때 탭별로 결과와 "다시 묻지 않기"가 따로 유지되는지. 코드와 Jest로는 확인했지만 브라우저에서는 탭 하나로만 했다.
- PostgreSQL 외의 DB에 실제로 연결한 상태. 방언별 판정은 단위 테스트(postgresql, mysql, sqlite, mssql, trino, snowflake, bigquery, clickhouse, databricks, hive, spark)로만 확인했다.
- 비동기 실행(`allow_run_async`)을 켠 DB, Jinja 템플릿을 켠 환경(`ENABLE_TEMPLATE_PROCESSING`이 이 환경에서는 꺼져 있다).
- 백엔드에서 플래그를 끈 화면은 11-29에 다시 확인하고 `14-server-flag-off.png`로 남겼다(`11-flag-off.png`는 프론트에서 플래그를 끈 경우다).

## 6. 커밋 목록

`git log --oneline 6.1.0..HEAD` (마지막 문서 커밋 포함 21개. 11-29에 `origin`에 올렸다, 12절)

```
(이 갱신)   docs(sqllab): record the frontend container recovery
e04385f80f docs(sqllab): record the push to the personal repository
efcbbfe245 docs(sqllab): add the demo script and final report materials
9b8ff13126 docs(sqllab): document the Cartesian join judgement
9bc73d28eb fix(sqllab): tighten outer join and USING handling in the Cartesian join rule
65fe78db93 fix(sqllab): handle outer joins and correlated links in the Cartesian join rule
15b0dfda36 fix(sqllab): judge Cartesian joins by groups of linked sources
ab4c947765 docs(sqllab): document single row CTEs in the Cartesian join rule
488b255313 fix(sqllab): skip single row CTEs in the Cartesian join rule
9a15d71648 docs(sqllab): record the query analysis rule decisions
59f2717f1c test(sqllab): cover UNPIVOT and nested joins in the single row check
ba7110a659 test(sqllab): name the Cartesian join subquery test accurately
c30a56172f fix(sqllab): relax the Cartesian join rule
9c618e2567 docs(sqllab): add query analysis docs and report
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

기능 코드와 테스트 32개(11-29 기준 7,540줄 추가, 그중 테스트 파일 13개가 4,798줄. 밤 작업 직후에는 5,700줄가량이었고 R1 재설계와 그 테스트로 늘었다). 파일별 줄 수와 설명은 `FINAL_MATERIALS.md` 3절에 있다.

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

- **R1 판정 방식을 다시 짰다(2026-11-25, 11절).** 설계는 "조인마다: CROSS면 해당, 아니면 WHERE에 두 테이블을 잇는 등호가 있는지"였다. 지금은 SELECT·UPDATE·DELETE마다 (1) 한 행임이 증명된 소스는 빼고 (2) 나머지 소스가 조건으로 모두 이어져 있는지를 본다. 적는 순서와 조인 문법은 결과를 바꾸지 않는다. 아래 R1 항목 셋은 그 전까지의 경과다.
- **명시적 `CROSS JOIN`을 쉼표 조인과 같은 기준으로 판정한다(2026-11-24 결정).** 설계는 "CROSS면 바로 해당"이었다. 지금은 쉼표 조인, ON 없는 JOIN, CROSS JOIN 모두 "두 테이블을 잇는 등호 조건이 없을 때"만 걸리고, 모든 방언에서 기준이 같다. `a CROSS JOIN b WHERE a.id = b.id`는 걸리지 않고, `a CROSS JOIN b`나 `a CROSS JOIN b WHERE a.x = 1`은 걸린다. 밤의 구현은 sqlglot이 쉼표 조인과 CROSS JOIN을 같은 구문 트리로 만드는 여섯 방언(SQLite·BigQuery·ClickHouse·Databricks·Hive·Spark)에서만 이렇게 하고 나머지는 설계대로였는데, 그 방언별 분기를 없앴다.
- **한 행만 돌려주는 집계 서브쿼리와의 조인은 걸리지 않는다(2026-11-24 결정, 설계에 없던 예외).** 조인 대상이 "모든 선택 열이 집계 함수이고 GROUP BY가 없는 서브쿼리"이거나 그런 CTE의 이름이면 R1에서 뺀다. 예: `CROSS JOIN (SELECT max(x) FROM t) m`, `WITH m AS (SELECT max(x) FROM t) ... CROSS JOIN m`. `COALESCE(max(x), 0)`, `max(x) - min(x)`처럼 집계만으로 만든 식도 집계 열로 본다. 11-25 재설계로 위치와 상관없이 판단하게 됐고, 기준도 "GROUP BY 없이 집계하는 SELECT"로 넓어졌다.
- **R1의 연결 조건을 조금 넓게 본다.** `CAST(a.id AS TEXT) = b.code`처럼 열을 식으로 감싼 등호, `IS NOT DISTINCT FROM`, 같은 SELECT 안 다른 JOIN의 ON 절에 있는 등호도 연결로 인정한다. 구조체 필드(`e.payload.user_id`)와 이름이 같은 테이블도 처리한다. 모두 위험 오탐을 줄이는 방향이다.
- **R1 제외 대상을 늘렸다.** LATERAL·UNNEST 외에 테이블 함수, ClickHouse `ARRAY JOIN`, T-SQL `CROSS APPLY`, ASOF 조인. 11-25부터는 무조건 제외하지 않고, 다른 테이블의 열을 읽으면 그 테이블과 이어진 것으로 본다.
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

결정된 것 (2026-11-24 아침, 내용은 10절)

1. 서버 기본 규칙: 코드는 고치지 않고 한계로 적는다(아래 3번).
2. 명시적 CROSS JOIN: 쉼표 조인과 같은 기준으로 완화하고, 한 행짜리 집계 서브쿼리와의 조인은 제외한다. 반영했다(8절 규칙).

결정된 것 (2026-11-25, 내용은 11절)

- R1은 판정 방식을 다시 짠 것으로 끝내고 더 고치지 않는다. 남는 것은 문서의 한계로 둔다(아래 4번).

알려진 한계

3. **`SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES`는 `rules`를 보내지 않는 API 호출에만 적용되고, SQL Lab 화면은 항상 사용자 설정을 보낸다.** 관리자가 이 설정에서 R4를 켜도 SQL Lab 화면에서는 바뀌지 않는다. 화면의 기본값은 프론트엔드 코드에 따로 있다. (`rules`에 일부 규칙이나 키만 보낸 API 호출에서는 빠진 부분에 서버 기본값이 쓰인다.)
4. **R1은 SQL 문장만 보고 판단한다.** 한 행임을 SQL만으로 증명할 수 없으면 여러 행으로 보고, 범위 조건이나 한 행 소스를 거친 연결은 넉넉하게 연결로 본다. 한정자 없는 열은 묶음 두 개를 잇는다고 가정한다. 목록과 이유는 기능 문서 8절에 있다.
5. (11-24에 적었던 "R1의 한 행 예외는 조인 대상만 본다" 한계는 11-25 재설계로 없어졌다. 번호는 다른 문서가 가리키고 있어 그대로 둔다.)
6. SQL을 고쳐도 배너는 다음 분석 전까지 이전 결과를 보여 준다. 배너를 닫는 버튼은 없고 접기만 된다.
7. Jinja 템플릿은 `template_params`가 있을 때만 렌더링한다(`estimate`와 같은 방식). 파라미터 없이 `{% if %}`를 쓴 쿼리는 "분석 불가"로 나온다. 파라미터가 있으면 템플릿 매크로가 DB를 조회할 수 있다.
8. 배너 항목 클릭으로 커서 이동은 없다(2절).
9. `with_explain`은 받기만 하고 무시한다. EXPLAIN 연동은 범위 밖이다.
10. 화면 문구는 영어뿐이다.

PR을 올리게 되면 할 일

11. `pre-commit run --all-files`는 11-29에 컨테이너에서 돌렸다(12절). 상위 저장소에 PR을 낼 때는 `master` 위로 옮긴 뒤 다시 돌려야 한다. 지금은 6.1.0 태그 위의 브랜치라 pylint 훅이 6.1.0 쪽 파일의 기존 경고로 실패한다.
12. `team9/` 아래 Markdown에는 ASF 라이선스 헤더가 없다. 그대로 올리면 라이선스 검사(RAT)에 걸리므로 `.rat-excludes`에 넣거나 PR에서 뺀다.
13. `UPDATING.md`와 `docs/`의 사용자 문서는 고치지 않았다(기본이 꺼진 실험 기능이고, 지시서 범위가 `team9/` 문서였다).

## 10. 11-24에 받은 결정과 요청의 반영

받은 결정과 요청

1. (아침) 서버 기본 규칙은 코드를 고치지 않고 한계로 적는다.
2. (아침) R1을 완화한다. `superset/sql/analyze.py`와 그 테스트만 고친다.
   - (a) 명시적 CROSS JOIN도 쉼표 조인과 같은 기준으로, 모든 방언에서 똑같이 판정한다.
   - (b) 조인 대상이 "모든 선택 열이 집계 함수이고 GROUP BY가 없는 서브쿼리"면 걸리지 않는다.
3. (오후) (b)에 CTE도 넣는다. 같은 쿼리를 CTE로 정의하고 이름으로 조인한 경우다.

한 일

- `superset/sql/analyze.py`
  - R1에서 "CROSS면 바로 해당" 분기와 방언 구분(`_comma_join_parsed_as_cross`)을 없앴다.
  - 조인 대상이 한 행짜리 집계 서브쿼리인지 보는 검사(`_is_single_row`)를 추가했다.
  - 조인 대상이 테이블 이름이면 그 이름이 가리키는 CTE를 찾아(`_find_cte`) 같은 검사를 한다.
- `tests/unit_tests/sql/test_analyze.py`: 168개 → 424개(아침 362개, CTE로 62개 추가).
- 고친 파일은 이 둘과 `team9/` 문서 셋뿐이다. `superset-frontend/` 아래는 건드리지 않았다.
- 커밋: `c30a56172f`(R1 완화), `ba7110a659`·`59f2717f1c`(테스트만 다듬음), `9a15d71648`(문서), `488b255313`(CTE), 그리고 이 문서 커밋.

확인한 것 (CTE를 넣은 뒤의 최종 결과)

| 대상 | 결과 |
| --- | --- |
| 규칙 엔진 단위 테스트 | 424 통과 |
| 커맨드·스키마 단위 테스트 | 22 통과 |
| 기존 파서 테스트(회귀 확인) | 489 통과 |
| `tests/unit_tests/sql`, `tests/unit_tests/commands/sql_lab`, `tests/unit_tests/sql_lab_test.py` 한꺼번에 | 668 통과 |
| API 통합 테스트(`tests/integration_tests/sql_lab/api_tests.py` 전체) | 23 통과 |
| ruff format / ruff check, mypy 1.15.0 | 고친 두 파일 통과 |

떠 있는 서버(`examples` DB, PostgreSQL)에 `POST /api/v1/sqllab/analyze/`를 실제로 호출한 결과

| SQL | 결과 |
| --- | --- |
| `SELECT * FROM bart_lines, project_management` | danger, R1·R2·R3 (밤과 같음) |
| `SELECT * FROM bart_lines CROSS JOIN project_management` | danger, R1·R2·R3 |
| `SELECT b.name FROM bart_lines b CROSS JOIN project_management p WHERE b.name = 'x'` | danger, R1 (한 테이블만 거르는 조건은 연결이 아님) |
| `SELECT b.name FROM bart_lines b CROSS JOIN project_management p WHERE b.name = p.project` | 항목 없음 (밤에는 danger) |
| `SELECT b.name FROM bart_lines b, project_management p WHERE b.name = p.project` | 항목 없음 |
| `SELECT name, num, m.mx FROM birth_names CROSS JOIN (SELECT max(num) AS mx FROM birth_names) m WHERE state = 'CA' LIMIT 10` | 항목 없음 (밤에는 danger). `/execute/`로 실제 실행해 10행 확인 |
| 위와 같되 쉼표 조인이고 서브쿼리가 `max(num) AS mx, count(*) AS n` | 항목 없음 |
| 위 CROSS JOIN의 서브쿼리에 `GROUP BY state` 추가 | danger, R1 |
| `WITH m AS (SELECT max(num) AS mx FROM birth_names) SELECT name, num, m.mx FROM birth_names CROSS JOIN m WHERE state = 'CA' LIMIT 10` | 항목 없음 (아침에는 danger). `/execute/`로 실제 실행해 10행 확인 |
| 위와 같되 쉼표 조인이고 CTE가 `max(num) AS mx, count(*) AS n` | 항목 없음 |
| 위 CTE에 `GROUP BY state` 추가 | danger, R1 |
| CTE가 집계 없이 `SELECT num AS mx FROM birth_names` | danger, R1 |
| CTE 이름이 `bart_lines`인데 `CROSS JOIN public.bart_lines`로 조인 | danger, R1 (스키마를 붙인 이름은 실제 테이블) |
| 한 행짜리 CTE를 앞에 쓴 `FROM m CROSS JOIN birth_names` | danger, R1 (9절 5번의 한계) |

하지 않은 것

- 백엔드 전체 테스트는 돌리지 않았다. 밤에 돌렸던 범위(위 표)를 다시 돌렸다.
- 프론트엔드 Jest와 브라우저 확인은 다시 돌리지 않았다. 프론트엔드 파일이 바뀌지 않았고, 화면은 API 결과를 그대로 보여 주기 때문이다. 3절의 7·8·8a·8b번은 브라우저에서 직접 해 보면 된다.
- `pre-commit run --all-files`는 여전히 돌리지 못했다(호스트에 pre-commit 없음).

구현하며 정한 것 (요청 문장에 없던 세부 기준)

- **집계를 감싼 식도 집계 열로 본다.** `COALESCE(max(x), 0)`, `max(x) - min(x)`, `CAST(max(ts) AS DATE)`, `count(*) FILTER (WHERE ...)`, `percentile_cont(0.5) WITHIN GROUP (ORDER BY x)`. 어느 것이든 결과는 한 행이다. 집계 밖에 열이 있거나(`max(x) + y`), 집계가 없는 열이 섞여 있거나(`max(x), 1`), 윈도 함수·스칼라 서브쿼리·UNION이면 예외로 보지 않는다.
- **SQLite의 `MAX(a, b)`는 집계로 치지 않는다.** 인자가 둘 이상이면 행마다 값을 비교하는 스칼라 함수다.
- **CTE 이름은 SQL의 가시 범위대로 찾는다.** 틀리게 찾으면 실제로는 큰 테이블인데 한 행짜리로 보고 위험을 놓치기 때문이다.
  - 가장 가까운 WITH 절이 이긴다. 서브쿼리 안에 같은 이름의 CTE가 또 있으면 안쪽 것을 쓴다.
  - CTE 본문 안에서는 그 CTE보다 먼저 정의된 CTE만 본다. 자기 이름과 뒤에 정의된 이름은 그 자리에서 실제 테이블을 뜻한다. `WITH RECURSIVE`에서도 같게 했다(PostgreSQL은 뒤에 정의된 CTE도 참조할 수 있지만 MySQL은 아니다. 못 찾으면 걸리는 쪽이므로 놓치는 일은 없다).
  - 스키마나 카탈로그를 붙인 이름(`public.m`)은 CTE가 아니라 실제 테이블로 본다.
  - 이름은 대소문자를 가리지 않고 비교한다. 따옴표로 대소문자를 구분해 쓴 이름(`"M"`과 `m`)은 구별하지 못한다.
  - 다른 문장의 CTE는 보이지 않는다(문장마다 따로 분석한다).
- **조인 대상만 본다.** FROM의 첫 소스는 넣지 않았다(9절 5번). 넣으려면 `UPDATE ... FROM`처럼 대상 테이블이 따로 있는 문장을 별도로 다뤄야 한다. 필요하면 다음 작업으로 할 수 있다.

## 11. 11-25 R1 판정 방식 재설계

요청: R1에 예외를 더 덧붙이지 말고 판정 방식을 정리해서, 남은 한계 세 가지(FROM 순서, 감싼 CTE, 따옴표 이름)를 근본에서 없앤다. R1은 이것으로 끝내고, 남는 것은 문서의 한계로 둔다. 고친 코드는 `superset/sql/analyze.py`와 그 테스트뿐이다. `superset-frontend/`, API 응답 형식, 규칙 ID, 기본 수준, 메시지 문구는 그대로다.

### 판정 방식

발표용 설명은 기능 문서 2절 "R1 판정 방식"에 있다. SELECT·UPDATE·DELETE마다 두 가지만 묻는다.

1. 각 소스가 "최대 한 행"임을 증명할 수 있는가. 증명하지 못하면 여러 행으로 본다.
2. 여러 행 소스가 조건으로 모두 이어져 있는가. 소스를 점, 두 소스의 열을 함께 쓰는 조건을 선으로 보고, 여러 행 소스가 든 묶음이 둘 이상이면 R1이다.

적은 순서와 내부 조인 문법(쉼표, `CROSS JOIN`, `JOIN ... ON`)은 결과를 바꾸지 않는다. 모든 순열 × 세 가지 문법으로 테스트했다.

### 고치기 전에 실제로 틀렸던 예

요청의 예 36개 중 13개가 틀렸고, 1개는 걸리긴 했지만 내용이 틀렸다(자세한 목록은 `PROGRESS.md`).

| 구분 | 예 |
| --- | --- |
| 정상인데 걸림 (5) | 한 행짜리 CTE·서브쿼리를 앞에 적음(`FROM m CROSS JOIN a`, `FROM (SELECT max(x) ...) s, a`), 감싼 CTE(`w AS (SELECT * FROM m)`), `LIMIT 1` 서브쿼리, `(SELECT 0.1 AS rate)` |
| 곱인데 안 걸림 (8) | 두 덩어리(`a, b, c, d WHERE a.id = b.id AND c.id = d.id`), `ON TRUE`, `ON 1 = 1`, `LEFT JOIN b ON b.active`, `a.id = b.id OR a.x = 1`, `NOT (a.id = b.id)`, `WITH "M" ... JOIN m`, `WITH m ... JOIN "M"` |
| 내용이 틀림 (1) | `m CROSS JOIN a CROSS JOIN b`가 2건으로 나오고 첫 건이 "m × a"를 곱이라고 함(실제 곱은 a × b 하나) |

### 이번 변경으로 판정이 달라지는 쿼리 종류 (11-24 코드와 비교)

더 이상 걸리지 않는 것
- 한 행짜리 서브쿼리·CTE가 FROM의 어디에 있든(앞에 적어도, 다른 CTE로 감싸도)
- `LIMIT 1`·`TOP 1`·`FETCH FIRST 1 ROW` 서브쿼리(UNION 전체에 붙은 LIMIT 1 포함), FROM 없는 상수 서브쿼리, 한 행 `VALUES`, `DUAL`
- GROUP BY 없이 집계하면서 상수나 다른 열을 함께 고르는 서브쿼리(`SELECT count(*) AS n, 'x' AS label FROM t`)
- 범위·부등호·LIKE 조건으로 잇는 조인(`a.id > b.id`, `BETWEEN`)
- CTE 이름을 대소문자만 다르게 쓴 참조(방언 규칙상 같은 이름일 때)

새로 걸리는 것
- 조건이 두 덩어리로 나뉜 조인
- `ON TRUE`·`ON 1 = 1`·한 테이블만 쓰는 ON
- OR·NOT·XOR 안에만 있는 연결
- 따옴표 때문에 CTE가 아니게 된 이름
- 외부 조인의 ON에 잘못 적은 연결(`a CROSS JOIN b LEFT JOIN c ON a.id = b.id ...`)
- ANTI JOIN으로 거르는 곱
- 다른 테이블을 읽지 않는 테이블 함수·UNNEST(`a, generate_series(1, 3)`)
- 상관 서브쿼리에서 한 테이블만 바깥과 이어진 경우
- 한정자 없는 조건 하나로 셋 이상을 잇는 경우
- `UPDATE t ... FROM u`·`DELETE FROM t USING u`처럼 대상과 이어지지 않은 테이블
- 쉼표 뒤 `USING` 조인이 남긴 곱

결과 내용만 바뀌는 것
- 항목은 "조인마다"가 아니라 "이어지지 않은 묶음마다" 하나다.
- `tables`에는 보고하는 소스까지 적힌 소스가 순서대로 들어간다. UPDATE·DELETE의 대상 테이블도 들어가고, 같은 이름은 지우지 않으며, 이름 없는 함수는 SQL로 보여 준다.

### 진행

1. 고치기 전 코드로 요청의 예를 돌려 틀린 것을 기록했다.
2. 테스트를 먼저 넣었다. 새 R1 테스트 664개 중 164개가 고치기 전 코드에서 실패했다.
3. 구현했다. sqlglot의 scope는 쓰지 않았다. UPDATE·DELETE에서 `None`을 돌려주는데, 지금의 CTE 찾기가 scope와 같은 답을 낸다(120건 비교, 불일치 0). 그래서 지금 구조를 살리고, 이름을 방언 규칙으로 정규화해 비교하게 했다.
4. 구현을 보지 않은 서브에이전트에게 반례를 두 번 찾게 했다.
   - 1차: 약 800개 쿼리에서 16가지가 나왔다. 버그는 고치고 나머지는 한계로 적었다.
   - 2차: 약 1,100개 쿼리에서 11가지가 나왔다. 1차 항목은 모두 고쳐진 것으로 확인됐다.
   - 1차 후에 넓혔던 "서브쿼리를 통한 연결"은 2차에서 곱을 놓치는 원인으로 드러나, 요청 초안대로 되돌렸다.
   - 고친 것과 남긴 것의 목록은 `PROGRESS.md`에 있다.

### 확인한 것 (최종 코드 기준)

| 대상 | 결과 |
| --- | --- |
| 규칙 엔진 단위 테스트 | 716 통과 |
| 커맨드·스키마 단위 테스트 | 22 통과 |
| 기존 파서 테스트(회귀 확인) | 489 통과 |
| `tests/unit_tests/sql`, `commands/sql_lab`, `sql_lab_test.py` 한꺼번에 | 960 통과 |
| API 통합 테스트(`api_tests.py` 전체) | 23 통과 (`-k analyze`는 7) |
| 요청의 예 36개 | 모두 맞음 |
| CTE 이름 풀이 vs sqlglot scope | 8개 방언, 조인된 테이블 120개, 불일치 0 |
| 기능 문서의 examples DB 예 12개 | 실제 API 결과와 모두 일치 |
| ruff, mypy 1.15.0 | 통과 |
| 브라우저 `check.js` / `r1check.js` | 54 / 16 통과 |

응답 시간(실제 서버, 쿼리마다 30회)
- 보통 쿼리는 중앙값 9~26ms다.
- 조인이 있는 UNION 200개짜리 19KB 쿼리는 중앙값 144ms, p95 379ms로 **p95가 목표 0.3초를 넘었다**.
  - 같은 프로세스 안에서 재면 이 쿼리의 R1은 17ms다. 분석 전체는 중앙값 108ms이고, R1을 끄면 84ms다.
  - 나머지는 파싱(약 85ms)과 개발 서버의 흔들림이다.
  - 재설계 직후 같은 측정은 p95 294ms였다.

### 남은 한계

목록과 이유는 기능 문서 8절의 "R1 판정 방식의 한계"에 있다. 발표에서 짚을 만한 것은 넷이다.
- SQL만 보고 판단한다. 기본키로 한 행만 고르는 쿼리처럼 한 행임을 SQL로 증명할 수 없으면 여러 행으로 본다.
- 범위 조건, 한 행 소스·바깥 행을 거친 연결, 한정자 없는 열은 넉넉하게 연결로 본다. 그래서 놓치는 곱이 있다.
- 조건 안의 서브쿼리는 테이블을 잇지 않는다. 상관 서브쿼리로 붙이는 최신 행 조인과 연결 테이블 `EXISTS`는 곱이 아닌데 걸린다. `LEFT JOIN LATERAL (... LIMIT 1)`로 쓰면 걸리지 않는다.
- `QUALIFY ROW_NUMBER() = 1`, `ROWNUM = 1`, 일부 방언 문법은 알아보지 못한다.

### 확인하지 못한 것

- 3차 검토는 하지 않았다. 지시대로 두 번에서 멈췄다. 2차 검토 뒤에 고친 것은 테스트와 위 재확인으로만 확인했다.
- PostgreSQL 외 DB에 실제로 연결한 확인은 하지 않았다. 다른 방언의 판정은 단위 테스트와 서브에이전트의 sqlglot 실행으로만 봤다.
- 브라우저에서 본 R1 사례는 위 16개 항목뿐이다. 외부 조인, USING, UPDATE·DELETE의 판정은 API와 단위 테스트로만 확인했다.
- 백엔드 전체 테스트, 프론트엔드 Jest, `pre-commit run --all-files`는 돌리지 않았다. 프론트엔드 파일은 바뀌지 않았다.

## 12. 11-29 마무리: 테스트 재실행, 자료 정리

코드는 바뀌지 않았다. 문서와 캡처만 추가했다.

한 일

- **테스트를 다시 돌렸다.** 결과 표는 `FINAL_MATERIALS.md` 4절에 있다.
  - 백엔드: 규칙 716, 커맨드·스키마 22, 파서 회귀 489, SQL Lab API 통합 23 통과.
  - 백엔드 단위 테스트 전체(`tests/unit_tests`)를 처음으로 돌렸다. 5,284 통과, 8 실패, 4 건너뜀. 실패 8개는 모두 `tag_latest_release_test.py`로, git 저장소가 필요한 릴리스 스크립트 테스트라 `.git`이 없는 컨테이너에서는 실패한다. 이 기능과 무관하다.
  - 프론트엔드 Jest(SQL Lab 관련 17개 파일): 276 통과, 1 건너뜀. 11-24와 같다.
- **최종 보고서용 자료를 한 문서로 모았다**: `FINAL_MATERIALS.md`. 화면 캡처 목록, 수정·추가한 파일과 줄 수, 테스트 결과, 중간보고서 설계와 달라진 점이 들어 있다.
- **시연 순서를 만들었다**: `DEMO.md`. 정상 쿼리, `SELECT *`, 쉼표 조인, 설정 변경, 플래그 끔 순서다. 쿼리는 모두 examples DB의 실제 테이블을 쓰고, 기대 결과는 이날 실제 서버에서 확인했다.
- **서버에서 플래그를 끄는 절차를 다시 해 봤다.** 백엔드가 다시 뜨는 데 35초 걸렸고, 끈 상태에서 분석 API는 404, 브라우저 확인(`flagcheck.js`) 7개 항목이 통과했다. 화면은 `screenshots/14-server-flag-off.png`로 남겼다. 다시 켠 뒤 기능이 동작하는 것도 확인했다.
- **`pre-commit run --all-files`를 돌렸다.** 호스트에는 아무것도 설치하지 않고, 컨테이너 안에 있는 pre-commit으로 임시 복제본에서 돌렸다. 이 브랜치가 바꾼 파일에는 문제가 없다. 훅별 결과와 pylint 훅이 실패로 나오는 이유는 `FINAL_MATERIALS.md` 4절에 있다.
- **작업 브랜치를 GitHub에 올렸다.** 지시에 따라 `feature/sqllab-query-analysis`를 `origin`(`https://github.com/leejin727/superset`)에 올리고 추적 브랜치로 설정했다. PR은 만들지 않았다.
  - 처음 시도는 403으로 거부됐다. 이 컴퓨터의 키체인에 저장된 GitHub 인증이 다른 계정(`ansim-drive`)의 것이었다.
  - GitHub CLI에는 `leejin727`이 활성 계정으로 로그인돼 있어서, 그 인증을 이번 push 명령에만 쓰게 해서 올렸다. git 설정과 키체인은 바꾸지 않았다. 다음에 올릴 때 쓸 명령은 `PROGRESS.md` 환경 메모에 있다.
  - 인증을 확인하다가 SSH 접속을 한 번 시험했는데, 그 명령이 원래 없던 `~/.ssh` 폴더를 만들었다(저장소 밖). 내용이 모두 그 명령이 만든 것임을 확인하고 지워서 원래대로 돌렸다.
- **pre-commit을 돌리는 동안 프론트 컨테이너가 메모리 부족으로 죽었고, 복구했다.** 프론트 개발 서버가 떠 있는 채로 저장소 전체 mypy를 돌린 내 실수다. 3절의 순서로 다시 띄웠고, 그 뒤 브라우저 확인 `check.js` 54개와 `r1check.js` 16개가 통과했다. 지금은 세 컨테이너가 모두 떠 있다.

돌리지 않은 것

- 백엔드 통합 테스트 전체. SQL Lab API 파일만 돌렸다. 전체는 Celery 등 여러 서비스가 필요하고 이 환경의 메모리로는 무리다.
- 프론트엔드 전체 테스트와 전체 타입 명령. 메모리 한계로 SQL Lab 관련 파일만 돌렸다.
- pre-commit의 helm-docs 훅(Go 도구 필요)과 프론트 타입 훅(`check-type.js`). 타입은 개발 서버의 전체 검사로 대신했다.

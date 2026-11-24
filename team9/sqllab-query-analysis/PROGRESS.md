# 진행 상황
마지막 갱신: 2026-11-24 15:15 KST (야간 작업 01:50 ~ 03:35, 같은 날 아침과 오후에 후속 작업)

## 체크리스트
- [x] 0단계 환경 확인과 준비
- [x] 1단계 백엔드 규칙 엔진 (단위 테스트 168개 통과)
- [x] 2단계 분석 API (단위 22개, 통합 7개 통과, 실제 호출 확인)
- [x] 3단계 프론트엔드 연결과 배너 (Jest 통과, 대상 파일 타입 검사 오류 0)
- [x] 4단계 Run 가로채기와 확인 모달 (Jest 14개 스위트 237개 통과)
- [x] 5단계 설정 모달 (최종: Jest 17개 파일 276개 통과, 새로 쓴 것 121개)
- [x] 6단계 품질 점검 (전체 재실행, 린트, mypy, 독립 검토 반영)
- [x] 7단계 (선택) 브라우저 자동 확인 (Playwright 54개 항목 통과, 화면 12장)
- [x] 8단계 마무리 문서
- [x] 후속(11-24 아침): 사용자 결정 두 가지 반영 — 서버 기본 규칙은 한계로 기록, R1 완화 (규칙 엔진 단위 테스트 362개 통과)
- [x] 후속(11-24 오후): R1의 한 행 예외에 CTE 추가 (규칙 엔진 단위 테스트 424개 통과)

## 지금 하는 일 / 다음에 할 일
- 모든 단계를 끝냈다. 결과와 아침에 확인할 순서는 `REPORT.md`에 있다.
- 결정이 필요했던 두 가지는 11-24 아침에 답을 받아 반영했고, 오후에 CTE 요청도 반영했다(아래 "후속 작업", `REPORT.md` 10절). 남은 결정 사항은 없다.

## 결정 사항 (무엇을, 왜)
- **examples 역할/DB를 직접 만들었다.** `db-light` 볼륨에 `examples` 역할과 DB가 없어서 `superset-init-light`가 `Exited (1)`로 죽어 있었다(백엔드는 `Created` 상태로 한 번도 뜨지 못함). 원인은 저장소의 `docker/docker-entrypoint-initdb.d/examples-init.sh`가 `psql`을 DB 이름 없이 불러 기본 DB `superset`에 붙으려 하는데, light 구성의 DB 이름은 `superset_light`라서 최초 초기화 때 실패한 것. 볼륨을 지우지 않고, 같은 스크립트를 `PGDATABASE=superset_light`로 한 번 실행해 역할과 DB만 추가했다. 그 뒤 `up -d`로 초기화가 `Exited (0)`으로 끝났다.
- **`superset-node-light`를 한 번 다시 띄웠다.** `up -d` 직후 예시 데이터 적재와 타입 검사가 동시에 돌면서 Docker 메모리(7.7GB)를 넘겨 OOM으로 죽었다. 초기화가 끝난 뒤 `up -d superset-node-light`로 다시 띄웠다.
- `docker/.env-local` 변경으로 `up -d`가 light 컨테이너 4개를 재생성(Recreate)했다. 지시서가 시킨 명령의 결과이고, 볼륨과 예전 `superset_*` 컨테이너는 그대로다. `--remove-orphans`는 쓰지 않았다.
- 예전 `superset_*` 컨테이너는 이미 모두 정지 상태여서 `docker stop`을 실행할 필요가 없었다.

- **프론트엔드 타입 검사는 메모리가 빠듯하다.** `superset-node-light`의 최초 타입 검사가 혼자서 약 6.8GB까지 쓴다(webpack 설정의 검사기 한도가 8GB, Docker 전체가 7.7GB). 백엔드와 같이 떠 있으면 OOM으로 컨테이너가 죽는다. 백엔드를 잠깐 내리고(`stop superset-light`) 프론트만 띄워 최초 검사를 통과시킨 뒤(이후 2.7GB로 내려감) 백엔드를 다시 올리는 순서로 해결했다. 저장소 파일(`webpack.config.js`)은 건드리지 않았다. 절차는 "환경 메모"에 있다.
- **기능 플래그 생명주기는 `development`로 했다.** `config.py`의 `IN DEVELOPMENT` 구역에 알파벳 순서로 넣었다(`PRESTO_EXPAND_DATA` 다음). 새로 만든 실험 기능이라서.
- **플래그가 꺼져 있으면 `/api/v1/sqllab/analyze/`는 404를 돌려준다.** "플래그가 꺼지면 기존과 완전히 같다"를 백엔드에서도 지키려고 엔드포인트 첫 줄에서 `is_feature_enabled("SQLLAB_QUERY_ANALYSIS")`를 확인한다.
- **요청의 `rules`는 서버 기본값 위에 규칙별·키별로 덮어쓴다.** `{"R1": {"enabled": false}}`만 보내면 R1의 수준과 나머지 규칙은 `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES` 값을 그대로 쓴다.
- **DB 접근 권한 확인은 `estimate`와 같은 호출을 썼고, 그 호출은 6.1.0에서 실제로는 거부하지 않는다.** `security_manager.raise_for_access(database=...)`는 `table`·`query`·`sql` 없이 DB만 넘기면 어떤 분기에도 걸리지 않고 그냥 끝난다(`superset/security/manager.py` 2484행 `if database and table or query:`). 즉 기존 `QueryEstimationCommand.validate()`의 접근 확인도 사실상 동작하지 않는다(상위 코드의 문제, 이번 범위 밖이라 고치지 않음). 분석은 DB에 아무것도 보내지 않는 정적 검사이고 결과는 사용자가 보낸 SQL에만 의존하므로 설계대로 같은 호출을 그대로 썼다. 실제 관문은 `can_read on SQLLab` 권한과 DB 존재 여부(없으면 404)다. 통합 테스트로 확인: Gamma+sql_lab 사용자는 200, SQLLab 권한이 없는 사용자는 403.
- **Jinja는 `estimate`와 똑같이 `template_params`가 있을 때만 렌더링한다.** 파라미터 없이 `{% if %}` 같은 Jinja 블록을 쓴 쿼리는 파싱에 실패해 "분석 불가(PARSE)" 정보 항목이 나온다.
- **프론트엔드 테스트와 타입 검사는 개발 서버 없이 일회성 컨테이너로 돌린다.** 백엔드가 떠 있는 상태에서 프론트 파일을 고치면 개발 서버의 타입 재검사가 메모리를 넘겨 `superset-node-light`가 또 OOM으로 죽었다. 그래서 작업 중에는 개발 서버를 내려 두고, Jest와 `tsc`를 `docker compose run --rm --no-deps superset-node-light ...`로 실행한다. 개발 서버는 브라우저 확인 때만 "환경 메모"의 순서로 올린다.
- **전체 타입 검사 대신 "바뀐 파일만" 타입 검사.** 지시서가 `npm run type`(전체)을 금지했고 개발 서버의 검사기는 메모리 때문에 못 쓰므로, 바뀐 파일과 그 테스트만 `include`한 임시 tsconfig를 Git이 무시하는 `superset-frontend/node_modules/.cache/team9-tsc/tsconfig.json`에 두고 `tsc -p`로 돌린다. 의존하는 파일까지 4,789개를 10초, 1.3GB로 검사한다. 개발 서버 검사와 달리 테스트 파일도 검사한다.
- **분석 결과가 없을 때 수동 분석 버튼은 토스트로 알린다.** 설계상 findings가 없으면 배너를 띄우지 않는데, 그러면 "분석" 버튼을 눌러도 아무 반응이 없어 보인다. 버튼으로 분석했을 때만 "No issues were found in the query." 성공 토스트를 띄운다.
- **분석 요청이 실패하면 배너 자리에 정보 수준으로 "The query could not be analyzed: …"를 보여 준다.** 조용히 넘어가면 보호 기능이 꺼진 줄 모르기 때문. 실행은 막지 않는다.
- **재분석 중에는 이전 결과를 유지한다.** `QUERY_ANALYSIS_STARTED`에서 결과를 지우면 배너가 사라졌다 다시 나타나며 편집기 높이가 출렁인다. `status`만 `running`으로 바꾸고 `result`는 둔다.
- **설정이 바뀌면 분석 결과를 비운다.** `SET_QUERY_ANALYSIS_SETTINGS`에서 `queryAnalyses`를 `{}`로 되돌린다. 이전 규칙으로 계산한 결과가 남아 있으면 틀린 정보가 되기 때문.
- **설정의 `enabled`가 꺼져 있으면 분석 버튼과 배너를 숨긴다.** 설정(톱니) 버튼은 플래그가 켜져 있는 한 항상 보이게 해서 다시 켤 수 있게 한다(5단계).
- **분석 요청은 재시도하지 않고 5초에서 끊는다.** `SupersetClient`는 기본으로 502·503·504와 네트워크 오류를 1초 간격으로 3번 재시도한다. 그대로 두면 분석 서버가 불안정할 때 Run이 3초 넘게 멈춘다. `analyzeQuery()`에 `fetchRetryOptions: { retries: 0 }`과 `timeout: 5000`(`QUERY_ANALYSIS_TIMEOUT_MS`)을 줬다. 분석은 보통 수 ms라 5초를 넘기면 포기하고 쿼리를 실행한다.
- **확인 모달에는 확인이 필요한 항목만 보여 준다.** `blockLevel` 이상인 finding만 요약한다(정보 항목은 배너에 그대로 있다).
- **"이 탭에서 다시 묻지 않기"는 `SqlEditor`의 `useRef`에 둔다.** Redux나 localStorage에 넣지 않아서 새로고침하면 초기화된다. 체크한 뒤에도 분석과 배너는 계속 동작하고 모달만 건너뛴다.
- **CTAS/CVAS("CREATE TABLE AS") 실행은 분석을 거치지 않는다.** 지시서가 지정한 경로(Run 버튼, 핫키 3개)만 바꿨다. `autorun`과 `SqlFormExtension`에 넘기는 `startQuery`도 그대로다.
- **SqlEditor 통합 테스트에서 결과 창(`SouthPane`)과 편집기(`EditorWrapper`)는 모킹했다.** 결과 창까지 렌더링하면 컨테이너를 새로 띄운 첫 실행에서 모달을 닫은 뒤 테스트가 30초 멈추는 일이 간헐적으로 있었다(React 17 `act`와 결과 창 타이머가 겹치는 것으로 보이나 원인을 끝까지 확인하지는 않았다). 모킹한 뒤 새 컨테이너에서 3번 연속 30개 모두 통과했다. 편집기 모킹은 `Ctrl+Shift+Enter` 핫키 함수를 꺼내 직접 호출하려는 것.
- **설정 모달에 기능 전체 스위치("Analyze queries")를 넣었다.** 지시서의 모달 항목 목록에는 없지만 설정 타입에 `enabled`가 있고 `runQueryWithAnalysis()`가 그 값을 보므로, 켜고 끌 수단이 필요하다. 끄면 나머지 항목은 비활성으로 보이고 값은 유지된다.
- **설정은 "Save"를 눌러야 적용·저장된다.** "Restore defaults"도 화면 값만 기본으로 돌리고, Save를 눌러야 저장된다. Cancel이나 닫기는 바꾼 값을 버린다.
- **확인 기준 선택지는 세 가지만 뒀다**(위험 이상 / 주의 이상 / 묻지 않음). 타입은 `'info'`도 허용하지만 지시서의 세 가지만 화면에 낸다.
- **라디오 그룹마다 `name`을 명시했다.** 이름이 겹치면 브라우저가 한 그룹으로 취급해 서로 선택을 해제한다(테스트 환경에서 실제로 발생).
- **mypy는 일회성 컨테이너에 임시로 설치해 돌렸다.** 백엔드 이미지에 mypy가 없다. `run --rm` 컨테이너 안에서만 `uv pip install mypy==1.15.0 types-...`(pre-commit 설정과 같은 버전·스텁)를 하고 검사했다. 컨테이너가 지워지면 같이 사라지고 호스트에는 아무것도 설치하지 않았다. 결과: pre-commit과 같은 조건(별도 venv에 mypy와 스텁만 설치)에서 바꾼 Python 7개 파일 모두 오류 0. 앱 환경(서드파티 타입이 보이는 조건)에서는 `superset/sqllab/api.py`에 오류 11건이 나오는데 10건은 6.1.0 원본에도 있고, 1건은 기존 엔드포인트가 모두 쓰는 `event_logger.log_this_with_context` 패턴을 내 엔드포인트도 쓴 것이다.
- **독립 검토(서브에이전트)를 받고 다음을 고쳤다.**
  - R5: `UPDATE a JOIN b ON a.id = b.id SET ...`, `DELETE a FROM a JOIN b ON ...`처럼 WHERE는 없지만 JOIN 조건으로 걸러지는 문장은 제외(위험 오탐이었다). JOIN 조건이 서브쿼리 안에만 있으면 그대로 걸린다.
  - R1: 열이 어느 테이블 것인지 판단할 때 `e.payload.user_id` 같은 구조체 필드(sqlglot은 `payload`를 테이블로, `e`를 스키마로 파싱)와, 이름이 같은 테이블 둘(`s1.t`, `s2.t`)을 처리. 쿼리의 소스 이름과 맞춰 보고, 알 수 없으면 "연결 있음" 쪽으로 판단.
  - Jinja 렌더링이 실패하면(정의 안 된 변수, 파라미터 이름이 `sql`인 경우 등) 500 대신 PARSE 정보 항목("The query template could not be rendered…")을 돌려준다.
  - 분석 응답이 깨져 있으면(`result`나 `findings`가 없음) 실패로 처리하고 실행은 진행한다. `runQueryWithAnalysis()`에도 try/catch를 둬서 어떤 예외가 나도 실행으로 넘어간다.
  - Run을 연타하면 분석이 끝나기 전 두 번째 클릭이 쿼리를 한 번 더 실행하던 문제. 분석 대기 중에는 Run을 무시한다(`useRef` 플래그).
  - 확인 모달이 닫히는 애니메이션 동안 목록이 비던 문제. 열림 여부(`isConfirmOpen`)와 내용(`pendingRun`)을 분리했다.
- **검토에서 나왔지만 고치지 않은 것** (REPORT의 "알려진 문제"에 옮겨 적는다): 서버 설정 `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES`가 SQL Lab 화면에는 반영되지 않는 점(화면이 항상 5개 규칙을 다 보내므로. 고치려면 설계 범위 밖인 `superset/views/base.py`를 건드려야 한다), 명시적 CROSS JOIN을 항상 위험으로 보는 점(설계 그대로였고, 11-24 아침 결정으로 완화했다), SQL을 고쳐도 배너가 남는 점, R1이 "연결이 하나라도 있는가"만 보는 점.
- **배너를 압축형으로 바꿨다.** 실제 브라우저에서 보니 antd의 설명형 Alert는 항목 3개일 때 약 160px를 차지해 편집기(기본 약 180px)가 거의 사라졌다. 제목 한 줄 + 목록(최대 3줄, 넘으면 스크롤)으로 줄였다.

## 후속 작업 (2026-11-24 아침, 사용자 결정 반영)
- **결정 1: 서버 기본 규칙은 코드를 고치지 않는다.** `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES`는 `rules`를 보내지 않는 API 호출에만 적용되고, SQL Lab 화면은 항상 사용자 설정을 보낸다. 이 내용을 `team9/features/sqllab-query-analysis.md`(5절, 8절)와 `REPORT.md`(1절, 9절)에 한계로 적었다.
- **결정 2: R1 완화.** `superset/sql/analyze.py`와 `tests/unit_tests/sql/test_analyze.py`만 고쳤다(커밋 `c30a56172f`, 테스트만 다듬은 `ba7110a659`·`59f2717f1c`). 프론트엔드 파일은 건드리지 않았다.
  - (a) 명시적 CROSS JOIN을 쉼표 조인과 같은 기준으로 판정한다. "CROSS면 바로 해당" 분기와 방언 구분 헬퍼(`_comma_join_parsed_as_cross`)를 지웠다. 모든 방언이 같은 코드 경로를 탄다.
  - (b) 조인 대상이 "모든 선택 열이 집계 함수이고 GROUP BY가 없는 서브쿼리"면 제외한다(`CartesianJoinRule._is_single_row`).
- **(b)의 세부 기준은 내가 정했다.** 요청 문장은 "모든 선택 열이 집계 함수"였다.
  - 집계를 감싼 식도 집계 열로 본다: `COALESCE(max(x), 0)`, `max(x) - min(x)`, `CAST(max(ts) AS DATE)`, `count(*) FILTER (WHERE ...)`, `percentile_cont(0.5) WITHIN GROUP (ORDER BY x)`. 결과가 한 행인 것은 같고, 이런 식을 빼면 흔한 쿼리에 모달이 계속 뜬다. 판정은 "식 안에 집계가 하나 이상 있고, 집계 밖에는 열·윈도 함수·서브쿼리가 없다"이다.
  - 집계가 없는 열이 하나라도 섞이면(`SELECT max(x), 1`, `SELECT k, max(x)`) 예외로 보지 않는다. 요청 문장 그대로다.
  - sqlglot이 집계로 아는 함수(`exp.AggFunc`)만 집계로 친다. 사용자 정의 집계는 걸린다. SQLite의 `MAX(a, b)`는 스칼라 함수라 집계에서 뺐다.
  - 괄호를 한 겹 더 친 서브쿼리는 풀어서 본다. UNION, PIVOT/UNPIVOT이 붙은 서브쿼리는 예외로 보지 않는다.
- **넣지 않은 것: CTE 이름 참조와 FROM 첫 소스 (CTE는 같은 날 오후에 요청을 받아 넣었다. 아래 "오후" 참고).** `WITH m AS (SELECT max(x) FROM t) ... CROSS JOIN m`과 `FROM (SELECT max(x) FROM t) m CROSS JOIN a`는 의미상 같은 안전한 쿼리지만 여전히 걸린다. 요청이 "조인 대상이 서브쿼리"였고, 둘 다 별도 처리가 필요하다. CTE는 이름 해석(같은 이름의 실제 테이블, WITH 안의 정의 순서)을 해야 한다. FROM 첫 소스까지 보면 `UPDATE t SET ... FROM (SELECT max(x) ...) m, v`에서 `v`와 대상 테이블 `t`의 곱을 놓치게 되므로 UPDATE/DELETE를 따로 다뤄야 한다. 조인 대상이 한 행 이하면 어떤 문장에서든 행 수가 늘지 않으므로, 조인 대상만 보는 지금 방식은 문장 종류를 가릴 필요가 없다. 현재 동작은 테스트에 적어 두었고, 문서의 한계에 넣었다.
- **확인.** 규칙 엔진 362, 커맨드·스키마 22, 파서 회귀 489, 통합 테스트 파일 전체 23(`-k analyze` 7) 통과. ruff·mypy 통과. 떠 있는 서버에 분석 API를 8가지 SQL로 호출해 판정을 확인했고(`REPORT.md` 10절 표), 집계 서브쿼리 CROSS JOIN 쿼리는 `/execute/`로 실제 실행해 10행을 받았다.
- **돌리지 않은 것.** 백엔드 전체 테스트, 프론트엔드 Jest, 브라우저 확인. 프론트엔드는 바뀐 파일이 없다.

### 오후: CTE 추가 (사용자 요청 "CTE도 넣어줘")
- **한 일.** 조인 대상이 테이블 이름이고 그 이름이 한 행짜리 집계 CTE를 가리키면 R1에서 뺀다. `_find_cte(table)`을 추가하고 `_is_single_row`가 이를 쓰게 했다(커밋 `488b255313`). 고친 파일은 아침과 같은 둘이다.
- **CTE 이름은 SQL의 가시 범위대로 찾는다.** 틀리게 찾으면 실제 테이블을 한 행짜리로 보고 위험을 놓치므로, 애매하면 못 찾는 쪽(=걸리는 쪽)으로 했다.
  - 조인에서 위로 올라가며 가장 가까운 WITH 절부터 본다.
  - CTE 본문 안에서는 그 CTE보다 먼저 정의된 CTE만 본다. `WITH m AS (SELECT max(a.x) FROM a CROSS JOIN m)`의 안쪽 `m`은 실제 테이블이고, 뒤에 정의된 CTE도 그 자리에서는 보이지 않는다. `WITH RECURSIVE`도 같게 했다(PostgreSQL은 뒤의 CTE를 참조할 수 있지만 MySQL은 아니라서 엄격한 쪽을 골랐다).
  - 스키마·카탈로그를 붙인 이름은 CTE로 보지 않는다.
  - 이름 비교는 파일의 다른 곳과 같이 소문자로 한다. 따옴표로 대소문자를 구분한 이름은 구별하지 못한다(알고 둔 한계).
- **따라가지 않는 것.** 한 행짜리 CTE를 `SELECT * FROM m`으로 감싼 다른 CTE, UNPIVOT이 붙은 CTE 참조. FROM의 첫 소스는 아침과 같이 넣지 않았다.
- **테스트 문자열.** 처음에는 CTE 접두어를 상수로 두고 f-string으로 이어 붙였는데 ruff S608(SQL 문자열 조립)에 13건 걸렸다. `noqa`를 붙이지 않고 SQL을 그대로 풀어 썼다.
- **확인.** 규칙 엔진 424(아침 362 + 62), 커맨드·스키마 22, 파서 회귀 489, 통합 테스트 파일 전체 23 통과. ruff·mypy 통과. 떠 있는 서버에 CTE 6가지를 포함해 다시 호출했고(`REPORT.md` 10절 표), 한 행짜리 CTE와의 CROSS JOIN 쿼리는 `/execute/`로 실행해 10행을 받았다.
- **돌리지 않은 것.** 아침과 같다(백엔드 전체, 프론트엔드 Jest, 브라우저).

## 설계와 달라진 점
규칙 엔진 (`superset/sql/analyze.py`). 컨테이너에서 sqlglot 28.10.0 AST를 직접 찍어 보고 정했다.

- **R1, 명시적 CROSS JOIN (11-24 아침 결정으로 바뀜).** 설계는 "`kind`가 CROSS이면 바로 해당"이다. 지금은 쉼표 조인·ON 없는 JOIN·CROSS JOIN을 모두 같은 기준(두 테이블을 잇는 등호 조건이 없을 때만 해당)으로 보고, 방언에 따른 차이가 없다. 밤의 구현은 `FROM a, b`를 `CROSS JOIN`과 똑같은 AST(`kind=CROSS`)로 만드는 여섯 방언(SQLite·BigQuery·ClickHouse·Databricks·Hive·Spark)에서만 이렇게 하고 PostgreSQL·MySQL 등은 설계대로였다.
- **R1, 한 행짜리 집계 서브쿼리 예외 (11-24 아침 결정으로 추가, 설계에 없음).** 조인 대상이 "모든 선택 열이 집계 함수이고 GROUP BY가 없는 서브쿼리"이거나 그런 CTE의 이름이면 해당하지 않는다(CTE는 같은 날 오후 요청으로 추가). 세부 기준과 넣지 않은 경우는 위 "후속 작업"에 있다.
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
- **`analysis_unavailable(message, error)` 추가.** 파싱 실패와 템플릿 렌더링 실패가 같은 모양의 PARSE 결과를 만들도록.

API

- `AnalyzeQuerySchema`는 `EstimateQueryCostSchema`를 상속하고 `sql` 설명만 바꿨다. 규칙 설정 검증용으로 `QueryAnalysisRuleSchema`(enabled: bool, level: info|warning|danger)를 추가했다. 잘못된 수준 이름은 400.
- 플래그가 꺼져 있으면 엔드포인트가 404를 돌려준다(설계에는 없던 동작, 위 결정 사항 참고).

프론트엔드

- **`analyzeQuery(queryEditor, sql?)`, `runQueryFromSqlEditor(..., sql?)`에 선택 인자 `sql`을 추가했다.** 분석은 비동기인데 `Ctrl+Shift+Enter`(현재 문장 실행)는 문장을 선택 → 실행 → 선택 해제를 한 번에 한다. 분석 응답을 기다리는 동안 선택이 풀리므로, 나중에 `startQuery()`가 상태를 다시 읽으면 문장 하나가 아니라 편집기 전체가 실행된다. 그래서 Run을 누른 순간의 SQL을 잡아 두고, 그 SQL을 분석하고, 확인 후에도 바로 그 SQL을 실행한다. 인자를 안 주면 두 함수 모두 기존과 똑같이 동작한다.
- `runQueryFromSqlEditor`에 `sql`을 넘긴 경우 `updateTabState`는 "넘긴 SQL이 편집기 전체와 같은가"로 정한다(원래는 실행 시점에 선택 영역이 없는가). 선택이 풀린 뒤에 실행되어도 값이 원래와 같게 하려는 것. 이 필드를 읽는 코드는 프론트엔드에 없다.
- **`src/SqlLab/middlewares/persistSqlLabStateEnhancer.ts`도 고쳤다(설계 표에는 없는 파일).** `SQLLAB_BACKEND_PERSISTENCE`가 꺼진 구성에서는 이 파일이 `sqlLab` 상태의 모든 키를 localStorage에 쓴다. `queryAnalyses`를 저장하지 않는다는 요구를 지키려면 여기서 걸러야 한다. 걸러낼 키 목록(`NON_PERSISTENT_STATE_KEYS`)은 설계가 지목한 `utils/reduxStateToLocalStorageHelper.ts`에 두었다. `queryAnalysisSettings`도 같이 제외했다(전용 키 `sqlLab.queryAnalysisSettings`에 따로 저장하므로). 플래그가 꺼진 경우 저장되는 내용은 기존과 바이트 단위로 같다.
- **`QueryAnalysisPanel`에서 `QueryAnalysisFindingList`를 함께 export한다.** 배너와 확인 모달이 같은 목록을 쓴다.
- **규칙·수준 표시 이름과 `isLevelAtLeast()`, `sanitizeQueryAnalysisSettings()`를 `utils/queryAnalysisSettings.ts`에 같이 뒀다.** 설계의 세 가지(`load…`, `save…`, `DEFAULT_…`) 외 추가분.
- **`SqlLabRootState.sqlLab`의 두 필드는 선택(`?`)으로 선언했다.** 기존 `queryCostEstimates?`와 같은 방식. 필수로 하면 기존 테스트 픽스처 수십 곳이 타입 오류가 난다.
- **SqlEditor 통합 테스트는 새 파일 `SqlEditor/SqlEditorQueryAnalysis.test.tsx`에 뒀다.** 기존 `SqlEditor.test.tsx`는 건드리지 않았다.

## 건너뛴 것과 이유
- **배너 항목 클릭 시 해당 문장으로 커서 이동.** 지시서가 "어려우면 생략"으로 둔 항목. 백엔드가 문장 위치(줄 번호)를 돌려주지 않고, 편집기 핸들 등록소(`src/core/sqlLab`의 `editorHandleRegistry`)는 모듈 밖에서 조회하는 함수가 없다. 둘 다 설계 범위 밖 파일을 고쳐야 한다. 대신 문장이 여러 개면 항목에 "Statement N:"을 붙였다.
- **`npm run test` 전체, `npm run type` 전체.** 지시서가 금지. SQL Lab 관련 파일만 지정해 돌렸다.
- **`pre-commit run --all-files`.** 호스트에 pre-commit이 없고 훅도 설치돼 있지 않다. 훅이 하는 검사 중 ruff, mypy, prettier, oxlint, 기능 플래그 문서 동기화는 컨테이너에서 직접 했다. 프론트 타입 훅(`scripts/check-type.js`)은 돌리지 못했다.
- **백엔드에서 플래그를 끈 화면의 캡처.** 확인은 했지만(7개 항목 통과) 캡처를 다시 찍는 과정에서 지워졌다. `11-flag-off.png`는 프론트에서 플래그를 끈 경우다.
- **서버 기본 규칙을 화면에 반영하는 일.** 범위 밖 파일(`superset/views/base.py`)을 고쳐야 해서 밤에는 하지 않았고, 11-24 아침에 "코드는 고치지 않고 한계로 적는다"로 결정됐다.
- **R1 예외를 FROM 첫 소스까지 넓히는 일.** 요청 범위 밖이고 `UPDATE ... FROM` 같은 문장의 별도 처리가 필요해서 하지 않았다("후속 작업" 참고). CTE 이름 참조는 아침에는 넣지 않았다가 오후 요청으로 넣었다. 명시적 CROSS JOIN 판정 완화는 밤에는 설계 변경이라 하지 않았다가 11-24 아침 결정으로 했다.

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
- 통합 테스트(동작 확인됨, 처음 한 번은 테스트 DB 준비로 약 4분, 이후 15초): `docker compose -f docker-compose-light.yml run --rm pytest-runner pytest tests/integration_tests/sql_lab/api_tests.py -k analyze -p no:cacheprovider -q`
- `docs/static/feature-flags.json` 갱신: 컨테이너에 `scripts/`가 없어서 스크립트를 표준 입력으로 넣어 실행했다.
  `docker compose -f docker-compose-light.yml exec -T superset-light sh -c 'mkdir -p /tmp/ff/scripts && cat > /tmp/ff/scripts/extract_feature_flags.py && ln -sfn /app/superset /tmp/ff/superset && python /tmp/ff/scripts/extract_feature_flags.py' < scripts/extract_feature_flags.py > docs/static/feature-flags.json`
- **분석 API 응답 시간** (컨테이너 안에서 `requests`로 각 30회, examples DB): 쉼표 조인·`SELECT *`·정상·깨진 SQL 모두 중앙값 4~5ms, 20문장 스크립트 10ms, UNION 200개짜리 긴 쿼리 32ms(p95 139ms). 코드 재시작 직후 첫 호출만 190ms. 목표 0.3초 이내.
- 실제 호출 결과: 쉼표 조인(`SELECT * FROM bart_lines, project_management`) → `level: danger`, R1+R2+R3 / `SELECT * FROM birth_names WHERE gender = 'boy'` → `info`, R3 / `SELECT name, num FROM birth_names WHERE state = 'CA' LIMIT 10` → findings 없음, `level: null` / `database_id` 누락 → 400 / `SELECT FROM WHERE` → 200, PARSE 항목 / 없는 DB → 404.
- **프론트엔드 Jest (개발 서버 없이, 동작 확인됨)**:
  `docker compose -f docker-compose-light.yml run --rm --no-deps superset-node-light sh -c "cd /app/superset-frontend && npx cross-env NODE_ENV=test jest --maxWorkers=1 <테스트 경로>"`
- **프론트엔드 타입 검사 (바뀐 파일만)**:
  `docker compose -f docker-compose-light.yml run --rm --no-deps superset-node-light sh -c "cd /app/superset-frontend && NODE_OPTIONS=--max-old-space-size=4096 npx tsc -p node_modules/.cache/team9-tsc/tsconfig.json"`
- **프론트엔드 린트**: 위와 같은 `run --rm --no-deps` 안에서 `npx prettier --write <파일> && npx oxlint --config oxlint.json <파일>`. oxlint 경고 21건은 모두 기존 코드의 것(내가 추가한 줄에는 없음), 오류 0.
- **mypy (일회성 컨테이너, 동작 확인됨)**:
  `docker compose -f docker-compose-light.yml run --rm --no-deps --entrypoint sh superset-light -c "cd /app && uv venv -q /tmp/mypyenv && uv pip install -q --python /tmp/mypyenv/bin/python mypy==1.15.0 types-cachetools types-simplejson types-python-dateutil types-requests types-redis==4.6.0.4 types-pytz types-croniter types-PyYAML types-setuptools types-paramiko types-Markdown && /tmp/mypyenv/bin/mypy --check-untyped-defs <파일들>"`
- **브라우저 확인 (Playwright 공식 이미지, 동작 확인됨)**: 개발 서버는 `localhost`와 `*.local` 호스트만 받는다(`webpack.config.js`의 `allowedHosts`). 컨테이너 이름으로 접속하면 "Invalid Host header"가 나오므로 `--add-host superset.local:<프론트 컨테이너 IP>`로 이름을 붙인다. 전체 명령은 `REPORT.md` 4절. 스크립트는 `browser-check/check.js`, 플래그를 서버에서 끈 상태용은 `browser-check/flagcheck.js`.
- **기능 플래그를 켜고 끌 때**: `docker/.env-local`을 고친 뒤 `docker compose -f docker-compose-light.yml up -d --no-deps superset-light`(백엔드만 재생성, 약 1분). 그냥 `up -d`를 하면 env 파일을 같이 쓰는 컨테이너 넷이 모두 재생성되고 프론트의 타입 검사와 겹쳐 메모리가 넘친다.
- **프론트 컨테이너가 OOM으로 죽었을 때 살리는 순서** (`docker inspect superset-superset-node-light-1 --format '{{.State.OOMKilled}}'`가 true):
  1. `docker compose -f docker-compose-light.yml stop superset-light`
  2. `docker compose -f docker-compose-light.yml up -d --no-deps superset-node-light`
  3. 로그에 `No typescript errors found.`가 나올 때까지 대기(약 2~3분)
  4. `docker compose -f docker-compose-light.yml start superset-light`
- examples 역할 복구에 쓴 명령:
  `docker compose -f docker-compose-light.yml exec -T -e PGDATABASE=superset_light db-light bash /docker-entrypoint-initdb.d/examples-init.sh`

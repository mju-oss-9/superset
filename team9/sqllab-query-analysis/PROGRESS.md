# 진행 상황
마지막 갱신: 2026-11-29 (야간 작업 11-24 01:50 ~ 03:35, 11-24 아침·오후 후속 작업, 11-25 R1 판정 방식 재설계, 11-29 마무리)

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
- [x] 후속(11-25): R1 판정 방식 재설계 — 예외 대신 "한 행 증명 + 묶음 세기" 두 단계로 정리 (아래 "R1 판정 방식 재설계")
- [x] 마무리(11-29): 테스트 재실행, 최종 보고서용 자료(`FINAL_MATERIALS.md`), 시연 순서(`DEMO.md`), pre-commit, GitHub에 브랜치 올리기 (아래 "11-29 마무리")

## 지금 하는 일 / 다음에 할 일
- 모든 단계를 끝냈다. 결과와 아침에 확인할 순서는 `REPORT.md`에 있다.
- 결정이 필요했던 두 가지는 11-24 아침에 답을 받아 반영했고, 오후에 CTE 요청도 반영했다(아래 "후속 작업", `REPORT.md` 10절).
- 11-25에 R1 판정 방식을 다시 짰다(아래 "R1 판정 방식 재설계", `REPORT.md` 11절). 사용자 지시에 따라 R1은 이것으로 더 고치지 않고, 남는 것은 문서의 한계로 둔다.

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

## R1 판정 방식 재설계 (2026-11-25)

요청: R1에 예외를 덧붙이지 말고 판정 방식을 정리해서, 남은 한계 세 가지(FROM 순서, 감싼 CTE, 따옴표 이름)를 근본에서 없앨 것. `superset/sql/analyze.py`와 그 테스트만 고치고, `superset-frontend/`는 건드리지 않는다. API 형식·규칙 ID·기본 수준·메시지는 그대로 둔다.

### 환경 (작업 시작 시)
- 맥이 재부팅된 직후였다. Docker가 다시 뜨면서 light 스택과 함께 **예전 `superset_*` 스택(`superset_app`, `superset_worker`, `superset_worker_beat`, `superset_db`, `superset_cache`)도 다시 떠 있었다**(`restart: unless-stopped`라서 Docker 종료로 멈춘 컨테이너가 되살아난 것). 워커 둘은 재시작을 반복하고 있었다. 지시서(TASK.md)가 승인한 "예전 superset_* 컨테이너 정지"에 따라 `docker stop`으로 원래 상태(정지)로 돌렸다. 지우지는 않았다.
- 프론트 컨테이너가 최초 타입 검사 중(4.8GB)이라 메모의 순서대로 백엔드를 잠깐 내리고, `No typescript errors found.`가 나온 뒤 다시 올렸다.

### 1. 고치기 전 코드로 요청의 예를 돌린 결과 (36개 중 13개 틀림)
요청에 적힌 예 36개(안 걸려야 할 13개, 걸려야 할 22개, 오류 없이 처리할 1개)를 커밋 `ab4c947765`의 코드로 돌렸다.

- 정상인데 걸린 것 (5개)
  - `WITH m AS (SELECT max(x) AS mx FROM t) SELECT * FROM m CROSS JOIN a` — 한 행 소스를 앞에 적음
  - `SELECT * FROM (SELECT max(x) AS mx FROM t) s, a` — 같은 경우, 서브쿼리
  - `WITH m ..., w AS (SELECT * FROM m) SELECT * FROM a CROSS JOIN w` — 감싼 CTE
  - `... CROSS JOIN (SELECT x FROM b ORDER BY ts DESC LIMIT 1) s` — LIMIT 1
  - `... CROSS JOIN (SELECT 0.1 AS rate) p` — FROM 없는 SELECT
- 곱인데 안 걸린 것 (8개)
  - `FROM a, b, c, d WHERE a.id = b.id AND c.id = d.id` — "연결이 하나라도 있는가"만 봐서 두 덩어리를 놓침
  - `JOIN b ON TRUE`, `JOIN b ON 1 = 1`, `LEFT JOIN b ON b.active` — ON이 있으면 무조건 통과
  - `WHERE a.id = b.id OR a.x = 1`, `WHERE NOT (a.id = b.id)` — WHERE 안 어디든 등호가 있으면 연결로 봄
  - `WITH "M" ... CROSS JOIN m`, `WITH m ... CROSS JOIN "M"` — 이름을 소문자로만 비교
- 걸리긴 했지만 내용이 틀린 것 (1개): `WITH m ... FROM m CROSS JOIN a CROSS JOIN b` — 항목이 2개였고 첫 항목이 "m × a"를 곱이라고 했다(실제 곱은 a × b 하나).
- `SELECT * FROM a, a`는 예외 없이 처리됐다(이것은 처음부터 맞았다).

### 2. 테스트를 먼저 추가
`tests/unit_tests/sql/test_analyze.py`의 R1 구역을 새 기준으로 다시 짰다(기존 사례는 모두 남기고 기대값이 바뀐 것만 옮김). 요청의 예 36개를 그대로 담은 테스트, 순서·문법을 바꿔도 결과가 같은지(모든 순열 × 쉼표/CROSS JOIN/JOIN ON), 방언별 이름 풀이(postgresql, snowflake, mysql, sqlite, bigquery), 방언별 행 제한(TOP, LIMIT BY, explode), UPDATE·DELETE를 넣었다. 고치기 전 코드에서 664개 중 **164개 실패**(한 행 서브쿼리 템플릿 80, 방언 13종 26, 순서 16, 요청 예 14, 그 밖 28).

### 3. 구현 (지금 구조를 살린 가장 작은 변경)
- **sqlglot의 scope(`build_scope`)는 쓰지 않았다.** 컨테이너에서 확인해 보니 (1) UPDATE·DELETE에서는 `None`을 돌려줘서, 그 FROM·USING의 소스와 CTE 풀이를 잃는다(기존 테스트 `WITH m ... UPDATE t ... FROM u, m`이 깨진다). (2) 이 버전에서는 `FROM a, a`에서 예외를 내지 않았다(요청의 "확인된 사실"과 다름). (3) 지금 구현한 CTE 찾기(`_find_cte`)가 scope와 같은 답을 낸다. 8개 방언 × 15개 쿼리로 조인된 테이블 120개를 비교해 불일치 0건이었다. 그래서 블록 순회와 `_find_cte`는 그대로 두고 판정만 바꿨다.
- **이름 비교**: 식별자를 방언 규칙으로 정규화(`normalize_identifiers`)한 AST에서 비교한다. 정규화해도 바뀌는 이름이 없으면(PostgreSQL에서 소문자로 쓴 보통의 쿼리) 복사하지 않고 원래 AST를 쓴다. 바뀌면 복사본을 정규화한다. 결과의 이름(`detail.tables`, 메시지)은 항상 쓴 그대로다.
- **판정**: 블록(SELECT·UPDATE·DELETE)마다 소스를 모으고(괄호로 묶은 조인은 풀어서), 1단계로 "최대 한 행"을 증명하고, 2단계로 조건이 잇는 소스끼리 묶은 뒤(union-find), 여러 행 소스가 든 묶음이 둘 이상이면 보고한다.

### 4. 초안과 달라진 점과 이유
- **"집계 SELECT"를 "GROUP BY 없이 집계 함수를 쓰는 SELECT"로 정했다(11-24의 "모든 선택 열이 집계"보다 넓다).** SQL에서 GROUP BY 없는 집계는 다른 열이 섞여도 결과가 한 행이다(PostgreSQL은 그런 쿼리를 오류로 거부하고, MySQL·SQLite는 한 행을 돌려준다). 그래서 `SELECT count(*) AS n, 'x' AS label FROM t`도 한 행이다. HAVING 안의 집계도 인정한다. 단 SELECT 목록에 집합 반환 함수(`generate_series`, `unnest`, `explode`…)나 sqlglot이 모르는 함수(집계 바깥)가 있으면 인정하지 않는다. 모르는 함수는 `jsonb_array_elements(jsonb_agg(x))`처럼 집합 반환 함수일 수 있어서다.
- **LIMIT 1은 UNION 전체에 붙어도 인정한다.** 결과가 한 행 이하인 것은 같다. `PERCENT`, `WITH TIES`, ClickHouse `LIMIT 1 BY`는 인정하지 않는다. `FETCH FIRST ROW ONLY`(개수 생략)는 1로 본다.
- **"모든 소스가 한 행" 기준에서 `ROLLUP`·`CUBE`·`GROUPING SETS`·`WITH TOTALS`·`CONNECT BY`는 뺐다.** 한 행에서도 소계 행이나 계층 행이 더 생긴다.
- **SEMI·ANTI JOIN의 오른쪽은 여러 행 소스로 세지 않는다.** 왼쪽 행을 거르기만 하고 늘리지 않는다.
- **`USING`·`NATURAL`·`POSITIONAL`·`ASOF` 조인은 바로 앞에 적힌 소스와 잇는다.** 어느 열로 잇는지는 스키마 없이는 모르지만, SQL 문법상 바로 왼쪽과의 조인이다.
- **OR는 모든 가지가 잇는 소스 쌍만 인정한다.** 한 가지 안에서 여러 조건을 거쳐 이어지는 쌍도 그 가지가 잇는 것으로 본다(처음에는 직접 잇는 쌍만 봤는데, 1차 검토에서 `(o.cid = c.id AND c.region = r.id) OR (o.cid = c.id AND o.region = r.id)`가 잘못 걸려서 바꿨다). 한정자 없는 열이 있는 가지는 연결로 보지 않는다.
- **한정자 없는 열("그런 조건 하나는 묶음 두 개만 잇는다")의 구현**: 그 조건이 아는 소스가 있으면 그 소스의 묶음을 첫 번째 다른 묶음과, 아는 소스가 없으면 첫 두 묶음을 잇는다고 본다. 남는 묶음 수는 순서와 무관하고, 메시지에는 실제로 남은 묶음의 테이블이 나온다. 다른 테이블의 열을 읽는데 그 열에 한정자가 없는 `UNNEST(arr)`, ClickHouse `ARRAY JOIN arr`도 같은 방식으로 다룬다.
- **이름이 같은 소스 둘(`s1.t`, `s2.t`)은 스키마로 구별한다.** 그래도 모르면 "어느 소스인지 모르는 열"로 본다.
- **UPDATE·DELETE의 대상 테이블도 소스로 본다.** 그래서 `UPDATE t SET a = 1 FROM u`(조건 없음)와 `DELETE FROM t USING u`도 R1에 걸린다. PostgreSQL에서 실제로 t × u 조인이 일어나는 문장이다.
- **보고 방식**: 블록마다 "첫 묶음과 이어지지 않은 묶음" 하나당 항목 하나. 메시지에는 그 묶음에서 처음 적힌 여러 행 소스의 이름, `detail.tables`에는 그 소스까지 적힌 소스 이름. 판정(몇 건인지)은 순서와 무관하고, 어느 테이블 이름이 들어가는지만 적은 순서를 따른다. `detail`에 키는 추가하지 않았다.
- **결과의 이름**: 테이블은 테이블 이름, 그 밖의 소스는 별칭을 쓴다(`generate_series(1, 3) g` → `g`). 별칭이 없는 함수나 VALUES는 그 방언의 SQL로 보여 준다(`GENERATE_SERIES(1, 3)`). 같은 이름이 여러 번 나와도 지우지 않아서, 보고하는 소스가 항상 `tables`의 마지막에 온다(1차 검토에서 `orders o1 ..., orders o2`의 `tables`가 보고하는 소스를 빠뜨린 것을 고침).
- **서브쿼리를 통한 연결: 넣었다가 되돌림 (최종은 초안 그대로).** 1차 검토에서 그룹별 최신 행을 붙이는 쿼리(`JOIN orders o ON o.id = (SELECT max(o2.id) FROM orders o2 WHERE o2.cid = c.id)`)가 곱으로 걸리는 것이 나와서, 조건이 서브쿼리를 통해서라도 두 소스의 열을 함께 쓰면 잇는 것으로 바꿨다. 2차 검토에서 이 때문에 실제 곱을 놓치는 경우가 여럿 나왔다. `(SELECT COUNT(*) FROM purchases x WHERE x.user_id = u.id AND x.product_id = p.id) = 0`처럼 반조인을 다르게 쓴 표현, 서브쿼리 안의 OR나 한쪽만 거르는 조건, 두 테이블을 따로 읽는 서브쿼리다. 서브쿼리가 정말 두 테이블을 잇는지는 서브쿼리 안을 다시 분석해야 하고, `= 0`·`IS NULL`·`CASE WHEN EXISTS` 같은 부정 표현은 그래도 가려낼 수 없다. 그래서 초안대로 "조건 안의 서브쿼리가 읽는 열은 바깥 블록의 연결로 치지 않는다"로 되돌렸다. 최신 행 조인과 연결 테이블 `EXISTS`는 곱이 아닌데 걸리는 한계로 남긴다(기능 문서 8절). 최신 행은 `LEFT JOIN LATERAL (... ORDER BY ... LIMIT 1)`로 쓰면 걸리지 않는다. FROM에 쓴 LATERAL·UNNEST·테이블 함수가 다른 소스의 열을 읽으면 잇는 것은 초안 그대로다.
- **바깥 쿼리의 열은 "바깥 행" 하나 (1차 검토 후).** 처음에는 바깥 쿼리의 소스마다 따로 점을 두었는데, 서브쿼리가 도는 동안 바깥 행은 하나로 정해져 있으니 바깥 쿼리의 어느 테이블 열이든 같은 한 행짜리 소스로 보는 것이 맞다. `b.k = a.k AND c.k = x.k`와 `b.k = a.k AND c.k = a.k2`의 판정이 달랐던 것을 고쳤다.
- **외부 조인 (1·2차 검토 후, 초안에 없음).** LEFT·FULL JOIN은 왼쪽을, RIGHT JOIN은 오른쪽을 모두 남긴다. 그래서 ON 조건(과 LEFT JOIN LATERAL의 상관 참조)은 남는 쪽의 소스끼리는 잇지 않고, 다른 쪽을 남는 쪽의 소스 하나에만 잇는다. 그 하나는 남는 쪽에서 여러 행일 수 있는 첫 소스다. 1차에서는 LEFT·FULL만 다뤘고 "먼저 적힌 소스"를 골랐다. 2차 검토에서 두 문제가 나왔다. 한 행짜리 설정값 CTE를 앞에 적으면 그것이 골라져 판정이 순서에 따라 달라졌고, RIGHT JOIN 오른쪽에 괄호로 묶은 곱(`RIGHT JOIN (calendar d CROSS JOIN stores s)`)을 놓쳤다. 그래서 여러 행 소스를 고르게 하고 RIGHT도 같은 방식으로 다뤘다. o–c 조건을 LEFT JOIN의 ON에 잘못 적어 orders × customers가 남는 실수를 잡는다.
- **ANTI JOIN의 조건은 아무것도 잇지 않는다 (1차 검토 후).** 조건에 맞지 않는 행을 남기는 조인이라 `NOT EXISTS`와 같다. SEMI JOIN의 조건은 `EXISTS`처럼 잇는다.
- **`USING`·`NATURAL`·`POSITIONAL`·`ASOF`의 짝 (1·2차 검토 후).** 처음에는 바로 앞에 적힌 소스와 이었는데, 그 자리에 한 행짜리 소스가 있으면 순서에 따라 판정이 달라졌다. 1차 후에는 바로 앞에서부터 거슬러 올라가 여러 행일 수 있는 첫 소스와 이었다. 2차 검토에서 두 문제가 나왔다. 쉼표를 넘어가서 짝을 찾았고(쉼표는 JOIN보다 느슨하게 묶이므로 `o, m JOIN b USING (dt)`의 b는 m과만 조인된다), `USING` 열을 실제로 가진 한 행짜리 서브쿼리(`CROSS JOIN (SELECT max(snapshot_date) AS snapshot_date ...) latest JOIN balances b USING (snapshot_date)`)를 건너뛰었다. 최종: 같은 FROM 항목 안에서만 찾는다. `USING` 열을 출력하는 서브쿼리·CTE가 있으면 그것과, 없으면 가장 가까운 여러 행 소스와 잇는다.
- **UPDATE·DELETE의 대상이 FROM·USING의 항목을 가리키는 경우 (1·2차 검토 후).** T-SQL `UPDATE o ... FROM orders o`와 MySQL `DELETE FROM o USING orders o ...`에서는 대상이 따로 있는 테이블이 아니다. 대상이 FROM·USING 항목의 별칭이거나, 별칭 없는 같은 테이블이면 같은 소스로 본다. T-SQL은 별칭이 있는 같은 테이블도 같은 소스로 본다(문서상 한 번만 나오면 같은 객체). 2차에서 두 가지를 보탰다. 대상 자체에 별칭이 있으면(`UPDATE orders o ... FROM orders`) 다른 복사본으로 보고, 스키마를 한쪽에만 적은 `dbo.orders`와 `orders`는 같은 테이블로 본다. PostgreSQL에서 `UPDATE t ... FROM t AS t2`는 자기 조인이라 따로 본다.
- **그 밖의 한 행 판정 보완 (1·2차 검토 후).** 윈도 함수의 인자 안에 있는 집계(`sum(count(*)) OVER ()`)는 쿼리를 집계 쿼리로 만든다. 이때 윈도 함수를 감싼 `IGNORE NULLS`·`RESPECT NULLS`(`LAST_VALUE(x) IGNORE NULLS OVER ...`)를 집계로 잘못 본 회귀가 2차에서 나와 고쳤다. `LIMIT (1)`도 1로 본다. Oracle·MySQL의 `DUAL`은 한 행이다.
- **파서가 문법 오류가 아닌 예외를 내는 경우 (1차 검토 후).** 서브쿼리를 150단 넘게 겹치면 sqlglot이 `RecursionError`를 내고, `analyze_sql`이 이것을 잡지 못해 API가 500을 돌려줬다(화면은 "분석하지 못함"을 띄우고 실행은 했다). 이제 파싱 중 어떤 예외든 "분석 불가"(PARSE) 항목으로 돌려주고 경고 로그를 한 줄 남긴다. R1 밖의 변경이지만 `analyze.py` 안이고 "분석 실패가 실행을 막지 않는다" 원칙을 지키는 일이라 함께 고쳤다.
- **성능**: 정규화가 이름을 바꾸지 않으면 AST를 복사하지 않고, CTE가 없으면 CTE 찾기를 건너뛰고, 원래 이름 대응표는 보고할 항목이 있을 때만 만든다. 조인이 있는 UNION 200개짜리 쿼리(19KB)에서 R1 시간이 63ms → 약 20ms가 됐다.

### 5. 기대값을 바꾼 기존 테스트 (이유)
- 연결로 보게 된 것 → 안 걸림: `a, b WHERE a.id > b.id`, `a CROSS JOIN b WHERE a.id > b.id` (범위 조건도 연결, 요청의 기준)
- 한 행으로 보게 된 것 → 안 걸림: 서브쿼리 `SELECT 1 AS one`, `SELECT k, MAX(x) AS mx FROM t`, `SELECT MAX(x) AS mx, 1 AS one FROM t`, `SELECT MAX(x) + y AS mx FROM t`(4절의 집계 기준), CTE `WITH m AS (SELECT k, MAX(x) AS mx FROM t)`, 감싼 CTE `n AS (SELECT * FROM m)` (감싼 CTE 한계 해소)
- 순서와 무관해진 것 → 안 걸림: `FROM (SELECT MAX(x) AS mx FROM t) m CROSS JOIN a`, `WITH m ... FROM m CROSS JOIN a` (FROM 순서 한계 해소)
- 걸리게 된 것: `INNER JOIN b ON TRUE`(요청의 기준), `FROM a, generate_series(1, 3) g`(다른 테이블을 읽지 않는 테이블 함수는 여러 행이고 이어지지 않음), `EXISTS (SELECT 1 FROM a, b WHERE a.id = o.id)`(b가 아무것과도 이어지지 않음. 예전에는 바깥 열 `o.id`를 "모르는 열"로 봐서 통과)
- 결과가 바뀐 것: `UPDATE t SET a = 1 FROM u, v WHERE t.id = u.id`의 `tables`가 `["u", "v"]` → `["t", "u", "v"]`(대상 테이블도 소스), `a CROSS JOIN ((SELECT MAX(x) ...) m CROSS JOIN b)`가 2건 → 1건 `["a", "m", "b"]`(괄호 안 테이블도 바깥 쿼리의 소스, m은 한 행)
- 검토 반영으로 바뀐 것: 내가 이번에 새로 쓴 `FROM a, a`의 기대값을 `["a"]` → `["a", "a"]`로 바꿨다(이름을 지우지 않음). `EXISTS (SELECT 1 FROM c WHERE c.a_id = a.id AND c.b_id = b.id)`는 1차 후 "안 걸림"으로 바꿨다가, 2차 후 처음처럼 "걸림"으로 되돌렸다(위 "서브쿼리를 통한 연결").
- 실패 격리 테스트 보강: 예외 시 로그(`Query analysis rule R1 failed`)가 남는지 확인을 추가하고, R1 내부(`_is_normalized`)에서 예외가 나도 R2·R3·R4·R5 결과가 그대로인지 보는 테스트를 추가했다. `analyze_script`가 이미 규칙별로 예외를 잡고 로그를 남기고 있어서 코드는 고칠 필요가 없었다.

### 6. 독립 검토 (구현을 보지 않은 서브에이전트)
규칙 설명과 실행 방법만 주고, `analyze.py`·테스트·`team9/` 문서는 열지 말라고 했다. 컨테이너 안에서 `analyze_sql`과 `CartesianJoinRule().check`를 직접 불러 확인하게 했다.

1차: 17개 엔진에서 약 800개 쿼리를 돌렸고, `check`가 예외를 낸 경우는 없었다. 16가지를 찾았다.
- 고친 것 (커밋 `65fe78db93`)
  - T-SQL UPDATE·MySQL DELETE USING의 대상을 따로 센 오탐
  - 상관 서브쿼리로 잇는 최신 행 조인을 곱으로 본 오탐
  - USING·NATURAL이 한 행짜리 소스와 짝지어져 순서에 따라 판정이 달라진 것
  - ANTI JOIN의 조건이 왼쪽 테이블들을 이어 버린 미탐
  - LEFT·FULL JOIN의 ON에 적은 조건이 남는 쪽을 이어 버린 미탐
  - 바깥 쿼리의 서로 다른 테이블을 거친 연결의 판정이 엇갈린 것
  - OR 가지 안의 간접 연결
  - 윈도 인자 안의 집계, `LIMIT (1)`, `DUAL`
  - `tables`에서 보고하는 소스가 빠지던 것과 "(subquery)"로만 나오던 이름
  - 깊은 중첩에서 분석이 예외로 끝나던 것
- 한계로 남긴 것 (기능 문서 8절): `QUALIFY ROW_NUMBER() = 1`·`ROWNUM = 1`·`GROUP BY ()`·`GROUP BY ALL`, NULL끼리 같다고 손으로 쓴 OR, 열처럼 보이는 키워드, LATERAL이 바깥 열을 SELECT 목록에서만 읽는 경우, DuckDB의 LATERAL 생략·Snowflake `(+)`·ClickHouse `PASTE JOIN`, sqlglot이 모르는 집계 함수(PostgreSQL `jsonb_agg` 등), SEMI JOIN 안의 괄호 조인, 파싱하지 못하는 일부 문법.
- 고친 것마다 테스트를 넣었다(`test_cartesian_join_review_cases` 1차 37개, 깊은 중첩 1개).

2차 (마지막): 1차의 약 800개를 다시 돌리고 약 330개를 새로 돌렸다. `check`의 예외는 없었다. 1차 항목은 모두 고쳐진 것으로 확인됐고, 새로 11가지가 나왔다.
- 고친 것 (커밋 `9bc73d28eb`)
  - 윈도 함수를 감싼 `IGNORE NULLS`를 집계로 본 회귀
  - 외부 조인이 한 행짜리 소스에 붙어 순서에 따라 판정이 달라지던 것
  - 1차에서 넓힌 서브쿼리 연결 때문에 생긴 미탐 여러 가지(되돌림)
  - LEFT JOIN LATERAL의 상관 참조와 ON이 왼쪽 두 테이블을 이어 버린 것
  - RIGHT JOIN 오른쪽의 곱
  - DML 대상 매칭의 두 구멍
  - USING이 쉼표를 넘어 짝을 찾던 것과, USING 열을 가진 한 행 서브쿼리를 건너뛰던 것
- 한계로 남긴 것 (기능 문서 8절)
  - OR를 그 OR만 보고 판단하는 것(`a JOIN b ON a.id = b.id JOIN c ON (c.x = a.x OR c.x = b.x)`가 걸림)
  - WHERE가 외부 조인을 내부 조인으로 바꾸는 경우(`... LEFT JOIN c ... WHERE c.id IS NOT NULL`)
  - LATERAL이 두 테이블을 따로 읽거나 SELECT 목록에서만 읽는 경우
  - 최신 행 조인과 연결 테이블 EXISTS가 걸리는 것(서브쿼리 연결을 되돌린 대가)
- 사용자 지시대로 검토는 두 번에서 멈췄다. 2차에서 고친 것은 테스트(`test_cartesian_join_review_cases`에 14개 추가, 1차 3개 기대값 되돌림)와 아래 재확인으로만 확인했고, 3차 검토는 하지 않았다.

### 7. 최종 확인 (2차 검토 반영 후, 커밋 `9bc73d28eb` 기준)
- 규칙 엔진 `tests/unit_tests/sql/test_analyze.py` 716 통과 (재설계 전 424 → 테스트 먼저 추가 664 → 1차 검토 702 → 2차 검토 716)
- 커맨드·스키마 22, 파서 회귀 489, `tests/unit_tests/sql`·`commands/sql_lab`·`sql_lab_test.py` 묶음 960, API 통합 테스트 파일 전체 23(`-k analyze` 7) 통과
- 요청의 예 36개: 0개 틀림. CTE 이름 풀이를 sqlglot scope와 비교: 8개 방언, 조인된 테이블 120개, 불일치 0
- 기능 문서의 examples DB 예 12개를 실제 API로 돌려 표와 모두 일치
- ruff format·check, mypy 1.15.0(pre-commit과 같은 조건) 통과
- 브라우저(Playwright): 기존 `check.js` 54개, 새 `r1check.js` 16개 모두 통과(캡처는 임시 폴더에 저장하고, 새 R1 화면 두 장만 `12-`, `13-`으로 저장소에 추가)
- 응답 시간(실제 서버, 각 30회): 쉼표 조인 중앙값 8.9ms, CTE를 앞에 쓴 쿼리 9.3ms, 묶음 둘 8.7ms, 한 행 CTE 30개 26ms, 20문장 18.6ms. 조인이 있는 UNION 200개(19KB)는 중앙값 144ms, p95 379ms로 **p95가 목표 0.3초를 넘었다**. 같은 프로세스 안에서 재면 이 쿼리의 R1은 17ms이고, 분석 전체는 중앙값 108ms(R1을 끄면 84ms)다. 대부분은 파싱(약 85ms)과 개발 서버의 흔들림이다. 재설계 직후 같은 측정은 중앙값 124ms, p95 294ms였다.

## 11-29 마무리 (사용자 요청: 3·5·6번 진행, 4번 올리기)

요청받은 것: (3) 백엔드 테스트 전체와 SQL Lab 관련 Jest를 다시 돌려 통과 수 보고, (4) GitHub 개인 저장소(`leejin727/superset`)에 작업 브랜치 올리기, (5) 최종 보고서용 자료 정리, (6) 시연용 쿼리 묶음. 코드는 바꾸지 않았다.

결정한 것

- **"백엔드 테스트 전체"는 단위 테스트 전체(`tests/unit_tests`)까지 돌렸다.** 기능 관련 테스트(규칙·커맨드·파서·SQL Lab API 통합)는 물론 다시 돌렸다. 통합 테스트 전체는 돌리지 않았다. Celery 등 여러 서비스가 필요하고 Docker 메모리(7.7GB)로는 무리라고 판단했다.
- **단위 테스트 전체의 실패 8개는 고치지 않았다.** 모두 `tests/unit_tests/scripts/tag_latest_release_test.py`다. git 저장소 안에서 릴리스 스크립트를 돌려 보는 테스트인데 컨테이너에는 `.git`이 없다. 이 기능이 건드린 파일이 아니다.
- **Jest는 백엔드를 잠깐 내리고 일회성 컨테이너에서 돌렸다.** 메모리 여유를 두려는 것. 끝난 뒤 백엔드를 다시 올렸고 프론트 컨테이너는 죽지 않았다.
- **pre-commit은 컨테이너 안의 임시 복제본에서 돌렸다.** CLAUDE.md가 push 전에 `pre-commit run --all-files`를 요구하는데 호스트에는 pre-commit이 없다. 백엔드 이미지에 pre-commit과 git이 있어서, 저장소를 읽기 전용으로 연결하고 컨테이너 안에서 복제한 뒤 거기서 돌렸다. 호스트에 설치한 것도, 작업 폴더에서 바뀐 것도 없다. Node가 필요한 프론트 훅은 프론트 컨테이너에서 바뀐 파일에 대해 따로 돌렸고, Go가 필요한 helm-docs 훅은 건너뛰었다.
- **pylint 훅의 실패는 그대로 두었다.** 이 브랜치가 6.1.0 태그에서 갈라져서, 훅이 로컬 `master`와 비교하며 6.1.0 릴리스 쪽 파일 117개를 검사한다. 나온 메시지 80개는 모두 이 브랜치가 바꾸지 않은 파일 4개의 기존 경고다. 이 브랜치가 바꾼 Python 5개 파일만 돌리면 10.00/10이다. pylint를 우리 파일에 돌린 것은 이번이 처음이다.
- **시연 5번(플래그 끔)을 실제로 다시 해 봤다.** 발표에서 가장 위험한 단계라서. 백엔드가 다시 뜨는 데 35초, 다시 켜는 데 34초 걸렸다. `docker/.env-local`은 원래대로 되돌렸다(백업과 비교해 동일).
- **시연의 "조건을 넣으면 사라진다" 예로 `hierarchical_dataset` 자기 조인을 골랐다.** `bart_lines`와 `project_management`는 서로 맞는 열이 없어서 조건을 넣으면 0행이 된다. `hierarchical_dataset`은 `parent = id`로 붙이면 11행, 조건을 빼면 144행이라 차이가 잘 보인다.
- **자료는 새 문서 둘로 만들었다**: `FINAL_MATERIALS.md`(보고서에 옮겨 쓸 표), `DEMO.md`(시연 순서). `REPORT.md`는 경과 기록이라 그대로 두고 12절만 보탰다.
- **push는 GitHub CLI의 활성 계정 인증을 그 명령에만 써서 했다.** 평소처럼 `git push`를 하니 403이었다. git이 쓰는 키체인(osxkeychain)에는 `ansim-drive` 계정의 인증이 저장돼 있고, 저장소 주인인 `leejin727`은 GitHub CLI에 활성 계정으로 로그인돼 있었다. 사용자가 올리라고 한 저장소의 주인 계정이므로 그 인증을 쓰되, 설정을 바꾸지 않도록 한 번의 명령에만 적용했다(환경 메모의 명령). 키체인의 인증을 지우거나 `gh auth setup-git`으로 설정을 바꾸는 일은 하지 않았다. PR도 만들지 않았다(요청에 없음).
- **내 실수 하나: 저장소 밖에 폴더를 만들었다가 지웠다.** 인증 수단을 확인하려고 `ssh -T git@github.com`을 `StrictHostKeyChecking=accept-new`로 시험했는데, 이 명령이 원래 없던 `~/.ssh`(known_hosts 한 줄과 에이전트 소켓)를 만들었다. 만든 시각이 모두 그 명령과 같은 것을 확인하고 지워서 `~/.ssh`가 없는 원래 상태로 돌렸다. SSH 키는 이 컴퓨터에 없다.
- **내 실수 둘: pre-commit을 돌리다가 프론트 컨테이너를 죽였다.** 저장소 전체에 mypy를 돌리는 일회성 컨테이너를 프론트 개발 서버가 떠 있는 채로 실행해서, 메모리가 넘쳐 `superset-node-light`가 OOM으로 죽었다(20:56). 마지막 상태 점검에서 발견했고, 환경 메모의 순서(백엔드 정지 → 프론트 기동 → 타입 검사 통과 → 백엔드 기동)로 복구했다. 복구 뒤 브라우저 확인 `check.js` 54개와 `r1check.js` 16개가 통과했다. 다음에는 pre-commit을 돌리기 전에 프론트 개발 서버를 내려야 한다(환경 메모에 적음). 서버 플래그 확인(`flagcheck.js`, 20:54)은 죽기 전에 끝난 것이라 결과는 유효하다.

결과: `REPORT.md` 12절, `FINAL_MATERIALS.md` 4절. 브랜치는 `origin/feature/sqllab-query-analysis`에 있다.

환경에 남은 것: 백엔드 컨테이너를 플래그 확인 때문에 두 번 다시 만들었다(`up -d --no-deps superset-light`). 지금 플래그는 켜져 있다. admin의 SQL Lab에 확인용 쿼리 기록이 더 쌓였다.

## 설계와 달라진 점
규칙 엔진 (`superset/sql/analyze.py`). 컨테이너에서 sqlglot 28.10.0 AST를 직접 찍어 보고 정했다.

- **R1 판정 방식 (11-25 재설계, 설계와 가장 크게 달라진 점).** 설계는 "조인마다: CROSS면 해당, 아니면 WHERE에 두 테이블을 잇는 등호가 있는지"였다. 지금은 블록마다 "한 행임이 증명된 소스는 빼고, 나머지 소스가 조건으로 모두 이어져 있는가"를 본다. 자세한 기준과 이유는 위 "R1 판정 방식 재설계". 아래 R1 항목들은 그 전까지의 경과다.
- **R1, 명시적 CROSS JOIN (11-24 아침 결정으로 바뀜).** 설계는 "`kind`가 CROSS이면 바로 해당"이다. 지금은 쉼표 조인·ON 없는 JOIN·CROSS JOIN을 모두 같은 기준(두 테이블을 잇는 등호 조건이 없을 때만 해당)으로 보고, 방언에 따른 차이가 없다. 밤의 구현은 `FROM a, b`를 `CROSS JOIN`과 똑같은 AST(`kind=CROSS`)로 만드는 여섯 방언(SQLite·BigQuery·ClickHouse·Databricks·Hive·Spark)에서만 이렇게 하고 PostgreSQL·MySQL 등은 설계대로였다.
- **R1, 한 행짜리 집계 서브쿼리 예외 (11-24 아침 결정으로 추가, 설계에 없음).** 조인 대상이 "모든 선택 열이 집계 함수이고 GROUP BY가 없는 서브쿼리"이거나 그런 CTE의 이름이면 해당하지 않는다(CTE는 같은 날 오후 요청으로 추가). 세부 기준과 넣지 않은 경우는 위 "후속 작업"에 있다.
- **R1, 연결 조건의 범위를 조금 넓혔다.** 설계는 "WHERE 안의 `exp.EQ`, 양쪽이 모두 열"인데, (1) 양쪽이 열을 감싼 식이어도 인정(`CAST(a.id AS TEXT) = LOWER(b.code)`), (2) `IS NOT DISTINCT FROM`(`exp.NullSafeEQ`)도 등호로 인정, (3) 같은 SELECT 안 다른 JOIN의 ON 절에 있는 등호도 인정(`FROM a, b JOIN c ON c.a_id = a.id AND c.b_id = b.id`). 모두 위험 오탐을 줄이는 방향. 11-24까지는 `a.id > b.id` 같은 부등호 조건을 연결로 보지 않았고, 11-25 재설계부터는 범위 조건도 연결로 본다.
- **R1, 제외 대상.** 설계의 LATERAL·UNNEST 외에 FROM 절의 테이블 함수(`generate_series`, `jsonb_array_elements`, Snowflake `TABLE(FLATTEN(...))`), ClickHouse `ARRAY JOIN`, T-SQL `CROSS APPLY`, ASOF/POSITIONAL 조인도 제외했다. 실제로 검사하는 대상은 조인 상대가 일반 테이블·서브쿼리·VALUES인 경우뿐이다. 11-25 재설계부터는 제외하지 않고, 다른 소스의 열을 읽으면 그 소스와 이어진 것으로 본다(다른 테이블을 읽지 않는 `generate_series(1, 3)`은 걸린다).
- **R1, `detail.tables`.** 보고하는 소스와 그 앞에 적힌 소스를 순서대로 넣는다(`FROM a, b, c` → `["a","b"]`, `["a","b","c"]` 두 건). 테이블은 별칭이 아니라 테이블 이름을 쓴다.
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
- **R1 예외를 FROM 첫 소스까지 넓히는 일.** 11-24에는 하지 않았고, 11-25 재설계로 순서와 무관하게 판정하게 되면서 해결됐다.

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
- **pre-commit (호스트에 설치하지 않고, 11-29에 동작 확인)**: 백엔드 이미지에 pre-commit과 git이 있다. 저장소를 읽기 전용으로 연결하고 컨테이너 안에서 복제한 뒤 돌린다. 아직 커밋하지 않은 파일까지 보려면 복제 뒤에 `cp -R /repo/team9/. team9/ && git add team9`처럼 덮어쓴다. 훅 환경을 받느라 5~8분 걸린다. **프론트 개발 서버(`superset-node-light`)를 먼저 내리고 돌린다.** 저장소 전체 mypy가 메모리를 많이 써서, 같이 떠 있으면 프론트 컨테이너가 OOM으로 죽는다(11-29에 실제로 죽었다).
  `docker compose -f docker-compose-light.yml run --rm --no-deps -v "$PWD":/repo:ro --entrypoint sh superset-light -c 'export PATH=/app/.venv/bin:$PATH HOME=/tmp/home && mkdir -p $HOME && git config --global --add safe.directory "*" && git clone -q /repo /tmp/work && cd /tmp/work && SKIP=prettier-frontend,oxlint-frontend,custom-rules-frontend,eslint-docs,type-checking-frontend,helm-docs pre-commit run --all-files'`
- **GitHub에 올리기 (11-29에 동작 확인, 사용자가 올리라고 했을 때만)**: 키체인의 인증이 다른 계정 것이라 그냥 `git push`하면 403이 난다. GitHub CLI의 활성 계정(`gh auth status`로 `leejin727`인지 확인)을 그 명령에만 쓴다.
  `git -c credential.helper= -c credential.helper='!gh auth git-credential' push origin feature/sqllab-query-analysis`
- **프론트 훅(바뀐 파일만)**: `run --rm --no-deps superset-node-light` 안에서 `npx prettier --check <파일>`, `npx oxlint --config oxlint.json <파일>`, `node scripts/check-custom-rules.js <파일>`.
- **단위 테스트 전체**: `docker compose -f docker-compose-light.yml exec -T superset-light sh -c 'cd /app && pytest tests/unit_tests -q -p no:cacheprovider'` (약 4분, 백엔드 컨테이너가 2.2GB까지 쓴다).
- examples 역할 복구에 쓴 명령:
  `docker compose -f docker-compose-light.yml exec -T -e PGDATABASE=superset_light db-light bash /docker-entrypoint-initdb.d/examples-init.sh`

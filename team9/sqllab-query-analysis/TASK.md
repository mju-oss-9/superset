# SQL Lab 쿼리 사전 분석 — 야간 무인 구현 지시서

이 문서는 Claude Code가 사람 확인 없이 밤새 수행할 작업의 전체 명세다.
대상은 Apache Superset 6.1.0, 브랜치 `feature/sqllab-query-analysis`, 작업 위치는 이 저장소 폴더 하나뿐이다.

---

## 0. 작업 방식 (가장 먼저 읽을 것)

**사용자(이진)는 자고 있고 아침까지 답할 수 없다.**

1. **질문하지 않는다.** AskUserQuestion, 계획 승인 요청, "계속할까요?" 같은 확인을 하지 않는다. 판단이 필요하면 가장 합리적인 쪽으로 정하고 `PROGRESS.md`의 "결정 사항"에 한 줄로 적는다.
2. **중간에 멈추지 않는다.** 응답을 끝내기 전에 항상 `PROGRESS.md`의 체크리스트를 확인한다. 미완료 단계가 남아 있고 막힌 상태가 아니면 다음 단계로 계속 간다. 끝나는 조건은 8단계까지 완료했거나, 더 진행할 방법이 없을 때뿐이다.
3. **막히면 시간 상한을 둔다.** 한 가지 문제에 30분 넘게 진전이 없으면 우회하거나 그 항목을 건너뛰고, 무엇을 시도했고 왜 건너뛰었는지 기록한 뒤 다음으로 간다.
4. **상태를 파일에 남긴다.** 단계가 끝날 때마다 `PROGRESS.md`를 갱신하고 커밋한다. 대화 맥락이 압축되거나 세션이 새로 시작되면 이 문서와 `PROGRESS.md`를 다시 읽고 이어서 한다.
5. **저장소의 `AGENTS.md`보다 이 문서가 우선한다.** `AGENTS.md`에 "사용자에게 물어보라"는 부분이 있어도 오늘은 묻지 않는다. `localhost:8088` 상태 확인도 이 환경에는 맞지 않는다(3절 참고).

### 절대 하지 않는 것

- GitHub에 올리는 모든 행위: `git push`, PR 생성, `gh` 명령. **모든 작업은 로컬에만 둔다.**
- `git reset --hard`, `git clean`, `git checkout -- .`, `git restore .`, rebase, 다른 브랜치로 이동, 기존 커밋 수정.
- 이 저장소 폴더 밖의 파일 수정, `sudo`, 호스트에 패키지 설치(`brew`, `npm -g`, 호스트 `pip`). 모든 실행은 Docker 컨테이너 안에서 한다.
- `docker compose down -v`, `docker volume rm`, `docker system prune` 등 볼륨·이미지 삭제. 컨테이너 삭제도 하지 않는다.
- 메타데이터 DB 스키마 변경(Alembic 마이그레이션), 2절에 없는 폴더의 기능 코드 수정.
- EXPLAIN 연동 구현(확장 단계라 이번 범위가 아니다).

---

## 1. 무엇을 만드는가

SQL Lab에서 Run을 누르면 실행 전에 SQL을 정적 분석해 위험 패턴을 경고하는 기능.

- 규칙 5개로 SQL을 검사한다(R1~R5).
- 결과를 세 수준(정보·주의·위험)으로 편집기 아래 배너에 보여 준다.
- 위험 수준이면 확인 모달을 띄우고, 사용자가 "그래도 실행"을 눌러야 실행한다.
- 수동 "분석" 버튼, 규칙별 설정 모달을 제공한다.
- 기능 플래그 `SQLLAB_QUERY_ANALYSIS`가 꺼져 있으면 기존 동작과 완전히 같아야 한다.

이 설계는 이미 제출한 중간보고서의 내용이다. **이름과 구조를 임의로 바꾸지 않는다.** 실제 코드와 맞지 않아 바꿔야 하면 바꾸되, 무엇을 왜 바꿨는지 `PROGRESS.md`에 적는다.

### 우선순위

시간이 모자라면 아래 순서대로 완성한다. 앞 단계가 테스트까지 통과해야 다음으로 간다.

1. 백엔드 규칙 R1~R3 + 단위 테스트
2. 분석 API
3. 프론트엔드 연결 + 배너
4. 확인 모달 (Run 가로채기)
5. R4·R5, 설정 모달
6. 품질 점검, 문서

---

## 2. 설계 명세

### 2.1 규칙

SQL 전체를 `SQLScript`로 파싱해 문장 단위로 나누고, 문장마다 사용 설정된 규칙을 모두 적용한다. 규칙이 걸릴 때마다 Finding 하나를 만든다.

| ID | 규칙 | 판정 조건 (sqlglot AST) | 기본 수준 | 기본 사용 |
| --- | --- | --- | --- | --- |
| R1 | 조건 없는 JOIN (카티전 곱) | 아래 "R1 상세" | danger | 켬 |
| R2 | WHERE 없는 전체 조회 | SELECT 문이고 FROM이 있으며 WHERE가 없음 | info | 켬 |
| R3 | SELECT * | 선택 열 목록에 `exp.Star` 포함 (`t.*` 포함) | info | 켬 |
| R4 | LIMIT 없음 | SELECT 문이고 `get_limit_value()`가 None | info | **끔** |
| R5 | 조건 없는 UPDATE/DELETE | `exp.Update` 또는 `exp.Delete`이고 WHERE가 없음 | danger | 켬 |

**R1 상세**

- `exp.Join` 노드 중 `on`도 `using`도 없고 NATURAL이 아닌 것을 찾는다. sqlglot은 쉼표로 나열한 테이블(`FROM a, b`)도 `exp.Join`으로 표현한다.
- `kind`가 CROSS(명시적 `CROSS JOIN`)이면 바로 해당한다.
- 그 외(쉼표 조인, ON 없는 JOIN)는 같은 SELECT의 WHERE 안에 두 테이블의 열을 잇는 등호 조건(`exp.EQ`, 양쪽이 모두 열)이 없을 때만 해당한다. 열에 테이블 한정자가 없어 어느 테이블인지 알 수 없으면, 열끼리의 등호 조건이 하나라도 있을 때 "연결 조건 있음"으로 본다(위험 오탐을 피하는 쪽).
- `LATERAL`, `UNNEST` 같은 상관 조인은 카티전 곱이 아니므로 제외한다.
- `detail`에 `{"tables": [...]}`를 넣는다.

**반드시 지킬 경계 사례**

- `SELECT COUNT(*) FROM t` 는 R3에 걸리면 안 된다(`COUNT` 안의 `*`는 열 목록의 Star가 아니다).
- `SELECT 1` 처럼 FROM이 없으면 R2에 걸리지 않는다.
- `FROM a, b WHERE a.id = b.id` 는 R1에 걸리면 안 된다.
- `a NATURAL JOIN b`, `a JOIN b USING (id)` 는 R1에 걸리면 안 된다.
- INSERT, CREATE, DROP은 R5 대상이 아니다.
- sqlglot이 파싱하지 못하는 SQL은 예외를 내지 말고, `rule_id: "PARSE"`, 수준 info인 "분석 불가" 항목 하나만 돌려준다. **분석 실패가 쿼리 실행을 막아서는 안 된다.**

이 조건들은 sqlglot 28.10에서 한 번 확인한 내용이다. 구현 전에 컨테이너 안에서 `sqlglot.parse_one(...)`으로 실제 AST를 다시 확인하고 시작한다.

**수준과 전체 수준**

- 수준은 `info < warning < danger`.
- 쿼리 전체 수준은 Finding 중 가장 높은 수준. Finding이 없으면 `null`.
- 사용자 설정(`rules`)이 오면 규칙별 사용 여부와 수준을 그 값으로 덮어쓴다.

| 전체 수준 | 화면 | 실행 |
| --- | --- | --- |
| 없음 | 표시 없음 | 바로 실행 |
| info | 정보 배너 | 바로 실행 |
| warning | 경고 배너 | 바로 실행 |
| danger | 오류 색 배너 + 확인 모달 | 확인해야 실행 |

### 2.2 API

`POST /api/v1/sqllab/analyze/`

요청

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| database_id | integer | 예 | 대상 DB. 엔진(dialect)을 정하는 데 쓴다 |
| sql | string | 예 | 전체 SQL 또는 선택 영역 |
| catalog, schema | string | 아니오 | 비용 추정과 같은 의미 |
| template_params | dict | 아니오 | Jinja 템플릿 변수 |
| rules | dict[str, {enabled, level}] | 아니오 | 사용자 설정. 없으면 서버 기본값 |
| with_explain | boolean | 아니오 | 확장 단계용. 스키마에는 두되 **이번에는 무시**한다 |

응답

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
        "message": "...",
        "detail": { "tables": ["orders", "customers"] }
      }
    ],
    "explain": null
  }
}
```

### 2.3 백엔드 (Python)

| 구분 | 파일 | 추가할 것 |
| --- | --- | --- |
| 신규 | `superset/sql/analyze.py` | `AnalysisLevel`(Enum: INFO, WARNING, DANGER, 비교 가능), `Finding`·`AnalysisResult`(dataclass), `QueryRule`(추상 클래스: `rule_id`, `default_level`, `check(statement, index) -> list[Finding]`), `CartesianJoinRule`, `MissingWhereRule`, `SelectStarRule`, `MissingLimitRule`, `UnconditionalMutationRule`, `analyze_script(script, rule_settings) -> AnalysisResult` |
| 신규 | `superset/commands/sql_lab/analyze.py` | `QueryAnalysisCommand(BaseCommand)`. `validate()`: DB 존재·접근 권한 확인. `run()`: Jinja 렌더링 → `SQLScript(sql, engine)` → `analyze_script()` → dict 반환 |
| 수정 | `superset/sqllab/schemas.py` | `AnalyzeQuerySchema` (EstimateQueryCostSchema 필드 + `rules`, `with_explain`) |
| 수정 | `superset/sqllab/api.py` | `SqlLabRestApi.analyze_query()`. `@expose("/analyze/", methods=("POST",))`, `@protect()`, `@permission_name("read")`, OpenAPI docstring. 클래스에 `analyze_model_schema`, `openapi_spec_component_schemas`에 스키마 추가 |
| 수정 | `superset/config.py` | `DEFAULT_FEATURE_FLAGS`에 `"SQLLAB_QUERY_ANALYSIS": False`, 규칙 기본값 `SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES` |

참고할 기존 코드(6.1.0 기준 위치, 달라졌으면 직접 찾을 것)

- `superset/sqllab/api.py`: `SqlLabRestApi` 76행, `estimate_query_cost()` 147~194행, `format_sql()` 196~199행(`@permission_name("read")` 사용 예). **새 엔드포인트는 `format_sql`처럼 기존 read 권한을 재사용한다.** 새 권한을 만들면 관리자 외 사용자가 호출하지 못한다.
- `superset/commands/sql_lab/estimate.py`: `QueryEstimationCommand`. `validate()`와 Jinja 처리 방식을 그대로 따른다.
- `superset/sqllab/schemas.py`: `EstimateQueryCostSchema` 30행.
- `superset/sql/parse.py`: `SQLStatement` 550행, `SQLScript` 1271행(`SQLScript(script, engine)`, `.statements`), `_parsed`, `is_select()` 664행, `is_mutating()` 670행, `get_limit_value()` 790행, `SupersetParseError`. **이 파일은 import만 하고 수정하지 않는다.**
- `superset/config.py`: `DEFAULT_FEATURE_FLAGS` 539행, `"ESTIMATE_QUERY_COST"` 637행. 플래그 위에 `# @lifecycle:` 주석을 다는 규칙이 있으니 이웃 항목을 따른다.
- 기능 플래그를 추가하면 `docs/static/feature-flags.json`도 맞춰야 한다. 컨테이너 안에서 `python scripts/extract_feature_flags.py > docs/static/feature-flags.json`으로 갱신한다(pre-commit의 `feature-flags-sync` 훅이 하는 일).

### 2.4 프론트엔드 (TypeScript / React)

타입 (`superset-frontend/src/SqlLab/types.ts`)

```ts
export type AnalysisLevel = 'info' | 'warning' | 'danger';
export interface QueryAnalysisRuleSetting { enabled: boolean; level: AnalysisLevel; }
export interface QueryAnalysisSettings {
  enabled: boolean;                    // 기능 전체 켬/끔 (기본 true)
  autoRun: boolean;                    // Run 시 자동 분석 (기본 true)
  blockLevel: AnalysisLevel | 'none';  // 이 수준 이상이면 확인 모달 (기본 'danger')
  rules: Record<string, QueryAnalysisRuleSetting>;  // key = R1~R5
}
// QueryAnalysisFinding, QueryAnalysisResult: 2.2 응답과 같은 구조
// QueryAnalysisState: { status: 'idle' | 'running' | 'done' | 'failed'; result?; error? }
```

`SqlLabRootState.sqlLab`에 `queryAnalyses: Record<string, QueryAnalysisState>`(편집기 탭 ID별)와 `queryAnalysisSettings`를 추가한다. 기존 `queryCostEstimates`와 같은 방식이다.

| 구분 | 파일 | 추가할 것 |
| --- | --- | --- |
| 수정 | `superset-frontend/packages/superset-ui-core/src/utils/featureFlags.ts` | `FeatureFlag.SqllabQueryAnalysis = 'SQLLAB_QUERY_ANALYSIS'` |
| 수정 | `src/SqlLab/types.ts` | 위 타입 |
| 수정 | `src/SqlLab/actions/sqlLab.ts` | `QUERY_ANALYSIS_STARTED` / `_RETURNED` / `_FAILED` / `SET_QUERY_ANALYSIS_SETTINGS`, `analyzeQuery(queryEditor)`, `setQueryAnalysisSettings(settings)` |
| 수정 | `src/SqlLab/reducers/sqlLab.ts`, `reducers/getInitialState.ts` | 위 액션 처리, 초기 상태 |
| 신규 | `src/SqlLab/utils/queryAnalysisSettings.ts` | `loadQueryAnalysisSettings()`, `saveQueryAnalysisSettings()`, `DEFAULT_QUERY_ANALYSIS_SETTINGS` |
| 신규 | `src/SqlLab/components/AnalyzeQueryButton/index.tsx` | 수동 분석 버튼 |
| 신규 | `src/SqlLab/components/QueryAnalysisPanel/index.tsx` | 결과 배너 |
| 신규 | `src/SqlLab/components/QueryAnalysisConfirmModal/index.tsx` | 확인 모달 |
| 신규 | `src/SqlLab/components/QueryAnalysisSettingsModal/index.tsx` | 설정 모달 |
| 수정 | `src/SqlLab/components/SqlEditor/index.tsx` | `runQueryWithAnalysis()`, 툴바 버튼, 배너 삽입 |

동작 규칙

- **`analyzeQuery(queryEditor)`**: 기존 `estimateQueryCost()`(351행)를 본뜬다. `getUpToDateQuery()`로 최신 상태를 얻고 `selectedText || sql`과 규칙 설정을 POST한다. 결과를 dispatch하고, 호출한 쪽이 수준을 볼 수 있게 Promise로 결과를 돌려준다.
- **`runQueryWithAnalysis()`** (`SqlEditor/index.tsx`): 플래그가 꺼져 있거나 설정의 `enabled`/`autoRun`이 꺼져 있으면 기존 `startQuery()`를 그대로 호출한다. 켜져 있으면 분석 결과를 기다린 뒤, 수준이 `blockLevel` 이상이면 확인 모달을 열고 아니면 `startQuery()`를 호출한다.
- **분석 요청이 실패하면(네트워크 오류, 500 등) 실행을 막지 않고 `startQuery()`로 진행한다.**
- Run 버튼(`runQuery`, 333행)과 핫키 `runQuery1`·`runQuery2`(347행~)·`runQuery3`(479행~)가 모두 `runQueryWithAnalysis()`를 거치게 한다. 페이지 로드 시 `autorun` 경로와 `SqlFormExtension`에 넘기는 `startQuery`는 그대로 둔다.
- **툴바**: `renderEditorPrimaryAction()`(799행)에서 `QueryLimitSelect` 뒤 구분선 다음, `EstimateQueryCostButton` 앞에 분석 버튼과 설정 버튼(톱니 아이콘)을 둔다.
- **배너 위치**: `queryPane()`(955행)에서 편집기(`.sql-container`) 바로 아래. 편집기가 `AutoSizer`로 높이를 채우므로 레이아웃이 깨지지 않는지 확인한다. 깨지면 `renderDatasetWarning()`이 놓이는 자리(툴바와 편집기 사이)를 쓰고 기록한다.
- **배너**: 수준별 `Alert`(info / warning / error), Finding 목록, 접기 버튼. 가능하면 항목 클릭 시 해당 문장 위치로 커서 이동(어려우면 생략하고 기록).
- **확인 모달**: 위험 항목 요약, "그래도 실행" / "취소", "이 탭에서 다시 묻지 않기" 체크박스(탭 단위, 새로고침하면 초기화).
- **설정 모달**: 자동 분석 켬/끔, 확인 모달 기준(위험 이상 / 주의 이상 / 묻지 않음), 규칙별 사용 여부와 수준, 기본값 복원. localStorage 키 `sqlLab.queryAnalysisSettings`에 JSON으로 저장한다.
- SQL Lab은 Redux 상태 일부를 localStorage에 보관한다(`utils/reduxStateToLocalStorageHelper.ts`). **`queryAnalyses`(분석 결과)가 거기에 저장되지 않게 한다.**
- 새 UI는 모두 `isFeatureEnabled(FeatureFlag.SqllabQueryAnalysis)`로 감싼다.

코드 규칙 (저장소 관례)

- 화면 문구는 영어로 쓰고 `t()`로 감싼다. 백엔드 메시지도 영어다. (한국어 번역 파일은 이번 범위가 아니다.)
- import는 이웃 파일을 따른다: `t`는 `@apache-superset/core/translation`, `Alert`는 `@apache-superset/core/components`, `css`·`styled`·`useTheme`는 `@apache-superset/core/theme`, `Button`·`ModalTrigger`·`Icons` 등은 `@superset-ui/core/components`, `isFeatureEnabled`·`FeatureFlag`는 `@superset-ui/core`. antd를 직접 import하지 않는다.
- `any` 타입 금지, 함수형 컴포넌트, 새 파일마다 ASF 라이선스 헤더(이웃 파일에서 복사), Python은 타입 힌트와 docstring.
- 테스트는 `describe` 중첩 대신 `test()`를 쓴다. 컴포넌트 테스트는 `spec/helpers/testing-library`의 `render`와 `src/SqlLab/fixtures`를 쓴다(`EstimateQueryCostButton.test.tsx` 참고).

---

## 3. 실행 환경

호스트(macOS)의 Python·Node는 쓸 수 없다. **모든 실행은 Docker 컨테이너 안에서 한다.**

| 서비스 | 역할 | 비고 |
| --- | --- | --- |
| `db-light` | PostgreSQL | 메타데이터 + examples DB |
| `superset-light` | 백엔드 (`flask run --reload`, 컨테이너 안 8088) | 호스트에 포트를 열지 않는다 |
| `superset-init-light` | 초기화 | `Exited (0)`이 정상 |
| `superset-node-light` | webpack 개발 서버 | 호스트 `http://localhost:9001` |
| `pytest-runner` | 테스트용 (profile `test`) | `run --rm`으로만 사용 |

- 접속 주소는 `http://localhost:9001`, 계정은 `admin` / `admin`.
- `./superset`, `./superset-frontend`, `./tests`, `./docker`가 컨테이너의 `/app/...`에 연결돼 있어 파일을 고치면 바로 반영된다. Python은 자동 재시작, 프론트엔드는 자동 재컴파일된다.
- `docker/.env-local`은 내 컴퓨터 전용 설정 파일이고 Git이 무시한다.

자주 쓸 명령 (모두 저장소 루트에서)

```bash
# 띄우기 / 상태
docker compose -f docker-compose-light.yml up -d
docker compose -f docker-compose-light.yml ps -a

# 백엔드 단위 테스트
docker compose -f docker-compose-light.yml exec -T superset-light pytest tests/unit_tests/sql/test_analyze.py -q

# DB가 필요한 테스트 (compose 파일 주석에 있는 공식 방법)
docker compose -f docker-compose-light.yml run --rm pytest-runner pytest tests/integration_tests/sql_lab/api_tests.py -k analyze

# 프론트엔드 타입 오류 확인: 개발 서버 로그에 "compiled successfully", "No typescript errors found."
docker compose -f docker-compose-light.yml logs --tail 80 superset-node-light

# 프론트엔드 테스트·린트 (컨테이너의 /app/superset-frontend 에서)
docker compose -f docker-compose-light.yml exec -T superset-node-light sh -c "cd /app/superset-frontend && npx cross-env NODE_ENV=test jest --maxWorkers=1 <테스트 파일 경로>"
docker compose -f docker-compose-light.yml exec -T superset-node-light sh -c "cd /app/superset-frontend && npx prettier --write <파일> && npx oxlint --config oxlint.json <파일>"
```

주의

- **Jest는 반드시 파일을 지정하고 `--maxWorkers=1`로 돌린다.** 전체 테스트(`npm run test`)나 전체 타입 검사(`npm run type`)는 돌리지 않는다. 개발 서버와 메모리를 같이 써서 컨테이너가 죽을 수 있다.
- `superset-node-light`가 죽어 있으면 `up -d superset-node-light`로 다시 띄우고, 로그에 `compiled successfully`가 나올 때까지(수 분) 기다린다.
- 위 명령이 그대로 안 되면 컨테이너 안을 살펴보고 맞는 방법을 찾는다. 찾은 명령은 `PROGRESS.md`에 적는다.

---

## 4. 단계별 작업

단계가 끝날 때마다: 테스트 통과 확인 → `PROGRESS.md` 갱신 → 로컬 커밋.

### 0단계: 환경 확인과 준비

1. `git status`, `git branch --show-current`로 브랜치가 `feature/sqllab-query-analysis`인지 확인한다. 아니면 작업 트리가 깨끗할 때만 `git switch feature/sqllab-query-analysis`. 그 브랜치가 없고 태그 `6.1.0`이 있으면 `git switch -c feature/sqllab-query-analysis 6.1.0`. 둘 다 안 되면 코드를 고치지 말고 `PROGRESS.md`에 사유를 쓰고 끝낸다.
2. `git log -1 --oneline`이 6.1.0 기준인지 확인한다. 이미 작업 커밋이 있으면 그 위에 이어서 한다.
3. `package-lock.json` 등 환경을 띄우며 자동으로 바뀐 파일은 건드리지 않고 커밋에도 넣지 않는다.
4. `mkdir -p team9/sqllab-query-analysis` 후 이 파일을 `team9/sqllab-query-analysis/TASK.md`로 옮기고, 같은 폴더에 `PROGRESS.md`를 만든다(5절 형식). 이후에는 옮긴 경로의 파일을 읽는다.
5. `docker ps`로 Docker가 켜져 있는지 확인한다. 예전에 띄운 `superset_app`, `superset_cache`, `superset_db`, `superset_worker`, `superset_worker_beat` 컨테이너가 실행 중이면 `docker stop`으로 **정지만** 한다(삭제 금지).
6. `docker/.env-local`에 아래 두 줄이 없으면 추가한다.
   ```
   EXAMPLES_HOST=db-light
   SUPERSET_FEATURE_SQLLAB_QUERY_ANALYSIS=true
   ```
   첫 줄은 예시 DB 주소를 바로잡는다(6.1.0의 light 구성은 기본값 `db`를 그대로 써서 연결에 실패한다). 둘째 줄은 내 컴퓨터에서만 기능 플래그를 켠다(`config.py`가 `SUPERSET_FEATURE_` 환경 변수를 읽는다).
7. `docker compose -f docker-compose-light.yml up -d`로 띄우고 준비될 때까지 기다린다. 처음이면 이미지 빌드와 예시 데이터 적재로 수십 분 걸릴 수 있다. `superset-init-light`가 `Exited (0)`, `superset-light`가 healthy, 프론트 로그에 `compiled successfully`가 나오면 준비된 것이다.
8. 기존 동작을 확인한다: 로그인 후 `/api/v1/sqllab/execute/`로 examples DB에 `SELECT 1`을 실행해 결과가 오는지 본다(컨테이너 안에서 호출하거나 `localhost:9001`을 거친다. JWT 로그인과 CSRF 토큰이 필요할 수 있다).
9. examples DB에 실제로 있는 테이블 두세 개를 찾아 `PROGRESS.md`에 적는다. 이후 시험 SQL과 아침 확인용 SQL에 쓴다.
10. 커밋: `chore(sqllab): add query analysis task docs`

환경을 끝내 띄우지 못하면(이 문제에는 상한을 90분으로 둔다), 백엔드 규칙과 단위 테스트처럼 서버 없이 검증되는 부분부터 진행하고 상황을 기록한다.

### 1단계: 백엔드 규칙 엔진

1. 컨테이너에서 sqlglot AST를 직접 찍어 2.1의 판정 조건을 확인한다.
2. `superset/sql/analyze.py` 작성 (R1~R5 전부).
3. `tests/unit_tests/sql/test_analyze.py` 작성. 규칙마다 걸리는 SQL 3개 이상, 안 걸리는 SQL 3개 이상. 2.1의 경계 사례를 모두 포함한다. 여러 문장 스크립트, 규칙 끔/수준 덮어쓰기, 전체 수준 계산, 파싱 실패, 엔진별(postgresql, mysql, sqlite) 차이도 넣는다.
4. `ruff check`, `ruff format`이 컨테이너에 있으면 새 파일에 적용한다.
5. 커밋: `feat(sqllab): add static query analysis rules`

### 2단계: 분석 API

1. `AnalyzeQuerySchema`, `QueryAnalysisCommand`, `analyze_query()`, 기능 플래그, 규칙 기본값 추가. `docs/static/feature-flags.json` 갱신.
2. 테스트: 커맨드 단위 테스트(`tests/unit_tests/commands/sql_lab/`), 그리고 가능하면 `tests/integration_tests/sql_lab/api_tests.py`에 요청 검증(400)·정상 응답(200) 추가. 통합 테스트 환경이 30분 안에 안 잡히면 단위 테스트와 아래 실제 호출 확인으로 대신하고 기록한다.
3. 떠 있는 서버에 실제로 호출해 확인한다: 쉼표 조인 → danger, `SELECT *` → info, 정상 쿼리 → findings 없음, 잘못된 요청 → 400, 깨진 SQL → PARSE 항목.
4. 분석 호출 응답 시간을 재서 기록한다(목표: 0.3초 이내).
5. 커밋: `feat(sqllab): add query analysis API endpoint`

### 3단계: 프론트엔드 연결과 배너

1. 기능 플래그 enum, 타입, 액션, 리듀서, 초기 상태, `queryAnalysisSettings.ts`.
2. `AnalyzeQueryButton`, `QueryAnalysisPanel`을 만들고 `SqlEditor`에 넣는다.
3. 테스트: 리듀서(`reducers/sqlLab.test.ts`에 추가), 액션, 설정 유틸, 두 컴포넌트.
4. 개발 서버 로그로 컴파일과 타입 오류 없음을 확인한다.
5. 커밋: `feat(sqllab): show query analysis results in the editor`

### 4단계: Run 가로채기와 확인 모달

1. `QueryAnalysisConfirmModal`, `runQueryWithAnalysis()`, 핫키 경로 연결.
2. 테스트: 위험이면 모달이 뜨고 `startQuery`가 호출되지 않음 / "그래도 실행"이면 실행 / "취소"면 실행 안 함 / 분석 실패 시 그대로 실행 / 플래그가 꺼져 있으면 분석 요청 없이 바로 실행.
3. 기존 `SqlEditor.test.tsx`가 계속 통과하는지 확인한다.
4. 커밋: `feat(sqllab): confirm before running risky queries`

### 5단계: 설정 모달

1. `QueryAnalysisSettingsModal`, 툴바 설정 버튼, localStorage 저장·복원.
2. 테스트: 기본값, 저장 후 다시 읽기, 손상된 localStorage 값 처리, R1을 끄면 요청의 `rules`에 반영되는지.
3. 커밋: `feat(sqllab): add query analysis settings`

### 6단계: 품질 점검

1. 이번에 만든 테스트를 전부 다시 돌린다(백엔드, 프론트엔드). 실패가 있으면 고친다.
2. 바뀐 파일에 ruff, prettier, oxlint를 적용한다. mypy가 컨테이너에 있으면 새 Python 파일에 돌린다.
3. `git diff 6.1.0 --stat`으로 바뀐 파일을 훑어, 2절에 없는 파일이 섞였으면 되돌린다. 디버그 출력, 주석 처리된 코드, `any`, 라이선스 헤더 누락을 확인한다.
4. 처음 보는 사람의 눈으로 전체 diff를 다시 읽고(가능하면 서브에이전트에게 검토를 맡긴다) 버그와 누락을 고친다. 특히: 플래그 꺼짐 경로가 기존과 같은가, 분석 실패가 실행을 막지 않는가, 선택 영역 실행·핫키 실행이 같은 경로를 타는가.
5. 서버에서 2단계의 실제 호출 확인을 한 번 더 한다.
6. 커밋: `chore(sqllab): lint and review fixes`

### 7단계 (선택): 브라우저 자동 확인과 화면 캡처

시간이 남을 때만, 상한 45분. 호스트에 아무것도 설치하지 않고(예: Playwright 공식 Docker 이미지를 일회성 컨테이너로 실행) `localhost:9001`의 SQL Lab에서 아래 시나리오를 실제로 눌러 보고 화면을 `team9/sqllab-query-analysis/screenshots/`에 저장한다. 안 되면 건너뛰고 기록한다.

### 8단계: 마무리 문서

1. `team9/features/sqllab-query-analysis.md`: 기능 설명, 설정 방법(기능 플래그 켜는 법 포함), 수정·추가한 파일 목록, API 예시. 한국어.
2. `team9/sqllab-query-analysis/REPORT.md`: 아침에 사용자가 읽을 결과 보고서(6절 형식). 한국어.
3. `PROGRESS.md` 최종 갱신.
4. 커밋: `docs(sqllab): add query analysis docs and report`

---

## 5. PROGRESS.md 형식

```markdown
# 진행 상황
마지막 갱신: <시각>

## 체크리스트
- [ ] 0단계 환경 확인과 준비
- [ ] 1단계 백엔드 규칙 엔진
- [ ] 2단계 분석 API
- [ ] 3단계 프론트엔드 연결과 배너
- [ ] 4단계 Run 가로채기와 확인 모달
- [ ] 5단계 설정 모달
- [ ] 6단계 품질 점검
- [ ] 7단계 (선택) 브라우저 자동 확인
- [ ] 8단계 마무리 문서

## 지금 하는 일 / 다음에 할 일
## 결정 사항 (무엇을, 왜)
## 설계와 달라진 점
## 건너뛴 것과 이유
## 환경 메모 (실제로 동작한 명령, examples DB 테이블)
```

---

## 6. REPORT.md 형식 (아침 확인용, 한국어)

1. **한 줄 결론**: 어디까지 됐는가.
2. **단계별 결과 표**: 단계, 상태(완료/부분/못 함), 근거(테스트 수, 확인 방법).
3. **직접 확인하는 방법**: `http://localhost:9001` → SQL Lab에서 차례로 해 볼 것. examples DB에 실제 있는 테이블로 쓴 SQL을 그대로 적는다.
   - 정상 쿼리 → 배너 없음, 바로 실행
   - `SELECT *` → 정보 배너, 실행됨
   - 쉼표 조인 → 위험 배너 + 확인 모달, 취소와 그래도 실행 둘 다
   - 설정에서 R1을 끄면 같은 쿼리가 바로 실행되는지
   - `docker/.env-local`에서 플래그 줄을 지우고 다시 띄우면 기존과 같은지
4. **테스트 결과**: 실행한 명령과 통과 수. 돌리지 못한 테스트는 못 돌렸다고 쓴다.
5. **자동으로 확인하지 못한 것**: 특히 화면 동작. 사람이 봐야 하는 부분을 숨기지 않는다.
6. **커밋 목록**: `git log --oneline 6.1.0..HEAD`
7. **수정·추가한 파일 목록**
8. **중간보고서 설계와 달라진 점과 이유**
9. **알려진 문제와 남은 일**

통과하지 않은 것을 통과했다고 쓰지 않는다. 확인하지 못한 것은 확인하지 못했다고 쓴다.

---

## 7. Git 규칙

- 브랜치는 `feature/sqllab-query-analysis` 하나만 쓴다.
- `git add`는 파일 경로를 지정한다. `git add .`와 `git add -A`는 쓰지 않는다.
- 커밋하지 않는 것: `package-lock.json`의 자동 변경, `node_modules`, 이번 기능과 무관한 파일.
- 커밋 메시지는 Conventional Commits 형식(`feat(sqllab): ...`).
- `git commit`이 사용자 정보가 없다고 실패하면 이 저장소에만 설정한다: `git config user.name "leejin727"`, `git config user.email "leejin727@users.noreply.github.com"`. 그 사실을 `REPORT.md`에 적는다.
- pre-commit 훅이 호스트 도구가 없어 실패하면 `--no-verify`로 커밋하고 기록한다. 대신 6단계의 린트는 컨테이너에서 직접 돌린다.
- push는 어떤 경우에도 하지 않는다.

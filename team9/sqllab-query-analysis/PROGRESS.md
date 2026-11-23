# 진행 상황
마지막 갱신: 2026-11-24 02:00 KST

## 체크리스트
- [x] 0단계 환경 확인과 준비
- [ ] 1단계 백엔드 규칙 엔진
- [ ] 2단계 분석 API
- [ ] 3단계 프론트엔드 연결과 배너
- [ ] 4단계 Run 가로채기와 확인 모달
- [ ] 5단계 설정 모달
- [ ] 6단계 품질 점검
- [ ] 7단계 (선택) 브라우저 자동 확인
- [ ] 8단계 마무리 문서

## 지금 하는 일 / 다음에 할 일
- 지금: 1단계 (sqlglot AST 확인 → `superset/sql/analyze.py` → 단위 테스트)
- 다음: 2단계 분석 API

## 결정 사항 (무엇을, 왜)
- **examples 역할/DB를 직접 만들었다.** `db-light` 볼륨에 `examples` 역할과 DB가 없어서 `superset-init-light`가 `Exited (1)`로 죽어 있었다(백엔드는 `Created` 상태로 한 번도 뜨지 못함). 원인은 저장소의 `docker/docker-entrypoint-initdb.d/examples-init.sh`가 `psql`을 DB 이름 없이 불러 기본 DB `superset`에 붙으려 하는데, light 구성의 DB 이름은 `superset_light`라서 최초 초기화 때 실패한 것. 볼륨을 지우지 않고, 같은 스크립트를 `PGDATABASE=superset_light`로 한 번 실행해 역할과 DB만 추가했다. 그 뒤 `up -d`로 초기화가 `Exited (0)`으로 끝났다.
- **`superset-node-light`를 한 번 다시 띄웠다.** `up -d` 직후 예시 데이터 적재와 타입 검사가 동시에 돌면서 Docker 메모리(7.7GB)를 넘겨 OOM으로 죽었다. 초기화가 끝난 뒤 `up -d superset-node-light`로 다시 띄웠다.
- `docker/.env-local` 변경으로 `up -d`가 light 컨테이너 4개를 재생성(Recreate)했다. 지시서가 시킨 명령의 결과이고, 볼륨과 예전 `superset_*` 컨테이너는 그대로다. `--remove-orphans`는 쓰지 않았다.
- 예전 `superset_*` 컨테이너는 이미 모두 정지 상태여서 `docker stop`을 실행할 필요가 없었다.

## 설계와 달라진 점
(아직 없음)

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
- examples 역할 복구에 쓴 명령:
  `docker compose -f docker-compose-light.yml exec -T -e PGDATABASE=superset_light db-light bash /docker-entrypoint-initdb.d/examples-init.sh`

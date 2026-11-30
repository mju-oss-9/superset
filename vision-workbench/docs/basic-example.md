# 기본 예제 — 미국 주별 출생 이름 데이터

상태: **P1 사용자 확인 대기**. Superset 실행·로그인·예제 대시보드 확인은 사용자가
Ubuntu 터미널과 브라우저에서 완료했다고 보고했다. 이 Codex 세션은 Docker 소켓과
로컬 네트워크 소켓 생성이 `Operation not permitted`로 차단되어, 실행 DB의 SQL 값과
새 차트·대시보드 저장 상태를 직접 확인하지 못했다. 두 결과물을 생성했다고 기록하지 않는다.

## 확인된 환경과 데이터 정의

| 항목 | 확인 결과 | 근거 |
|---|---|---|
| Superset 소스 | `superset-src`, 태그 `6.1.0`, SHA `c83fb2bb1dcfac41ac51bcebd82471f4a7180d18`, 브랜치 `feature/coco-detection-analysis` | 이 세션에서 Git 확인 |
| 실행 파일 | `docker-compose-image-tag.yml`, `TAG=6.1.0-dev`, 앱 포트 `8088` | 이 세션에서 소스 확인 |
| 런타임 | 초기화 종료, 앱·워커 시작, `/health` HTTP 200, 브라우저 로그인·예제 대시보드 | 사용자 보고; 이 세션에서는 미접속 |
| 예제 로딩 | 기본 설정 `SUPERSET_LOAD_EXAMPLES=yes`; `usa_births_names/data.parquet`가 `birth_names` 테이블로 로드되도록 구현 | 6.1.0 소스와 Compose 설정 확인 |
| 데이터셋 정의 | `birth_names`, DB `examples`, `state` 문자열, `num` BIGINT, 저장 메트릭 `sum__num = SUM(num)` | `usa_births_names/dataset.yaml` 및 로더 확인 |
| 실행 DB의 데이터·컬럼 | 미확인 | 아래 읽기 전용 검증 명령 필요 |
| 실행 DB의 상위 10개 값 | 미확인 | 아래 SQL 결과 필요 |
| `Births by State` 차트 | 생성·재열기 미확인 | 사용자 화면 확인 필요 |
| `Superset Basic Practice` 대시보드 | 생성·재열기 미확인 | 사용자 화면 확인 필요 |

`COUNT(*)`는 원본 행 수이고 `SUM(num)`은 예제에 기록된 출생 건수다. 이 예제를
미국 전체 출생을 빠짐없이 집계한 공식 통계로 설명하지 않는다.

## 실제 DB 확인

호스트의 일반 Ubuntu 터미널에서 프로젝트 루트로 이동해 아래 한 명령을 실행한다.
명령은 Compose 상태 조회, `examples` DB의 **읽기 전용** SQL, health 요청만 수행한다.
Docker 권한 오류가 나는 경우에만 `sudo bash`로 같은 스크립트를 실행한다.

```bash
# 저장소 루트에서 실행
bash vision-workbench/scripts/verify_basic_example.sh
# Docker 권한 오류인 경우: sudo bash vision-workbench/scripts/verify_basic_example.sh
```

이 스크립트는 `TAG=6.1.0-dev`를 설정해 기존 image Compose 프로젝트를 조회하고,
컨테이너 내부에서 실제 `EXAMPLES_DB`·`EXAMPLES_USER` 환경값으로 접속한다.
SQL 원문은 [`../sql/basic_births_by_state.sql`](../sql/basic_births_by_state.sql)에 있다.
`public.birth_names`가 없으면 `docker compose -f docker-compose-image-tag.yml logs --tail=150 superset-init`
결과와 `Data > Datasets`의 `birth_names` 항목에서 DB·schema를 확인한 뒤 원인을 판단한다.
기존 DB나 컨테이너를 지우거나 `load_examples --force`를 실행하지 않는다.

차트와 대조할 SQL은 다음과 같다. `public`이 아닌 schema로 실제 로드됐다면 확인한
schema로 바꿔 실행한다. 기간 `WHERE` 절이 없으므로 예제의 모든 날짜가 대상이다.

```sql
SELECT state, SUM(num) AS total_births
FROM public.birth_names
GROUP BY state
ORDER BY total_births DESC
LIMIT 10;
```

| 순위 | state | total_births |
|---:|---|---:|
| 1–10 | **실제 SQL 결과 입력 대기** | **미확인** |

SQL Lab에서도 DB `examples`와 실제 schema를 선택해 같은 SQL을 실행한다. Docker
직접 조회와 SQL Lab 결과가 같으면 데이터셋 연결과 쿼리 의미를 함께 확인할 수 있다.

## 6.1.0 화면 작업 순서

1. `http://127.0.0.1:8088`에 로그인한다. `Data > Datasets`에서 `birth_names`를
   찾고 DB가 `examples`인지, 컬럼 `state`·`num` 및 `sum__num` 메트릭이 있는지 확인한다.
2. `Charts`에서 `Births by State`, `Dashboards`에서 `Superset Basic Practice`를
   각각 검색한다. 같은 이름이 있으면 먼저 열어 설정과 데이터셋을 확인하고 재사용한다.
3. 차트가 없으면 `Charts > + Chart` 또는 `+ > Chart`에서 `birth_names`와
   `Bar Chart`를 선택하고 `Create new chart`를 누른다. 기존 차트는 열어서 편집한다.
4. `Query`에서 `X Axis = state`, `Metrics = sum__num`(`SUM(num)`), 다른 `Dimensions`는
   비워 둔다. `Time range = No filter`로 설정한다. 이전 예제의 `100 years ago : now`
   같은 제한이 남아 있으면 해제한다.
5. `Sort query by = sum__num`, `Sort Descending = 켜짐`, `Row limit = 10`으로 설정한다.
   `Series limit`는 비우고 `Group remaining as Others`는 끈다. 표시 축의 순서를
   맞추려면 `X-Axis Sort By = sum__num`, `X-Axis Sort Ascending = 꺼짐`으로 둔다.
6. `Create chart` 또는 `Update chart`를 눌러 막대 10개의 `state`와 값을 본다.
   차트 메뉴의 `View query` 또는 데이터 표에서 SQL과 값·순서를 비교한다.
7. `Save chart`에서 이름을 `Births by State`로 지정한다. `Add to dashboard`에서
   기존 `Superset Basic Practice`를 선택하거나 새 이름으로 만든 뒤 `Save & go to dashboard`를
   누른다. 기존 차트를 재사용했다면 대시보드를 열고 `Edit dashboard`의 차트 추가 패널에서
   차트를 한 번만 추가한다.
8. 대시보드에서 차트 크기·배치를 조정하고 `Save`한다. 브라우저 새로고침 후 차트와
   대시보드를 각각 다시 열어 이름·데이터셋·필터·10개 값이 유지되는지 확인한다.

차트의 `Row limit`가 10인지와 `Series limit`가 빈 값인지 구분한다. 이 Bar Chart의
6.1.0 컨트롤은 `Row limit`, `Sort query by`, `Sort Descending`, `X-Axis Sort By`를
각각 제공한다. SQL 결과와 다른 주나 값이 보이면 차트의 기간·추가 필터·집계 메트릭을
먼저 확인한다.

## 검증 기록

- 직접 확인: 공식 checkout의 태그·SHA·브랜치, Compose 포트와 서비스 정의, 예제
  로딩 설정, `birth_names`의 소스 데이터셋 정의와 SQL 메트릭, 검증 스크립트 구문.
- 사용자 보고: 호스트 Superset 앱·워커 시작, 초기화 종료, `/health` HTTP 200,
  브라우저 로그인과 기존 예제 대시보드 표시.
- 사용자 확인 대기: 실제 DB의 `state`·`num`·행 수와 상위 10개 SQL 출력,
  `Births by State` 및 `Superset Basic Practice`의 존재·저장·재접속,
  SQL과 차트 값 일치. 차트 ID, 대시보드 ID, 캡처, export 파일도 아직 없다.

Windows VS Code Remote SSH에서 브라우저가 원격 Ubuntu의 `127.0.0.1:8088`에
접속하지 못하면 VS Code의 **Ports** 패널에서 원격 포트 `8088`을 전달하고,
Windows 브라우저에서 표시된 로컬 전달 주소를 연다.

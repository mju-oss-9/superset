# COCO 20장 기본 지표 대시보드 연결·검증

## 분석 DB 설정과 검증 결과

- 코드의 분석 DB 설정은 `compose.vision.yml`과 `.env.local`이다. 서비스 이름은
  `vision-db`, DB와 사용자는 기본 설정에서 `vision`, 컨테이너 포트는 `5432`,
  호스트 전용 포트는 `127.0.0.1:55432`다. 실제 암호는 무시 대상인
  `.env.local`의 `VISION_DB_PASSWORD`에 있으며 문서·명령 출력에 넣지 않는다.
- Superset 6.1.0 image Compose의 앱은 `superset_app`, 워커는
  `superset_worker`다. 분석 DB는 별도 `superset-coco` Compose 프로젝트의
  `superset-coco_default` 네트워크에 있다. Superset 앱·워커를 그 네트워크에
  연결한 다음 Superset에서는 **`vision-db:5432`**를 사용한다.
  `127.0.0.1:55432`는 Ubuntu 호스트의 Python/psql용 주소다.
- `sql/views.sql`에서 `vision.v_overall_metrics`는 완료된 평가마다 전체
  이미지·GT·TP·FP·FN·IGNORE·Precision·Recall·F1 한 행을, `vision.v_class_metrics`는
  COCO 80개 클래스마다 TP·FP·FN·GT·IGNORE·Precision·Recall·F1 한 행을 낸다.
  뷰는 `status='complete'`인 평가만 보여준다.
- 활성 평가 ID는
  `eval_0309701563fb632ed5190f84429f9f45ac2d9e058a42eca49744082e1cba88a4`다.
  로컬 평가 파일의 전체 값은 이미지 20, 비 crowd GT 137, TP 69, FP 25, FN 68,
  IGNORE 15, Precision 0.7340425531914894, Recall 0.5036496350364964,
  F1 0.5974025974025974다. 클래스 80행의 TP/FP/FN 합은 69/25/68이고
  세 값 중 하나라도 0보다 큰 클래스는 39개다. SQL Lab의 전체 한 행과 클래스별 합계에서도 같은 값을 확인했다.

## 1. Ubuntu 호스트에서 DB와 컨테이너 경로 확인

프로젝트 루트에서 차례대로 실행한다. 아래 첫 스크립트는 파일 산출물과 실제
분석 DB의 전체·클래스·이미지 뷰를 **읽기 전용 트랜잭션**으로 대조한다.
성공 시 `artifacts/smoke/dashboard-source-verification.json`에 비밀번호 없이
결과를 기록한다.

```bash
# 저장소 루트에서 실행
bash vision-workbench/scripts/verify_dashboard_source.sh
bash vision-workbench/scripts/connect_superset_vision_network.sh
```

두 번째 스크립트는 기존 `superset_app`과 `superset_worker`를 분석 DB 네트워크에
연결하고 각 컨테이너에서 `vision-db:5432` TCP 연결을 확인한다. 이어 앱 안의
`psycopg2`로 활성 평가 뷰를 읽기 전용으로 조회해 로컬 전체 수치와 대조한다.
암호는 Docker 명령 인자가 아닌 표준 입력으로 전달한다. 이미 연결되어 있으면
재사용한다. Docker 권한 오류가 난 경우에는
**두 번째 명령만** 다음처럼 실행한다. sudo 암호는 터미널에만 입력한다.

```bash
sudo bash vision-workbench/scripts/connect_superset_vision_network.sh
```

컨테이너를 재생성했다면 네트워크 연결을 다시 확인한다. 이 명령들은 Superset
메타데이터 DB와 분석 DB의 볼륨을 지우거나 수정하지 않는다.

## 2. Superset에 분석 DB 등록

1. `http://127.0.0.1:8088`에 로그인한다. Windows VS Code Remote SSH라면
   **Ports** 패널에서 Ubuntu의 8088 포트를 전달하고 Windows 브라우저의
   전달된 로컬 주소를 연다.
   호스트에서는 `curl -i http://127.0.0.1:8088/health`로 HTTP 200을 다시
   확인할 수 있다.
2. **Settings → Data → Database Connections → + Database**에서 PostgreSQL을
   선택한다. 이미 `COCO Vision Analysis`가 있으면 새로 만들지 말고 설정과
   테스트 결과를 확인한다.
3. 이름 `COCO Vision Analysis`, Host `vision-db`, Port `5432`, Database `vision`,
   Username `vision`, Password는 로컬 `vision-workbench/.env.local`의
   `VISION_DB_PASSWORD` 값을 입력한다. 실제 `.env.local`에서 DB 이름/사용자를
   바꾼 경우에는 그 값을 따른다. 연결 URI 방식이면
   `postgresql://<user>:<password>@vision-db:5432/<database>` 형식이다.
4. **Test Connection** 성공을 확인한 뒤 저장한다. 실패하면 먼저 1절의
   컨테이너 TCP·드라이버 출력을 확인한다. 인증 실패는 `.env.local`과 실제
   `vision-db` 초기화 자격 증명이 같은지 확인한다. SQL Lab 권한이 보이지
   않으면 Superset 관리자 계정의 database/SQL Lab 권한을 확인한다.

## 3. SQL Lab에서 실제 뷰 조회

**SQL → SQL Lab**에서 `COCO Vision Analysis`를 선택하고
`sql/dashboard_source_queries.sql`의 세 SELECT를 한 번에 하나씩 실행한다.
그 파일의 `eval_id` 필터를 그대로 둔다. 첫 쿼리는 전체 한 행, 두 번째는
클래스 80행, 세 번째는 `class_rows=80, tp=69, fp=25, fn=68`을 반환해야 한다.
첫 행의 `image_count=20, gt_count=137, ignored_pred_count=15`와 위의
Precision/Recall/F1도 비교한다. 다른 평가가 DB에 있더라도 이 필터가
현재 20장 평가만 고른다. NULL인 클래스별 비율은 해당 분모가 0인 경우다.

## 4. 기본 대시보드 만들기

**Data → Datasets → + Dataset**에서 `COCO Vision Analysis`의 schema `vision`,
table `v_overall_metrics`를 등록한다. 같은 방식으로 `v_class_metrics`를
등록한다. 같은 이름의 데이터셋이 있으면 중복 등록하지 않는다.

1. `v_overall_metrics`를 Explore에서 열고 **Table** 차트를 고른다. Raw Records
   모드에서 `image_count, gt_count, tp, fp, fn, ignored_pred_count, precision,
   recall, f1`을 열로 선택한다. `eval_id = <위 활성 평가 ID>` 필터를 넣고
   Time Range는 **No filter**, Row limit은 1 이상으로 한다. Run 결과가 한 행인지
   확인해 `COCO 20 Overall Metrics`로 저장한다.
2. `v_class_metrics`를 Explore에서 열고 **Table** 차트를 고른다. Raw Records
   모드에서 `class_name, tp, fp, fn, gt_count, precision, recall, f1`을 열로
   선택한다. 동일한 `eval_id` 필터, Time Range **No filter**, Row limit 100
   이상을 설정한다. `fn` 내림차순으로 정렬하고 80행이 표시되는지 확인해
   `COCO 20 Class TP FP FN`으로 저장한다. 테이블에 페이지가 있으면 전체
   행 수 80을 확인한다.
3. 두 표와 아래 막대그래프를 새 대시보드 `COCO 20 Detection Overview`에 추가한다. 같은 이름의
   대시보드·차트가 이미 있으면 내용을 확인해 재사용한다. 저장 후 목록에서
   다시 열어 숫자와 필터가 유지되는지 확인한다.

클래스별 분포를 표시하려면 `v_class_metrics`에서 **Bar Chart**를 만든다.
X축 `class_name`, Metrics `SUM(tp)`, `SUM(fp)`, `SUM(fn)`, 동일한 `eval_id`
필터, Time Range **No filter**를 사용한다. 모든 클래스가 필요하면 Row limit을
100 이상으로 설정하고, 읽기 쉬운 상위 10개만 원하면 `SUM(fn)` 내림차순과
Row limit 10을 설정한다. 그래프의 `cup` FN 13, `person` TP 29/FP 3/FN 9
등은 SQL Lab의 클래스 쿼리와 맞아야 한다. `COCO 20 Class Errors`로 저장해
같은 대시보드에 추가한다. 상위 10개 그래프는 전체 80개 클래스 표를 대체하지 않는다.

## 검증 기록

| 항목 | 확인 결과 |
|---|---|
| 분석 DB | 파일과 뷰 검증에서 `status=verified` |
| Superset SQL Lab | 전체 1행, 클래스 80행, TP·FP·FN 합계 69·25·68 |
| 대시보드 | 전체 지표 표를 상단으로 옮겨 저장하고 목록에서 다시 열어 막대그래프와 상세 표를 함께 확인 |

대시보드 저장은 Superset UI에서 수행한다.

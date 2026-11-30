# COCO 객체 탐지 성능 분석

COCO val2017의 고정 표본 20장에 YOLO11n을 실행하고, 예측을 COCO 정답과 대조해 TP·FP·FN을 집계한다. PostgreSQL에 평가를 적재한 뒤 Superset 6.1.0의 기본 차트로 전체 지표와 클래스별 오류를 조회한다.

## 실행 순서

1. Superset 6.1.0을 실행한다. 팀 저장소의 Compose 파일을 기본으로 사용한다. 원본 프로젝트처럼 별도 `superset-src/`를 둔 구성도 지원한다.
2. [COCO 20장 실행 안내](docs/coco-20-run.md)에 따라 프로젝트 전용 추론 환경과 `vision-workbench/.env.local`을 준비한다.
3. 저장소 루트에서 다음 명령을 실행한다.

```bash
bash vision-workbench/scripts/run_smoke_host.sh all
```

이 명령은 데이터 준비, 추론, 평가, 분석 DB 시작 및 적재, DB 대조를 순서대로 수행한다. 추론과 평가까지만 실행하려면 `all`을 `data-only`로 바꾼다.

4. [Superset 지표 대시보드 안내](docs/superset-vision-dashboard.md)를 따라 SQL Lab 조회와 `COCO 20 Detection Overview`의 세 차트를 재현한다. `birth_names` 기본 실습은 [기본 예제 안내](docs/basic-example.md)를 참고한다.

## 20장 검증 결과

평가 confidence는 0.25이고 매칭 IoU는 0.50이다. 평가와 DB 검증 기록에서 전체 TP 69건, FP 25건, FN 68건, Precision 73.40%, Recall 50.36%, F1 59.74%를 확인했다. 클래스별 80행의 TP·FP·FN 합계는 전체 값과 일치했다. Superset에서 전체 지표 표, 클래스별 막대그래프, 클래스별 상세 표를 저장하고 대시보드를 다시 열어 세 차트를 확인했다.

## 테스트

저장소 루트에서 실행한다.

```bash
python3.10 -m venv vision-workbench/.venv
vision-workbench/.venv/bin/python -m pip install -r vision-workbench/requirements-test.lock.txt
vision-workbench/.venv/bin/python -m pytest vision-workbench/tests -q
```

데이터와 모델의 출처는 [외부 자료 및 패키지 기록](docs/third-party-notices.md)에 있다.

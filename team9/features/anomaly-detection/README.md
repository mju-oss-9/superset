# 차트 데이터 이상 탐지 및 알림

## 1. 프로젝트 소개

시계열 데이터에서 이상치를 탐지해 PostgreSQL에 저장하고, Apache Superset에서 시각화할 수 있도록 준비하는 Python 모듈이다.

탐지 결과는 PostgreSQL에 저장되며, Superset에서는 `latest_results` 뷰를 데이터셋으로 등록해 시각화한다. 대시보드 export 파일은 이 폴더에 포함되어 있지 않다.

## 2. 주요 기능

- 시계열 샘플 데이터 생성
- Robust Z-score 기반 이상치 탐지
- 급등 및 급락 이상치 구분
- PostgreSQL 데이터 저장
- Superset 데이터셋으로 쓸 최신 결과 뷰(`latest_results`) 제공

## 3. 프로젝트 구조

    anomaly-detection/
    ├── README.md
    ├── requirements.txt
    ├── schema.sql
    ├── config.example.yaml
    ├── requirements-dev.txt
    ├── .gitignore
    ├── tests/
    │   ├── conftest.py
    │   └── test_detection.py
    └── src/
        └── anomaly_workbench/
            ├── __init__.py
            ├── alert.py
            ├── data.py
            ├── database.py
            ├── detection.py
            ├── io.py
            └── pipeline.py

## 4. 이상치 탐지 방식

Robust Z-score를 이용하여 이상치를 탐지한다.

- 기준선: 이전 데이터의 이동 중앙값
- 변동성: MAD (Median Absolute Deviation)
- 임계값: 설정 파일에서 지정
- 탐지 방향: 급등(high), 급락(low), 양방향(both)

현재 값과 기준선의 차이를 MAD로 정규화하여 임계값 이상인 데이터를 이상치로 판단한다.

    점수 = 0.6745 × (현재 값 − 기준선) / MAD

- 결측값: window 안의 결측(NaN)은 빼고 계산한다. 유효한 점이 `min_points`보다 적으면 판정하지 않는다.
- MAD = 0: 이전 값의 절반 이상이 같으면 MAD가 0이 되어 점수를 계산할 수 없다. 이때 점수를 버리면 일정한 값 뒤의 급등을 놓치므로, 평균절대편차(MeanAD)로 대체한다(점수 = 0.7979 × 차이 / MeanAD). 이전 값이 모두 같아 MeanAD도 0이면 기준선과 다른 값은 확실한 이상치(점수 무한대, DB에는 score NULL)로, 같은 값은 0점으로 본다.
- 이상치가 아닌 데이터의 direction은 NULL이다. `direction: high`이면 급락은 이상치로 보지 않는다(low도 마찬가지).
- 설정 검증: `min_points`가 `window`보다 크거나 방향 값이 잘못되면 실행 전에 오류 메시지를 낸다.

## 5. 데이터베이스 구조

PostgreSQL을 사용하며 다음 네 개의 테이블과 한 개의 뷰를 이용한다.

| 테이블 | 설명 |
|---|---|
| series | 시계열 정보 |
| points | 원본 데이터 |
| detect_runs | 탐지 실행 기록 |
| results | 이상치 탐지 결과 (실행마다 run_id별로 쌓임) |
| latest_results (뷰) | 시리즈별 가장 최근 실행의 결과만 |

테이블과 뷰 생성은 schema.sql을 사용한다. 이미 테이블을 만들어 둔 경우에도 다시 실행하면 뷰만 추가된다.

## 6. 실행 환경 및 방법

### 6-1. 필요한 환경

- Python 3
- PostgreSQL
- NumPy
- Pandas
- psycopg2
- PyYAML

### 6-2. 패키지 설치

    pip install -r requirements.txt

### 6-3. 설정 파일 생성

    cp config.example.yaml config.yaml

config.yaml을 열어 본인의 PostgreSQL 접속 정보를 입력한다.

실제 config.yaml은 GitHub에 업로드하지 않는다.

### 6-4. 데이터베이스 테이블 생성

anomaly 데이터베이스를 먼저 생성한 후 실행한다.

    psql -U YOUR_DB_USER -d anomaly -f schema.sql

### 6-5. 프로그램 실행

anomaly-detection 디렉터리에서 실행한다.

    PYTHONPATH=src python -m anomaly_workbench.pipeline

설정 파일 경로를 직접 지정할 수도 있다(생략하면 `config.yaml`).

    PYTHONPATH=src python -m anomaly_workbench.pipeline path/to/config.yaml

실행하면 샘플 데이터 생성, 이상치 탐지, PostgreSQL 저장 과정이 순서대로 진행된다.

### 6-6. 테스트 실행

    pip install -r requirements-dev.txt
    python -m pytest tests

테스트는 DB 없이 탐지 로직만 확인한다(손계산 점수, MAD=0, 결측, 설정 검증, 방향 필터).

## 7. Superset에서 시각화

Superset에서 `latest_results` 뷰를 데이터셋으로 등록해 시각화한다. results 테이블을 그대로 쓰면 파이프라인을 다시 실행할 때마다 같은 날짜의 결과가 중복 집계되므로 뷰를 쓴다.

주요 시각화 항목:

- 시간에 따른 데이터 값 변화
- 이상치 데이터 목록
- 탐지된 데이터의 기준선 및 점수

## 8. 테스트 및 한계

샘플 데이터 120개를 생성하고 의도적으로 이상치를 삽입하여 탐지 결과를 확인할 수 있도록 구성했다.

탐지 결과는 설정한 임계값과 데이터 특성에 따라 달라질 수 있다.

샘플 데이터는 실행한 날을 마지막 날로 하는 합성 데이터다.

현재 자동 이메일 및 외부 알림 기능과 Superset 대시보드 export 파일은 포함되어 있지 않다. 탐지 결과는 Superset에 데이터셋으로 등록해 직접 차트를 만들어 확인한다.

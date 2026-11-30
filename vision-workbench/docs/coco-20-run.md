# COCO val2017 20장 실행 기록과 호스트 절차

## 실행 기록

- COCO val2017 annotation의 원본과 추출 파일 SHA-256을 대조했다. manifest 20장은 200장의 앞 20개 ID와 같고, 이미지 20개의 크기가 원본 annotation과 일치했다. 선택 표본에는 80개 카테고리와 annotation 138개(iscrowd 1개)가 있다.
- YOLO11n으로 20장 GPU 추론을 완료했다. 격리 환경은 Python 3.10.20, NumPy 2.2.6, torch 2.4.1, torchvision 0.19.1+cu121, Ultralytics 8.4.175, psycopg 3.3.6으로 구성했다.
- 별도 PostgreSQL에 평가를 적재한 후 전체 지표와 클래스별 합계를 파일 결과와 대조했다.

## NumPy 버전 차이로 발생한 manifest 오류

호스트의 `run_smoke_host.sh all`은 `.venv-inference`를 사용한다. 기존 manifest는
테스트 `.venv`의 NumPy 1.26.4로 작성됐고, 추론 환경에는 NumPy 2.2.6이 있다.
기존과 새 계산 결과를 별도 파일에 기록해 비교했다.
20장과 200장 모두 `image_ids`, `seed=42`, `split`, annotation SHA-256,
경로로 가리킨 annotation 내용은 같았다. 달랐던 필드는 `numpy_version`과
이를 포함해 계산한 `dataset_id`뿐이다. 20장 ID는 기존
`dataset_09c8c7cb1aaf365e49861c41f3dd21f4de911b043bec78d17b23780af7`,
새 계산은 `dataset_a8c0c6e579ee5e68a2695e1996bd844a8ad2f0b16cf3e7808843034cc9f05a9d`였다.

`data.py`는 기존 manifest의 자체 `dataset_id`를 재계산해 검증하고,
annotation hash·seed·선택 ID·나머지 필드가 새 계산과 일치할 때만 기존 파일을
재사용하도록 수정했다. NumPy 버전 외 차이는 계속 오류로 처리한다. 실제
`.venv-inference`에서 `prepare_data.py`를 다시 실행해 `status=complete`,
`missing=[]` 및 기존 20장 manifest SHA-256 유지(`f4e939ec168fba0b259510962c30843bcafed1ca2d612b3a14600fd3fa8d233f`)를
확인했다. 전체 `run_smoke_host.sh all`도 데이터 준비 단계를 통과했으나 이 Codex
세션에서는 YOLO11n 가중치의 GitHub 다운로드가 네트워크 제한으로 실패했다.

패키지가 이미 설치된 호스트에서는 재설치 없이 아래 명령으로 이어간다.

```bash
# 저장소 루트에서 실행
bash vision-workbench/scripts/run_smoke_host.sh all
```

## 20장 평가에서 확인한 경계 박스

호스트 추론 캐시(`experiment_05bbff4bb0a84bc787e438a7e3d39ea1e4b64c7c0f492c476c47ad12f2d8e9d0`)
의 `image_id=8844`(`000000008844.jpg`, 640×426)에서 `prediction_id=212`의
원본 xyxy는 `[140.25491333007812, 426.0, 508.9309997558594, 426.0]`이다.
높이가 0이므로 `bbox has non-positive area`가 맞다. confidence는
`0.004051223397254944`로 평가 임계값 0.25보다 낮다. 관련 annotation ID는 없다.
선택된 원본 COCO 정답 annotation 138개를 모두 같은 좌표 검증기로 검사한 결과
잘못된 정답 박스는 0개였고, subset의 annotation은 원본과 일치했다. 따라서 이 건은
COCO 원본 오류가 아니라 저장된 모델 예측의 퇴화 박스다. 모델 내부 어느 단계에서
높이가 0이 됐는지는 저장된 최종 좌표만으로 확정할 수 없다.

기존 평가 `eval_e3feedd095c39ec25e69b9cee490d33f1ae7fee1aad8f50cfaf394f51a7dd59c`
와 예측 캐시는 보존했다. 코드에서 **임계값 미만**의 잘못된 예측만 별도
`excluded_invalid`에 원본 좌표·이유를 기록하고 `valid=false`로 남긴다.
임계값 이상이거나 정답 박스가 잘못되면 기존처럼 평가·DB 적재를 막는다.
DB 적재 시 이 1건은 `valid=false`, 박스 SQL `NULL`로 보존하고 viewer payload에서는
그리지 않도록 제외한다. 적재 검증은 무효 행 수를 파일 결과와 비교한다.

기존 추론 캐시로 새 평가 ID
`eval_0309701563fb632ed5190f84429f9f45ac2d9e058a42eca49744082e1cba88a4`를
실제로 생성해 `status=complete`, 평가 대상 `invalid_count=0`,
`excluded_invalid_count=1`을 확인했다. TP=69, FP=25, FN=68,
precision=0.7340425531914894, recall=0.5036496350364964,
F1=0.5974025974025974는 이전 평가와 같다. 이 예측의 confidence가 임계값보다 낮아
TP·FP·FN 어느 쪽에도 영향을 주지 않았다. 파일 산출물 검증을 통과했다.
이후 호스트의 PostgreSQL 적재와 뷰 검증에서 같은 합계가 나왔다.

## 추론 환경 준비

새 체크아웃에서는 저장소 루트에서 프로젝트 전용 가상환경을 만들고 의존성을 설치한다.
PyTorch 2.4.1과 torchvision 0.19.1의 CUDA 12.1 wheel 조합은
[PyTorch 공식 이전 버전 표](https://docs.pytorch.org/get-started/previous-versions/)에 있다.
YOLO11n 모델명과 로딩 방식은 [Ultralytics YOLO11 문서](https://docs.ultralytics.com/models/yolo11/)에 있다.
호스트의 GPU가 CUDA 사용 가능 상태인지 확인한 뒤 진행한다.

```bash
# 저장소 루트에서 실행
nvidia-smi -L
python3.10 -m venv vision-workbench/.venv-inference
vision-workbench/.venv-inference/bin/python -m pip install \
  torch==2.4.1 torchvision==0.19.1 \
  --index-url https://download.pytorch.org/whl/cu121
vision-workbench/.venv-inference/bin/python -m pip install \
  ultralytics pycocotools SQLAlchemy 'psycopg[binary]' PyYAML
vision-workbench/.venv-inference/bin/python -m pip check
vision-workbench/.venv-inference/bin/python -c \
  'import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available())'
cp -n vision-workbench/.env.example vision-workbench/.env.local
chmod 600 vision-workbench/.env.local
# .env.local을 열어 VISION_DB_PASSWORD를 분석 DB용 암호로 설정한 뒤 실행한다.
bash vision-workbench/scripts/run_smoke_host.sh all
```

`run_smoke_host.sh`는 기존 파일을 무작정 덮어쓰지 않고 다음 순서로 실행한다.

1. `preflight.py` 결과를 `artifacts/smoke/preflight.json`에 기록한다.
2. 공식 annotation에서 고정 seed의 20장·200장 manifest를 만들고 선택 20장만 받는다.
   원본 archive·이미지의 URL과 치수를 검증하며 누락 시 완료로 처리하지 않는다.
3. `yolo11n.pt`를 `models/`에 확보해 20장 추론을 실행한다. `Inference device`를 출력하고
   가중치·이미지 SHA, 패키지 버전, 클래스 매핑을 실험 metadata에 기록한다.
4. confidence 0.25, matching IoU 0.50으로 TP·FP·FN을 평가한다.
5. 기존 Superset Compose와 다른 `superset-coco` 프로젝트에서 `vision-db`만 추가로
   시작한다. 볼륨 삭제·`down -v`·prune을 실행하지 않는다.
6. `.env.local`에서 만든 DB 접속 URL을 화면에 출력하지 않고 평가 1건을 적재한다.
   같은 적재를 한 번 더 실행해 결과가 같은지 대조하고, 파일·DB·view 수치를 재검증한다.

데이터·평가까지만 먼저 진단하려면 `bash vision-workbench/scripts/run_smoke_host.sh data-only`를
사용한다. 이 모드는 분석 DB를 시작하거나 적재하지 않는다. Docker 권한 오류가 날 경우
`sudo bash vision-workbench/scripts/compose.sh image up -d --wait --wait-timeout 120 vision-db`를
일반 터미널에서 별도로 실행한 뒤
`VISION_SKIP_DB_START=1 bash vision-workbench/scripts/run_smoke_host.sh all`을 일반 사용자로
실행한다. `run_smoke_host.sh` 전체를 sudo로 실행하면 파일 소유권이 달라질 수 있으므로
사용하지 않는다.

## 완료 판정에 필요한 실제 결과

| 항목 | 완료 조건 | 이 세션 결과 |
|---|---|---|
| 원본 데이터 | annotation hash, 20장 manifest와 20개 이미지, `missing=[]` | 완료. annotation SHA-256 `e8c7f7908f1d7278341fae127d0da654f102f11bd7b21d8aeefa635b8c810b6f`, manifest `f4e939ec168fba0b259510962c30843bcafed1ca2d612b3a14600fd3fa8d233f`, subset `987260564fe9eb1c9979de1bbf8d67042185f12e1388a6c80522ddf3490793f8` |
| 추론 | 20개 이미지의 예측 캐시, 실제 device와 모델 SHA, 80개 클래스 매핑 | 완료. 호스트 metadata에 CUDA 사용 기록. 모델 SHA-256 `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1`, 예측 캐시 20행 |
| 평가 | 20개 이미지 결과, TP·FP·FN 및 Precision·Recall·F1, 정합성 검사 | 완료. TP 69, FP 25, FN 68, 제외 invalid 1, 평가 대상 invalid 0. `artifact_bundle()` 통과 |
| 분석 DB | `vision-db` 정상 상태, 최초·반복 적재 결과 동일, `verify_pipeline.py` 통과 | 호스트 적재 성공. 뷰 검증에서 `status=verified`, 전체 및 클래스별 합계 일치. [Superset 연결·대시보드 안내](superset-vision-dashboard.md) 참조 |

호스트 재실행 후에는 `vision-workbench/artifacts/smoke/preflight.json`,
`preparation.json`, `active-experiment.json`, `active-eval.json`과 스크립트의
DB 적재·검증 출력을 확인한다. 실제 추론 환경의 `requirements.lock.txt`는 생성돼 있다.

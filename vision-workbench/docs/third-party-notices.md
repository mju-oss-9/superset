# 외부 자료 및 패키지 기록

- [Apache Superset 6.1.0](https://github.com/apache/superset/tree/6.1.0)의 Compose 실행 구성을 사용했다. Superset의 라이선스와 고지는 저장소 루트의 LICENSE와 NOTICE에 있다.
- [COCO](https://cocodataset.org/#download)의 val2017 데이터로 평가했다. 준비 스크립트는 원본의 `licenses`, 이미지별 `license`와 `coco_url`을 보존한다.
- [Ultralytics YOLO11](https://docs.ultralytics.com/models/yolo11/)의 `yolo11n.pt`를 사용했다. 가중치의 SHA-256과 실행 환경은 [COCO 20장 실행 기록](coco-20-run.md)에 있다.
- 테스트 버전은 [requirements-test.lock.txt](../requirements-test.lock.txt), 실제 추론 환경의 패키지 버전은 [requirements.lock.txt](../requirements.lock.txt)에 기록했다.

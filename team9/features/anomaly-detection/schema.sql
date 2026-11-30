
-- 시리즈 정보
CREATE TABLE IF NOT EXISTS series (
    series_id VARCHAR(100) PRIMARY KEY,
    series_name VARCHAR(200),
    metric_name VARCHAR(100)
);

-- 원본 데이터
CREATE TABLE IF NOT EXISTS points (
    series_id VARCHAR(100) REFERENCES series(series_id),
    ts TIMESTAMP NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (series_id, ts)
);

-- 이상치 탐지 실행 기록
CREATE TABLE IF NOT EXISTS detect_runs (
    run_id BIGSERIAL PRIMARY KEY,
    series_id VARCHAR(100) REFERENCES series(series_id),
    method VARCHAR(50),
    window_size INTEGER,
    threshold DOUBLE PRECISION,
    direction VARCHAR(20),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 이상치 탐지 결과
CREATE TABLE IF NOT EXISTS results (
    result_id BIGSERIAL PRIMARY KEY,
    run_id BIGINT REFERENCES detect_runs(run_id),
    ts TIMESTAMP NOT NULL,
    value DOUBLE PRECISION,
    baseline DOUBLE PRECISION,
    score DOUBLE PRECISION,
    is_anomaly BOOLEAN,
    direction VARCHAR(20),
    reason TEXT
);

-- 최신 탐지 결과 (Superset 데이터셋용)
-- results에는 실행(run_id)마다 결과가 쌓이므로, 시리즈별 가장 최근 실행의 결과만 보여 준다.
CREATE OR REPLACE VIEW latest_results AS
SELECT
    r.result_id,
    r.run_id,
    d.series_id,
    r.ts,
    r.value,
    r.baseline,
    r.score,
    r.is_anomaly,
    r.direction,
    r.reason,
    d.created_at AS run_created_at
FROM results r
JOIN detect_runs d ON d.run_id = r.run_id
WHERE r.run_id = (
    SELECT MAX(d2.run_id)
    FROM detect_runs d2
    WHERE d2.series_id = d.series_id
);

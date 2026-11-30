import math

import numpy as np
import pandas as pd
import pytest

from anomaly_workbench.data import generate_sample
from anomaly_workbench.detection import detect


def make_df(values):
    return pd.DataFrame({
        "ts": pd.date_range("2026-01-01", periods=len(values), freq="D"),
        "value": values,
    })


def make_config(window=5, threshold=3.5, direction="both", min_points=5):
    return {
        "detect": {
            "method": "robust_zscore",
            "window": window,
            "threshold": threshold,
            "direction": direction,
            "min_points": min_points,
        }
    }


def test_robust_zscore_matches_hand_calculation():
    # 이전 값 [10, 12, 11, 13, 12]: 중앙값 12, |편차| [2, 0, 1, 1, 0] -> MAD 1
    # 점수 = 0.6745 * (50 - 12) / 1 = 25.631
    result = detect(make_df([10, 12, 11, 13, 12, 50]), make_config())
    last = result.iloc[-1]

    assert last["baseline"] == pytest.approx(12)
    assert last["mad"] == pytest.approx(1)
    assert last["score"] == pytest.approx(25.631, abs=1e-3)
    assert bool(last["is_anomaly"]) is True
    assert last["anomaly_direction"] == "high"


def test_non_anomaly_direction_is_none():
    result = detect(make_df([10, 12, 11, 13, 12, 50]), make_config())

    normal = result[~result["is_anomaly"]]
    assert len(normal) == 5
    assert all(d is None for d in normal["anomaly_direction"])


def test_sample_data_has_no_nan_direction():
    config = {
        "series": {"id": "s", "name": "S", "metric": "m", "days": 120, "seed": 42},
        **make_config(window=14, min_points=7),
    }
    result = detect(generate_sample(config), config)

    for is_anomaly, direction in zip(
        result["is_anomaly"], result["anomaly_direction"]
    ):
        if is_anomaly:
            assert direction in ("high", "low")
        else:
            assert direction is None
    assert result["is_anomaly"].sum() > 0


def test_spike_after_constant_values_is_detected():
    # 이전 값이 모두 같아 MAD와 평균절대편차가 모두 0인 경우
    result = detect(make_df([100] * 10 + [1000]), make_config(window=10))
    last = result.iloc[-1]

    assert math.isinf(last["score"]) and last["score"] > 0
    assert bool(last["is_anomaly"]) is True
    assert last["anomaly_direction"] == "high"
    # 같은 값이 이어지는 구간은 이상치가 아니다
    assert not result["is_anomaly"].iloc[:-1].any()


def test_spike_when_mad_zero_uses_mean_absolute_deviation():
    # 값의 절반 이상이 같아 MAD=0이지만 평균절대편차는 0이 아닌 경우
    values = [100] * 8 + [101, 99] + [1000]
    result = detect(make_df(values), make_config(window=10))
    last = result.iloc[-1]

    assert last["mad"] == 0
    # 평균절대편차 = 2 / 10 = 0.2, 점수 = 0.7979 * 900 / 0.2
    assert last["score"] == pytest.approx(0.7979 * 900 / 0.2)
    assert bool(last["is_anomaly"]) is True


def test_missing_values_in_window_are_ignored():
    values = [10, 12, np.nan, 11, 13, 12, 50]
    result = detect(make_df(values), make_config(window=6, min_points=5))
    last = result.iloc[-1]

    assert last["baseline"] == pytest.approx(12)
    assert last["score"] == pytest.approx(25.631, abs=1e-3)
    assert bool(last["is_anomaly"]) is True


def test_too_few_valid_points_are_not_judged():
    values = [10, np.nan, np.nan, 11, 13, 50]
    result = detect(make_df(values), make_config(window=5, min_points=4))
    last = result.iloc[-1]

    assert np.isnan(last["score"])
    assert bool(last["is_anomaly"]) is False
    assert last["anomaly_direction"] is None


def test_min_points_greater_than_window_raises_clear_error():
    with pytest.raises(ValueError, match="min_points"):
        detect(make_df([1, 2, 3]), make_config(window=3, min_points=5))


def test_invalid_direction_raises_error():
    with pytest.raises(ValueError, match="탐지 방향"):
        detect(make_df([1, 2, 3]), make_config(direction="up"))


def test_direction_high_ignores_drops():
    values = [10, 12, 11, 13, 12, -30]
    result = detect(make_df(values), make_config(direction="high"))
    last = result.iloc[-1]

    assert last["score"] <= -3.5
    assert bool(last["is_anomaly"]) is False
    assert last["anomaly_direction"] is None


def test_direction_low_ignores_spikes():
    result = detect(make_df([10, 12, 11, 13, 12, 50]), make_config(direction="low"))

    assert not result["is_anomaly"].any()
    assert all(d is None for d in result["anomaly_direction"])

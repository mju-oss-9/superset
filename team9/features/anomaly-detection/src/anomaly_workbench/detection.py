
import numpy as np
import pandas as pd


VALID_DIRECTIONS = ("both", "high", "low")

# MAD를 표준편차 척도로 맞추는 상수 (0.6745 ~= 1 / 1.4826)
MAD_CONSTANT = 0.6745

# 평균절대편차(MeanAD)를 표준편차 척도로 맞추는 상수 (~= sqrt(2 / pi))
MEANAD_CONSTANT = 0.7979


def validate_detect_config(detect_config):
    """
    탐지 설정값을 검증하고 (window, threshold, direction, min_points)를 반환한다.
    """

    window = detect_config["window"]
    threshold = detect_config["threshold"]
    direction = detect_config["direction"]
    min_points = detect_config["min_points"]

    if isinstance(window, bool) or not isinstance(window, int) or window < 1:
        raise ValueError(f"window는 1 이상의 정수여야 합니다: {window}")

    if (
        isinstance(min_points, bool)
        or not isinstance(min_points, int)
        or min_points < 1
    ):
        raise ValueError(
            f"min_points는 1 이상의 정수여야 합니다: {min_points}"
        )

    if min_points > window:
        raise ValueError(
            f"min_points({min_points})는 window({window})보다 클 수 없습니다. "
            "window 안의 점 수보다 많은 점을 요구하면 탐지가 불가능합니다."
        )

    if not isinstance(threshold, (int, float)) or threshold <= 0:
        raise ValueError(f"threshold는 0보다 커야 합니다: {threshold}")

    if direction not in VALID_DIRECTIONS:
        raise ValueError(
            f"잘못된 탐지 방향입니다: {direction} "
            f"(가능한 값: {', '.join(VALID_DIRECTIONS)})"
        )

    return window, threshold, direction, min_points


def robust_score(value, history, min_points):
    """
    이전 값(history)을 기준으로 현재 값의 Robust Z-score를 계산한다.

    반환값: (baseline, mad, score). 판정할 수 없으면 score는 NaN.

    - 결측(NaN)은 빼고 계산한다. 유효한 점이 min_points보다 적으면 판정하지 않는다.
    - MAD가 0이면(이전 값의 절반 이상이 같으면) 평균절대편차(MeanAD)로 대체한다.
      MAD=0이라고 점수를 버리면 일정한 값 뒤의 급등을 놓치기 때문이다.
    - MeanAD도 0이면(이전 값이 모두 같으면) 기준선과 다른 값은 무한대 점수
      (확실한 이상치)로, 같은 값은 0점으로 본다.
    """

    history = np.asarray(history, dtype=float)
    valid = history[~np.isnan(history)]

    if len(valid) < min_points or np.isnan(value):
        return np.nan, np.nan, np.nan

    baseline = float(np.median(valid))
    deviation = value - baseline
    mad = float(np.median(np.abs(valid - baseline)))

    if mad > 0:
        return baseline, mad, MAD_CONSTANT * deviation / mad

    mean_ad = float(np.mean(np.abs(valid - baseline)))

    if mean_ad > 0:
        return baseline, mad, MEANAD_CONSTANT * deviation / mean_ad

    if deviation == 0:
        return baseline, mad, 0.0

    return baseline, mad, float(np.sign(deviation) * np.inf)


def detect(df, config):
    """
    Robust Z-score를 이용해 이상치를 탐지한다.

    각 시점의 기준선은 직전 window개 값(현재 값 제외)의 중앙값이다.
    """

    window, threshold, direction, min_points = validate_detect_config(
        config["detect"]
    )

    result = df.copy()
    values = result["value"].to_numpy(dtype=float)

    baselines = np.full(len(values), np.nan)
    mads = np.full(len(values), np.nan)
    scores = np.full(len(values), np.nan)

    for i in range(len(values)):
        history = values[max(0, i - window):i]
        baselines[i], mads[i], scores[i] = robust_score(
            values[i], history, min_points
        )

    result["baseline"] = baselines
    result["mad"] = mads
    result["score"] = scores

    # 이상치 판정 (NaN 점수는 비교 결과가 False라 판정하지 않음)
    is_high = scores >= threshold
    is_low = scores <= -threshold

    if direction == "both":
        is_anomaly = is_high | is_low
    elif direction == "high":
        is_anomaly = is_high
    else:
        is_anomaly = is_low

    result["is_anomaly"] = is_anomaly

    # 급등 / 급락 구분: 이상치가 아니면 None (DB에는 NULL로 저장)
    labels = np.full(len(values), None, dtype=object)
    labels[is_anomaly & is_high] = "high"
    labels[is_anomaly & is_low] = "low"
    result["anomaly_direction"] = pd.Series(
        labels, index=result.index, dtype=object
    )

    return result

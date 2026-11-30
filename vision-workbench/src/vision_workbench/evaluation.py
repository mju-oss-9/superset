# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.

"""Project evaluation rules; this is not the official COCO AP evaluator."""

from collections import Counter
import math

from .geometry import clip_box, crowd_ioa, iou, xywh_to_xyxy


def metrics(tp, fp, fn):
    def ratio(n, d):
        return n / d if d else None
    return {"precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
            "f1": ratio(2 * tp, 2 * tp + fp + fn)}


def unique_ids(rows, key):
    values = [r[key] for r in rows]
    if any(type(v) is not int or v < 0 for v in values):
        raise ValueError("{} must be nonnegative integer".format(key))
    if len(set(values)) != len(values):
        raise ValueError("duplicate {}".format(key))


def evaluate_image(image, ground_truth, predictions, categories,
                   confidence=0.25, matching_iou=0.50):
    if not (0 <= confidence <= 1 and 0 < matching_iou <= 1):
        raise ValueError("invalid evaluation threshold")
    unique_ids(ground_truth, "id")
    unique_ids(predictions, "prediction_id")
    labels = {c["id"]: c["name"] for c in categories}
    if len(labels) != len(categories):
        raise ValueError("duplicate category ID")
    # Even an empty image must have valid dimensions.
    clip_box((0, 0, image["width"], image["height"]), image["width"], image["height"])
    invalid, excluded_invalid, gt, pred = [], [], [], []
    for kind, rows in (("ground_truth", ground_truth), ("prediction", predictions)):
        for raw in rows:
            if raw["image_id"] != image["id"] or raw["category_id"] not in labels:
                raise ValueError("image/category reference mismatch")
            key = "id" if kind == "ground_truth" else "prediction_id"
            row = dict(raw, class_name=labels[raw["category_id"]])
            try:
                if kind == "ground_truth":
                    if raw.get("iscrowd", 0) not in (0, 1):
                        raise ValueError("iscrowd must be 0 or 1")
                    box = xywh_to_xyxy(raw["bbox"])
                    row["annotation_id"] = raw["id"]
                else:
                    score = raw["confidence"]
                    if isinstance(score, bool) or not math.isfinite(score) or not 0 <= score <= 1:
                        raise ValueError("invalid confidence")
                    box = raw["bbox_xyxy"]
                row["bbox_xyxy"] = list(clip_box(box, image["width"], image["height"]))
            except (ValueError, TypeError) as exc:
                issue = {"kind": kind, "id": raw[key], "reason": str(exc)}
                score = raw.get("confidence") if kind == "prediction" else None
                if (kind == "prediction" and isinstance(score, (int, float))
                        and not isinstance(score, bool) and math.isfinite(score)
                        and 0 <= score < confidence):
                    # The raw model output remains traceable, but cannot enter this evaluation.
                    row.update(bbox_xyxy=None, raw_bbox_xyxy=raw["bbox_xyxy"],
                               valid=False, invalid_reason=str(exc))
                    pred.append(row)
                    excluded_invalid.append(dict(issue, confidence=score,
                                                 raw_bbox_xyxy=raw["bbox_xyxy"]))
                else:
                    invalid.append(issue)
                continue
            row["valid"] = True
            (gt if kind == "ground_truth" else pred).append(row)
    regular = [g for g in gt if not g.get("iscrowd", 0)]
    crowd = [g for g in gt if g.get("iscrowd", 0)]
    kept = sorted((p for p in pred if p["valid"] and p["confidence"] >= confidence),
                  key=lambda p: (-p["confidence"], p["prediction_id"]))
    events, used = [], set()

    def event(status, category, annotation=None, prediction=None, overlap=None, ioa=None):
        events.append({"event_id": len(events), "status": status, "category_id": category,
                       "annotation_id": annotation, "prediction_id": prediction,
                       "matched_iou": overlap, "crowd_ioa": ioa})

    for p in kept:
        candidates = [(iou(p["bbox_xyxy"], g["bbox_xyxy"]), g["id"], g)
                      for g in regular if g["id"] not in used and g["category_id"] == p["category_id"]]
        candidates.sort(key=lambda item: (-item[0], item[1]))
        if candidates and candidates[0][0] >= matching_iou:
            overlap, annotation, _ = candidates[0]
            used.add(annotation)
            event("TP", p["category_id"], annotation, p["prediction_id"], overlap)
            continue
        ignores = [(crowd_ioa(p["bbox_xyxy"], g["bbox_xyxy"]), g["id"])
                   for g in crowd if g["category_id"] == p["category_id"]]
        ignores.sort(key=lambda item: (-item[0], item[1]))
        # Fixed crowd threshold is part of algorithm v1, independent of matching IoU.
        if ignores and ignores[0][0] >= 0.50:
            event("IGNORE", p["category_id"], ignores[0][1], p["prediction_id"], ioa=ignores[0][0])
        else:
            event("FP", p["category_id"], prediction=p["prediction_id"])
    for g in sorted(regular, key=lambda row: row["id"]):
        if g["id"] not in used:
            event("FN", g["category_id"], annotation=g["id"])
    counts = Counter(e["status"] for e in events)
    summary = {"image_id": image["id"], "gt_count": len(regular), "kept_pred_count": len(kept),
               "tp": counts["TP"], "fp": counts["FP"], "fn": counts["FN"],
               "ignored_pred_count": counts["IGNORE"], "invalid_count": len(invalid),
               "excluded_invalid_count": len(excluded_invalid)}
    check_summary(summary)
    return {"summary": summary, "ground_truth": gt, "predictions": pred,
            "events": events, "invalid": invalid, "excluded_invalid": excluded_invalid}


def check_summary(summary):
    if summary["tp"] + summary["fn"] != summary["gt_count"]:
        raise ValueError("TP + FN != valid non-crowd GT")
    if summary["tp"] + summary["fp"] + summary["ignored_pred_count"] != summary["kept_pred_count"]:
        raise ValueError("TP + FP + IGNORE != kept predictions")


def aggregate(results, categories):
    keys = ("gt_count", "kept_pred_count", "tp", "fp", "fn", "ignored_pred_count",
            "invalid_count", "excluded_invalid_count")
    overall = {k: sum(r["summary"][k] for r in results) for k in keys}
    overall["image_count"] = len(results)
    overall.update(metrics(overall["tp"], overall["fp"], overall["fn"]))
    classes = []
    for category in sorted(categories, key=lambda c: c["id"]):
        counts = Counter(e["status"] for r in results for e in r["events"]
                         if e["category_id"] == category["id"])
        row = {"category_id": category["id"], "class_name": category["name"],
               "tp": counts["TP"], "fp": counts["FP"], "fn": counts["FN"],
               "gt_count": counts["TP"] + counts["FN"], "ignored_pred_count": counts["IGNORE"]}
        row.update(metrics(row["tp"], row["fp"], row["fn"]))
        classes.append(row)
    for key in ("tp", "fp", "fn", "gt_count", "ignored_pred_count"):
        if sum(c[key] for c in classes) != overall[key]:
            raise ValueError("class/overall total mismatch: " + key)
    return {"overall": overall, "classes": classes}

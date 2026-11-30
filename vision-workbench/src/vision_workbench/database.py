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

"""Validate file artifacts, then load one complete evaluation into PostgreSQL."""

from collections import Counter
import os
from pathlib import Path

from . import ALGORITHM_VERSION, SCHEMA_VERSION
from .data import prepared_inputs
from .evaluation import aggregate, check_summary, unique_ids
from .geometry import clip_box
from .io import identity, read_json, read_jsonl, sha256
from .pipeline import experiment_inputs


SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def artifact_bundle(config):
    manifest, preparation, subset = prepared_inputs(config)
    experiment, raw_predictions = experiment_inputs(config, manifest, preparation, subset)
    eval_id = read_json(config["output_dir"] / "active-eval.json")["eval_id"]
    expected_eval_id = identity(
        "eval", {"experiment_id": experiment["experiment_id"],
                 "algorithm_version": ALGORITHM_VERSION,
                 "confidence_threshold": config["evaluation"]["confidence"],
                 "matching_iou": config["evaluation"]["matching_iou"]})
    if eval_id != expected_eval_id:
        raise ValueError("active evaluation does not match configured threshold/experiment")
    directory = config["output_dir"] / "evaluations" / eval_id
    metadata = read_json(directory / "metadata.json")
    summary = read_json(directory / "summary.json")
    if metadata["status"] != "complete":
        raise ValueError("evaluation contains invalid boxes or is not complete")
    if (metadata["schema_version"] != SCHEMA_VERSION or metadata["eval_id"] != eval_id
            or metadata["dataset_id"] != manifest["dataset_id"]
            or metadata["experiment_id"] != experiment["experiment_id"]
            or metadata["expected_image_count"] != config["count"]
            or metadata["excluded_invalid_count"] != summary["overall"]["excluded_invalid_count"]
            or metadata["results_sha256"] != sha256(directory / "results.jsonl")
            or metadata["summary_sha256"] != sha256(directory / "summary.json")):
        raise ValueError("evaluation metadata/checksum mismatch")
    results = read_jsonl(directory / "results.jsonl")
    if (len(results) != config["count"] or [r["image_id"] for r in results] != manifest["image_ids"]
            or summary != aggregate(results, subset["categories"])):
        raise ValueError("evaluation coverage or aggregate mismatch")
    categories = {c["id"] for c in subset["categories"]}
    raw_by_image = {r["image_id"]: r["predictions"] for r in raw_predictions}
    annotations = subset["annotations"]
    unique_ids(annotations, "id")
    for image, result in zip(subset["images"], results):
        image_id = image["id"]
        if (result["schema_version"] != SCHEMA_VERSION or result["eval_id"] != eval_id
                or result["experiment_id"] != experiment["experiment_id"]
                or result["expected_image_count"] != config["count"]
                or result["width"] != image["width"] or result["height"] != image["height"]
                or result["image_path"] != "/coco/val2017/" + image["file_name"]
                or result["invalid"]):
            raise ValueError("invalid result row or image metadata")
        check_summary(result["summary"])
        if result["summary"]["image_id"] != image_id:
            raise ValueError("summary image ID mismatch")
        gt_for_image = [a for a in annotations if a["image_id"] == image_id]
        valid_gt = {g["annotation_id"]: g for g in result["ground_truth"]}
        if set(valid_gt) != {a["id"] for a in gt_for_image}:
            raise ValueError("ground truth missing from evaluation")
        raw = raw_by_image[image_id]
        unique_ids(raw, "prediction_id")
        valid_pred = {p["prediction_id"]: p for p in result["predictions"]}
        excluded = {issue["id"]: issue for issue in result["excluded_invalid"]}
        if (len(valid_pred) != len(result["predictions"])
                or len(excluded) != len(result["excluded_invalid"])
                or len(excluded) != result["summary"]["excluded_invalid_count"]
                or set(valid_pred) != {p["prediction_id"] for p in raw}):
            raise ValueError("prediction missing from evaluation")
        counts = Counter(e["status"] for e in result["events"])
        if (counts["TP"] != result["summary"]["tp"] or counts["FP"] != result["summary"]["fp"]
                or counts["FN"] != result["summary"]["fn"]
                or counts["IGNORE"] != result["summary"]["ignored_pred_count"]):
            raise ValueError("event and image summary counts differ")
        if (set(e["event_id"] for e in result["events"]) != set(range(len(result["events"])))
                or any(e["category_id"] not in categories for e in result["events"])):
            raise ValueError("invalid event IDs/categories")
        for event in result["events"]:
            if event["annotation_id"] is not None and event["annotation_id"] not in valid_gt:
                raise ValueError("event references missing GT")
            if event["prediction_id"] is not None and event["prediction_id"] not in valid_pred:
                raise ValueError("event references missing prediction")
            if event["prediction_id"] is not None:
                linked = valid_pred[event["prediction_id"]]
                if not linked["valid"] or linked["confidence"] < config["evaluation"]["confidence"]:
                    raise ValueError("event references invalid or below-threshold prediction")
        for prediction in raw:
            if prediction["category_id"] not in categories:
                raise ValueError("prediction references unknown category")
            evaluated = valid_pred[prediction["prediction_id"]]
            if (evaluated["confidence"] != prediction["confidence"]
                    or evaluated["category_id"] != prediction["category_id"]):
                raise ValueError("evaluated prediction differs from raw cache")
            try:
                box = list(clip_box(prediction["bbox_xyxy"], image["width"], image["height"]))
            except (ValueError, TypeError) as exc:
                issue = excluded.get(prediction["prediction_id"])
                if (prediction["confidence"] >= config["evaluation"]["confidence"]
                        or evaluated["valid"] or evaluated["bbox_xyxy"] is not None
                        or evaluated.get("raw_bbox_xyxy") != prediction["bbox_xyxy"]
                        or evaluated.get("invalid_reason") != str(exc)
                        or issue != {"kind": "prediction", "id": prediction["prediction_id"],
                                     "reason": str(exc), "confidence": prediction["confidence"],
                                     "raw_bbox_xyxy": prediction["bbox_xyxy"]}):
                    raise ValueError("invalid prediction was not safely excluded")
            else:
                if (not evaluated["valid"] or evaluated["bbox_xyxy"] != box
                        or prediction["prediction_id"] in excluded):
                    raise ValueError("valid prediction or exclusion mismatch")
    return {"manifest": manifest, "preparation": preparation, "subset": subset,
            "experiment": experiment, "raw_predictions": raw_predictions,
            "evaluation": metadata, "results": results, "summary": summary}


def _connection():
    url = os.environ.get("VISION_DATABASE_URL")
    if not url:
        raise ValueError("VISION_DATABASE_URL is required (password omitted from logs)")
    import psycopg
    try:
        return psycopg.connect(url)
    except psycopg.Error:
        raise ValueError("analysis database connection failed; check VISION_DATABASE_URL and server") from None


def _apply_sql(conn):
    for name in ("schema.sql", "views.sql"):
        # Send each file as one script. Splitting on ";" breaks on the ASF
        # license header ("License"); you may not use ...) and on any future
        # literal containing ";". psycopg runs multiple statements in a single
        # execute() when no parameters are passed.
        conn.execute((SQL_DIR / name).read_text(encoding="utf-8"))


def _load_rows(conn, bundle):
    from psycopg.types.json import Jsonb

    def j(value):
        return Jsonb(value)

    manifest, prep, subset = bundle["manifest"], bundle["preparation"], bundle["subset"]
    experiment, evaluation = bundle["experiment"], bundle["evaluation"]
    dataset_id, experiment_id, eval_id = manifest["dataset_id"], experiment["experiment_id"], evaluation["eval_id"]
    conn.execute("""INSERT INTO vision.datasets VALUES (%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (dataset_id) DO UPDATE SET
        split=EXCLUDED.split, seed=EXCLUDED.seed, image_count=EXCLUDED.image_count,
        manifest_sha256=EXCLUDED.manifest_sha256,
        annotation_sha256=EXCLUDED.annotation_sha256,
        schema_version=EXCLUDED.schema_version""",
        (dataset_id, "val2017", 42, len(manifest["image_ids"]), prep["manifest_sha256"],
         manifest["annotation_sha256"], SCHEMA_VERSION))
    for image in subset["images"]:
        conn.execute("""INSERT INTO vision.images VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (dataset_id,image_id) DO UPDATE SET
            filename=EXCLUDED.filename, image_path=EXCLUDED.image_path,
            width=EXCLUDED.width, height=EXCLUDED.height,
            source_url=EXCLUDED.source_url, license_id=EXCLUDED.license_id""",
            (dataset_id, image["id"], image["file_name"], "/coco/val2017/" + image["file_name"],
             image["width"], image["height"], image.get("coco_url"), image.get("license")))
    for category in subset["categories"]:
        conn.execute("""INSERT INTO vision.categories VALUES (%s,%s,%s)
            ON CONFLICT (dataset_id,category_id) DO UPDATE SET class_name=EXCLUDED.class_name""",
            (dataset_id, category["id"], category["name"]))
    valid_gt = {g["annotation_id"]: g for r in bundle["results"] for g in r["ground_truth"]}
    for annotation in subset["annotations"]:
        conn.execute("""INSERT INTO vision.ground_truth VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (dataset_id,annotation_id) DO UPDATE SET
            image_id=EXCLUDED.image_id, category_id=EXCLUDED.category_id,
            bbox_xywh=EXCLUDED.bbox_xywh, bbox_xyxy=EXCLUDED.bbox_xyxy,
            original_area=EXCLUDED.original_area, iscrowd=EXCLUDED.iscrowd,
            valid=EXCLUDED.valid""",
            (dataset_id, annotation["id"], annotation["image_id"], annotation["category_id"],
             j(annotation["bbox"]), j(valid_gt[annotation["id"]]["bbox_xyxy"]),
             annotation.get("area"), bool(annotation.get("iscrowd", 0)), True))
    conn.execute("""INSERT INTO vision.experiments VALUES (%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (experiment_id) DO UPDATE SET
        dataset_id=EXCLUDED.dataset_id, model_name=EXCLUDED.model_name,
        model_sha256=EXCLUDED.model_sha256,
        inference_config=EXCLUDED.inference_config,
        environment=EXCLUDED.environment, schema_version=EXCLUDED.schema_version""",
        (experiment_id, dataset_id, experiment["model_name"], experiment["model_sha256"],
         j(experiment["inference_config"]), j(experiment["environment"]), SCHEMA_VERSION))
    for row in bundle["raw_predictions"]:
        image_id = row["image_id"]
        result = next(r for r in bundle["results"] if r["image_id"] == image_id)
        valid_pred = {p["prediction_id"]: p for p in result["predictions"]}
        for prediction in row["predictions"]:
            evaluated = valid_pred[prediction["prediction_id"]]
            conn.execute("""INSERT INTO vision.predictions VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (experiment_id,image_id,prediction_id) DO UPDATE SET
                dataset_id=EXCLUDED.dataset_id, coco_category_id=EXCLUDED.coco_category_id,
                yolo_class_id=EXCLUDED.yolo_class_id, confidence=EXCLUDED.confidence,
                bbox_xyxy=EXCLUDED.bbox_xyxy, valid=EXCLUDED.valid""",
                (experiment_id, dataset_id, image_id, prediction["prediction_id"],
                 prediction["category_id"], prediction["yolo_class_id"], prediction["confidence"],
                 j(evaluated["bbox_xyxy"]) if evaluated["valid"] else None, evaluated["valid"]))
    conn.execute("""INSERT INTO vision.eval_runs VALUES (%s,%s,%s,%s,%s,%s,'loading',%s)
        ON CONFLICT (eval_id) DO UPDATE SET status='loading'""",
        (eval_id, experiment_id, dataset_id, evaluation["confidence_threshold"],
         evaluation["matching_iou"], evaluation["algorithm_version"], SCHEMA_VERSION))
    conn.execute("DELETE FROM vision.events WHERE eval_id=%s", (eval_id,))
    conn.execute("DELETE FROM vision.image_summary WHERE eval_id=%s", (eval_id,))
    for result in bundle["results"]:
        s = result["summary"]
        conn.execute("""INSERT INTO vision.image_summary VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (eval_id, dataset_id, experiment_id, result["image_id"], s["gt_count"],
                  s["kept_pred_count"], s["tp"], s["fp"], s["fn"], s["ignored_pred_count"]))
        for event in result["events"]:
            conn.execute("""INSERT INTO vision.events VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """, (eval_id, dataset_id, experiment_id, result["image_id"], event["event_id"],
                      event["status"], event["category_id"], event["annotation_id"],
                      event["prediction_id"], event["matched_iou"], event["crowd_ioa"]))
    conn.execute("UPDATE vision.eval_runs SET status='complete' WHERE eval_id=%s", (eval_id,))


def verify_database(conn, bundle):
    eval_id = bundle["evaluation"]["eval_id"]
    overall = bundle["summary"]["overall"]
    row = conn.execute("""SELECT image_count,gt_count,tp,fp,fn,ignored_pred_count,
        precision,recall,f1 FROM vision.v_overall_metrics WHERE eval_id=%s""", (eval_id,)).fetchone()
    if row is None:
        raise ValueError("database evaluation is not visible as complete")
    names = ("image_count", "gt_count", "tp", "fp", "fn", "ignored_pred_count",
             "precision", "recall", "f1")
    for name, actual in zip(names, row):
        expected = overall[name]
        if (actual is None) != (expected is None) or (actual is not None and abs(actual - expected) > 1e-9):
            raise ValueError("database/file overall mismatch: " + name)
    counts = conn.execute("""SELECT (SELECT count(*) FROM vision.v_image_metrics WHERE eval_id=%s),
        (SELECT count(DISTINCT image_id) FROM vision.v_viewer_rows WHERE eval_id=%s),
        (SELECT count(*) FROM vision.image_summary WHERE eval_id=%s),
        (SELECT count(*) FROM vision.events WHERE eval_id=%s)""",
        (eval_id, eval_id, eval_id, eval_id)).fetchone()
    expected_image_count = overall["image_count"]
    expected_events = sum(len(r["events"]) for r in bundle["results"])
    if counts != (expected_image_count, expected_image_count, expected_image_count, expected_events):
        raise ValueError("database image/view/event count mismatch")
    dataset_id = bundle["manifest"]["dataset_id"]
    experiment_id = bundle["experiment"]["experiment_id"]
    source_counts = conn.execute("""SELECT
        (SELECT count(*) FROM vision.images WHERE dataset_id=%s),
        (SELECT count(*) FROM vision.ground_truth WHERE dataset_id=%s),
        (SELECT count(*) FROM vision.predictions WHERE experiment_id=%s),
        (SELECT count(*) FROM vision.predictions WHERE experiment_id=%s AND NOT valid)""",
        (dataset_id, dataset_id, experiment_id, experiment_id)).fetchone()
    expected_predictions = sum(len(r["predictions"]) for r in bundle["raw_predictions"])
    expected_invalid = overall["excluded_invalid_count"]
    if source_counts != (expected_image_count, len(bundle["subset"]["annotations"]),
                         expected_predictions, expected_invalid):
        raise ValueError("database source row count mismatch")
    image_rows = conn.execute("""SELECT image_id, filename, image_path, width, height
        FROM vision.images WHERE dataset_id=%s ORDER BY image_id""", (dataset_id,)).fetchall()
    source_images = sorted(bundle["subset"]["images"], key=lambda image: image["id"])
    for actual, image in zip(image_rows, source_images):
        expected = (image["id"], image["file_name"], "/coco/val2017/" + image["file_name"],
                    image["width"], image["height"])
        if actual != expected:
            raise ValueError("database image metadata/path mismatch")
    classes = conn.execute("""SELECT category_id,tp,fp,fn,gt_count,ignored_pred_count,
        precision,recall,f1,class_name FROM vision.v_class_metrics WHERE eval_id=%s ORDER BY category_id""",
        (eval_id,)).fetchall()
    expected_classes = bundle["summary"]["classes"]
    if len(classes) != len(expected_classes):
        raise ValueError("database class count mismatch")
    for row, expected in zip(classes, expected_classes):
        for name, actual in zip(("category_id", "tp", "fp", "fn", "gt_count", "ignored_pred_count",
                                 "precision", "recall", "f1", "class_name"), row):
            target = expected[name]
            if (actual is None) != (target is None):
                raise ValueError("database/file class mismatch: {} {}".format(expected["category_id"], name))
            if actual is not None and (actual != target if name == "class_name" else abs(actual - target) > 1e-9):
                raise ValueError("database/file class mismatch: {} {}".format(expected["category_id"], name))
    return {"eval_id": eval_id, "image_count": expected_image_count,
            "event_count": expected_events, "class_count": len(classes),
            "excluded_invalid_count": expected_invalid, "overall": overall}


def load_database(config):
    bundle = artifact_bundle(config)
    with _connection() as conn:
        with conn.transaction():
            _apply_sql(conn)
            _load_rows(conn, bundle)
            return verify_database(conn, bundle)


def verify_pipeline(config):
    bundle = artifact_bundle(config)
    with _connection() as conn:
        return verify_database(conn, bundle)

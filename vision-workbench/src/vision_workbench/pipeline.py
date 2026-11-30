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

"""File pipeline. Raw predictions and immutable evaluation directories are retained."""

from collections import defaultdict
from importlib import metadata
import platform
import time

from . import ALGORITHM_VERSION, SCHEMA_VERSION
from .data import image_file, prepared_inputs
from .evaluation import aggregate, evaluate_image, unique_ids
from .io import identity, read_json, read_jsonl, sha256, write_json, write_jsonl
from .mapping import category_mapping


def inference(config):
    manifest, preparation, subset = prepared_inputs(config)
    import torch
    from ultralytics import YOLO
    model_path = config["model_path"]
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model = YOLO(str(model_path))
    if not model_path.is_file():
        raise ValueError("model did not resolve to configured weights path")
    mapping = category_mapping(model.names, subset["categories"])
    options = dict(config["inference"])
    requested_device = options["device"]
    if requested_device == "auto":
        options["device"] = 0 if torch.cuda.is_available() else "cpu"
    elif str(requested_device) != "cpu" and not torch.cuda.is_available():
        raise ValueError("requested CUDA device is not accessible in this execution environment")
    options.update({"rect": True, "half": False, "augment": False, "agnostic_nms": False,
                    "seed": 0, "deterministic": True, "save": False, "verbose": False})
    packages = {}
    for name in ("torch", "torchvision", "ultralytics", "numpy", "Pillow"):
        packages[name] = metadata.version(name)
    provenance = {"dataset_id": manifest["dataset_id"],
                  "manifest_sha256": preparation["manifest_sha256"],
                  "model_name": config["model_name"], "model_sha256": sha256(model_path),
                  "inference_config": options, "packages": packages,
                  "image_sha256": {str(i["id"]): sha256(image_file(config["images_dir"], i))
                                   for i in subset["images"]}}
    experiment_id = identity("experiment", provenance)
    directory = config["output_dir"] / "experiments" / experiment_id
    metadata_path = directory / "metadata.json"
    predictions_path = directory / "predictions.jsonl"
    if metadata_path.exists():
        previous = read_json(metadata_path)
        if previous["status"] == "complete" and previous["predictions_sha256"] == sha256(predictions_path):
            write_json(config["output_dir"] / "active-experiment.json", {"experiment_id": experiment_id})
            return previous
        raise ValueError("existing inference cache failed integrity check")
    by_class = {row["yolo_class_id"]: row for row in mapping}
    rows = []
    start = time.monotonic()
    print("Inference device: {} (requested {})".format(options["device"], requested_device), flush=True)
    for image in subset["images"]:
        result = model.predict(source=str(image_file(config["images_dir"], image)), **options)[0]
        if tuple(result.orig_shape) != (image["height"], image["width"]):
            raise ValueError("model orig_shape differs from annotation")
        predictions = []
        for index, (box, cls, score) in enumerate(zip(result.boxes.xyxy.cpu().tolist(),
                                                     result.boxes.cls.cpu().tolist(),
                                                     result.boxes.conf.cpu().tolist())):
            if cls != int(cls) or int(cls) not in by_class:
                raise ValueError("model returned an unknown class index")
            predictions.append({"image_id": image["id"], "prediction_id": index,
                                "category_id": by_class[int(cls)]["coco_category_id"],
                                "yolo_class_id": int(cls), "confidence": score, "bbox_xyxy": box})
        rows.append({"schema_version": SCHEMA_VERSION, "experiment_id": experiment_id,
                     "image_id": image["id"], "predictions": predictions})
    write_jsonl(predictions_path, rows)
    write_json(directory / "class-mapping.json", mapping)
    record = dict(provenance, schema_version=SCHEMA_VERSION, experiment_id=experiment_id,
                  status="complete", predictions_sha256=sha256(predictions_path),
                  image_ids=manifest["image_ids"], elapsed_seconds=time.monotonic() - start,
                  environment={"python": platform.python_version(), "platform": platform.platform(),
                               "cuda_build": torch.version.cuda, "cuda_available": torch.cuda.is_available(),
                               "requested_device": requested_device})
    write_json(metadata_path, record)
    write_json(config["output_dir"] / "active-experiment.json", {"experiment_id": experiment_id})
    return record


def experiment_inputs(config, manifest, preparation, subset):
    experiment_id = read_json(config["output_dir"] / "active-experiment.json")["experiment_id"]
    if not experiment_id.startswith("experiment_") or len(experiment_id) != 75 or not all(
            c in "0123456789abcdef" for c in experiment_id[11:]):
        raise ValueError("invalid experiment ID")
    directory = config["output_dir"] / "experiments" / experiment_id
    info = read_json(directory / "metadata.json")
    prediction_path = directory / "predictions.jsonl"
    if (info["schema_version"] != SCHEMA_VERSION or info["status"] != "complete"
            or info["experiment_id"] != experiment_id
            or info["dataset_id"] != manifest["dataset_id"]
            or info["manifest_sha256"] != preparation["manifest_sha256"]
            or info["image_ids"] != manifest["image_ids"]
            or info["predictions_sha256"] != sha256(prediction_path)):
        raise ValueError("inference metadata/cache mismatch")
    if config["evaluation"]["confidence"] < info["inference_config"]["conf"]:
        raise ValueError("cannot evaluate below cached confidence")
    for image in subset["images"]:
        if info["image_sha256"][str(image["id"])] != sha256(image_file(config["images_dir"], image)):
            raise ValueError("image bytes changed after inference")
    rows = read_jsonl(prediction_path)
    if [row["image_id"] for row in rows] != manifest["image_ids"]:
        raise ValueError("prediction image coverage/order differs from manifest")
    if any(row["schema_version"] != SCHEMA_VERSION or row["experiment_id"] != experiment_id for row in rows):
        raise ValueError("prediction schema/experiment mismatch")
    return info, rows


def evaluate(config):
    manifest, preparation, subset = prepared_inputs(config)
    info, rows = experiment_inputs(config, manifest, preparation, subset)
    annotations = defaultdict(list)
    unique_ids(subset["annotations"], "id")
    known_images = set(manifest["image_ids"])
    for annotation in subset["annotations"]:
        if annotation["image_id"] not in known_images:
            raise ValueError("annotation references unknown image")
        annotations[annotation["image_id"]].append(annotation)
    eval_contract = {"experiment_id": info["experiment_id"], "algorithm_version": ALGORITHM_VERSION,
                     "confidence_threshold": config["evaluation"]["confidence"],
                     "matching_iou": config["evaluation"]["matching_iou"]}
    eval_id = identity("eval", eval_contract)
    results = []
    for image, prediction in zip(subset["images"], rows):
        result = evaluate_image(image, annotations[image["id"]], prediction["predictions"],
                                subset["categories"], **config["evaluation"])
        result.update({"schema_version": SCHEMA_VERSION, "eval_id": eval_id,
                       "experiment_id": info["experiment_id"], "image_id": image["id"],
                       "image_path": "/coco/val2017/" + image["file_name"],
                       "width": image["width"], "height": image["height"],
                       "expected_image_count": len(rows)})
        results.append(result)
    summary = aggregate(results, subset["categories"])
    directory = config["output_dir"] / "evaluations" / eval_id
    write_jsonl(directory / "results.jsonl", results)
    write_json(directory / "summary.json", summary)
    record = dict(eval_contract, schema_version=SCHEMA_VERSION, eval_id=eval_id,
                  dataset_id=manifest["dataset_id"], expected_image_count=len(rows),
                  status="complete_with_invalid" if summary["overall"]["invalid_count"] else "complete",
                  excluded_invalid_count=summary["overall"]["excluded_invalid_count"],
                  results_sha256=sha256(directory / "results.jsonl"),
                  summary_sha256=sha256(directory / "summary.json"))
    write_json(directory / "metadata.json", record)
    write_json(config["output_dir"] / "active-eval.json", {"eval_id": eval_id})
    return dict(record, overall=summary["overall"])

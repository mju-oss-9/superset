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

"""Portable paths, strict JSON, atomic output and artifact identities."""

import hashlib
import json
import os
from pathlib import Path
import tempfile


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def identity(prefix, value):
    return prefix + "_" + hashlib.sha256(canonical(value).encode()).hexdigest()


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path):
    def bad_constant(value):
        raise ValueError("non-finite JSON number: " + value)
    with open(path, encoding="utf-8") as stream:
        return json.load(stream, parse_constant=bad_constant)


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def write_json(path, value):
    atomic_text(path, json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")


def read_jsonl(path):
    with open(path, encoding="utf-8") as stream:
        return [json.loads(line, parse_constant=lambda v: (_ for _ in ()).throw(
            ValueError("non-finite JSON number: " + v))) for line in stream if line.strip()]


def write_jsonl(path, rows):
    atomic_text(path, "".join(canonical(row) + "\n" for row in rows))


def load_config(path):
    path = Path(path).resolve()
    # Shipped .yaml files use JSON syntax, a YAML subset, to allow offline execution.
    try:
        config = read_json(path)
    except json.JSONDecodeError:
        import yaml
        config = yaml.safe_load(path.read_text())
    if config["schema_version"] != 1 or config["count"] not in (20, 200):
        raise ValueError("expected schema_version=1 and count=20 or 200")
    if config["seed"] != 42 or config["model_name"] != "yolo11n.pt":
        raise ValueError("MVP requires seed=42 and model_name=yolo11n.pt")
    inference, evaluation = config["inference"], config["evaluation"]
    if not 0 <= inference["conf"] <= evaluation["confidence"] <= 1:
        raise ValueError("evaluation confidence must be >= cached confidence")
    if not 0 < evaluation["matching_iou"] <= 1 or not 0 < inference["iou"] <= 1:
        raise ValueError("IoU thresholds must be within (0, 1]")
    if inference["imgsz"] <= 0 or inference["max_det"] <= 0:
        raise ValueError("imgsz and max_det must be positive")
    config["root"] = path.parent.parent
    for key in ("annotation", "images_dir", "model_path", "output_dir", "manifest_dir"):
        config[key] = (config["root"] / config[key]).resolve()
    return config

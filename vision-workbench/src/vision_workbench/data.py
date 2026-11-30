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

"""Download the official annotations and fixed image subset without replacement."""

from pathlib import Path
import shutil
import time
from urllib.parse import urlsplit
from urllib.request import urlopen
import zipfile

from .io import identity, read_json, sha256, write_json


def download(url, destination, validate, attempts=3, timeout=30):
    destination = Path(destination)
    if destination.exists():
        # Never silently replace an existing corrupt user file.
        validate(destination)
        return
    if urlsplit(url).scheme not in ("http", "https"):
        raise ValueError("download URL must be http(s)")
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".part")
    for attempt in range(attempts):
        try:
            with urlopen(url, timeout=timeout) as response, open(partial, "wb") as out:
                shutil.copyfileobj(response, out)
            if partial.stat().st_size == 0:
                raise ValueError("download is empty")
            validate(partial)
            partial.replace(destination)
            return
        except Exception:
            partial.unlink(missing_ok=True)
            if attempt + 1 == attempts:
                raise
            time.sleep(attempt + 1)


def validate_image(path, image):
    from PIL import Image
    if Path(path).stat().st_size == 0:
        raise ValueError("empty image")
    with Image.open(path) as decoded:
        decoded.load()
        if decoded.size != (image["width"], image["height"]):
            raise ValueError("image dimensions differ from annotation")


def image_file(directory, image):
    name = image["file_name"]
    if not name or Path(name).name != name or "\\" in name:
        raise ValueError("unsafe image filename")
    return Path(directory) / name


def select_ids(annotation, count=200, seed=42):
    import numpy as np
    ids = [image["id"] for image in annotation["images"]]
    if any(type(i) is not int or i < 0 for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("invalid or duplicate annotation image ID")
    if len(ids) < count:
        raise ValueError("not enough images; will not substitute or repeat IDs")
    return [int(i) for i in np.random.default_rng(seed).permutation(sorted(ids))[:count]]


def make_subset(annotation, ids):
    by_id = {row["id"]: row for row in annotation["images"]}
    selected = set(ids)
    return {"info": annotation.get("info", {}), "licenses": annotation.get("licenses", []),
            "categories": annotation["categories"], "images": [by_id[i] for i in ids],
            "annotations": [a for a in annotation["annotations"] if a["image_id"] in selected]}


def reuse_manifest(path, expected):
    """Keep a valid manifest when only the NumPy provenance version changed."""
    existing = read_json(path)
    if not isinstance(existing, dict):
        raise ValueError("existing manifest differs; preserve it and investigate: " + str(path))
    identity_fields = {key: value for key, value in existing.items() if key != "dataset_id"}
    if (set(existing) != set(expected)
            or not isinstance(existing.get("numpy_version"), str)
            or not existing["numpy_version"]
            or existing.get("dataset_id") != identity("dataset", identity_fields)
            or {key: value for key, value in existing.items()
                if key not in ("dataset_id", "numpy_version")}
            != {key: value for key, value in expected.items()
                if key not in ("dataset_id", "numpy_version")}):
        raise ValueError("existing manifest differs; preserve it and investigate: " + str(path))
    return existing


def prepare(config):
    import numpy as np
    path = config["annotation"]
    if not path.exists():
        archive = path.parent / "annotations_trainval2017.zip"

        def validate_archive(candidate):
            with zipfile.ZipFile(candidate) as package:
                package.getinfo("annotations/instances_val2017.json")

        download(config["annotation_url"], archive, validate_archive)
        with zipfile.ZipFile(archive) as package:
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".part")
            with package.open("annotations/instances_val2017.json") as src, open(partial, "wb") as dst:
                shutil.copyfileobj(src, dst)
            read_json(partial)
            partial.replace(path)
    annotation = read_json(path)
    all_ids = select_ids(annotation)
    annotation_hash = sha256(path)
    manifests = {}
    for count in (20, 200):
        manifest = {"schema_version": 1, "split": "val2017", "seed": 42,
                    "image_ids": all_ids[:count], "annotation_sha256": annotation_hash,
                    "numpy_version": np.__version__}
        manifest["dataset_id"] = identity("dataset", manifest)
        manifest_path = config["manifest_dir"] / (str(count) + ".json")
        if manifest_path.exists():
            reuse_manifest(manifest_path, manifest)
        else:
            write_json(manifest_path, manifest)
        manifests[count] = manifest_path
    manifest = read_json(manifests[config["count"]])
    subset = make_subset(annotation, manifest["image_ids"])
    output = config["output_dir"]
    write_json(output / "subset.json", subset)
    missing = []
    for image in subset["images"]:
        try:
            destination = image_file(config["images_dir"], image)
            download(image["coco_url"], destination, lambda p: validate_image(p, image))
        except Exception as exc:
            missing.append({"image_id": image["id"], "error_type": type(exc).__name__})
    report = {"schema_version": 1, "dataset_id": manifest["dataset_id"],
              "manifest_sha256": sha256(manifests[config["count"]]),
              "subset_sha256": sha256(output / "subset.json"), "expected_image_count": config["count"],
              "missing": missing, "status": "failed" if missing else "complete"}
    write_json(output / "preparation.json", report)
    if missing:
        raise ValueError("{} selected images failed; see preparation.json".format(len(missing)))
    return report


def prepared_inputs(config):
    output = config["output_dir"]
    manifest_path = config["manifest_dir"] / (str(config["count"]) + ".json")
    manifest = read_json(manifest_path)
    report = read_json(output / "preparation.json")
    subset = read_json(output / "subset.json")
    ids = [image["id"] for image in subset["images"]]
    if (manifest["schema_version"] != 1 or report["schema_version"] != 1
            or len(ids) != config["count"] or len(set(ids)) != len(ids)
            or ids != manifest["image_ids"] or report["status"] != "complete"
            or report["dataset_id"] != manifest["dataset_id"]
            or report["manifest_sha256"] != sha256(manifest_path)
            or report["subset_sha256"] != sha256(output / "subset.json")
            or manifest["annotation_sha256"] != sha256(config["annotation"])):
        raise ValueError("prepared dataset incomplete or changed; rerun preparation")
    for image in subset["images"]:
        validate_image(image_file(config["images_dir"], image), image)
    return manifest, report, subset

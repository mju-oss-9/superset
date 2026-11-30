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

"""File/data contract tests using generated fixtures, without network access."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from vision_workbench.data import download, image_file, make_subset, prepare, prepared_inputs, select_ids
from vision_workbench.io import identity, load_config, read_json, sha256, write_json, write_jsonl
from vision_workbench.pipeline import evaluate, experiment_inputs
from vision_workbench.database import artifact_bundle


class DataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def annotation(self):
        return {"info": {"description": "SYNTHETIC TEST FIXTURE"}, "licenses": [{"id": 1}],
                "categories": [{"id": 1, "name": "person"}, {"id": 3, "name": "car"}],
                "images": [{"id": i, "width": 16, "height": 12, "file_name": str(i) + ".jpg",
                            "license": 1, "coco_url": "https://example.invalid/" + str(i) + ".jpg"}
                           for i in reversed(range(205))],
                "annotations": [{"id": i, "image_id": i, "category_id": 1,
                                 "bbox": [0, 0, 10, 10], "area": 100, "iscrowd": 0}
                                for i in range(205)]}

    def fixture(self):
        from PIL import Image
        config = {"root": self.root, "count": 20, "annotation": self.root / "annotation.json",
                  "manifest_dir": self.root / "manifests", "output_dir": self.root / "artifacts",
                  "images_dir": self.root / "images", "evaluation": {"confidence": .25, "matching_iou": .5}}
        write_json(config["annotation"], self.annotation())
        config["images_dir"].mkdir()
        for image_id in select_ids(self.annotation())[:20]:
            Image.new("RGB", (16, 12)).save(config["images_dir"] / (str(image_id) + ".jpg"))
        prepare(config)
        return config

    def test_manifest_prefix_and_order(self):
        annotation = self.annotation()
        first = select_ids(annotation)
        annotation["images"].reverse()
        self.assertEqual(first, select_ids(annotation))
        self.assertEqual(first[:20], select_ids(annotation, count=20))
        self.assertEqual(len(set(first)), 200)

    def test_subset_retains_metadata_and_all_classes(self):
        annotation = self.annotation()
        subset = make_subset(annotation, [5, 1])
        self.assertEqual([i["id"] for i in subset["images"]], [5, 1])
        self.assertEqual(subset["categories"], annotation["categories"])
        self.assertEqual(subset["licenses"], annotation["licenses"])
        self.assertEqual(subset["info"], annotation["info"])
        self.assertEqual({a["image_id"] for a in subset["annotations"]}, {1, 5})

    def test_not_enough_images_fails(self):
        with self.assertRaises(ValueError):
            select_ids({"images": [{"id": 1}]})

    def test_duplicate_image_ids_fail(self):
        annotation = self.annotation()
        annotation["images"].append(annotation["images"][0])
        with self.assertRaises(ValueError):
            select_ids(annotation)

    def test_unsafe_filename(self):
        for name in ("../escape.jpg", "/escape.jpg", "..\\escape.jpg"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                image_file(self.root, {"file_name": name})

    def test_existing_download_reused(self):
        path = self.root / "existing"
        path.write_bytes(b"fixture")
        with patch("vision_workbench.data.urlopen") as request:
            download("https://example.invalid/image", path, lambda p: self.assertEqual(p.read_bytes(), b"fixture"))
            request.assert_not_called()

    def test_download_retries_no_partial_success(self):
        path = self.root / "missing"
        with patch("vision_workbench.data.urlopen", side_effect=OSError("fixture network failure")) as request:
            with patch("vision_workbench.data.time.sleep"), self.assertRaises(OSError):
                download("https://example.invalid/image", path, lambda p: None)
            self.assertEqual(request.call_count, 3)
        self.assertFalse(path.exists())
        self.assertFalse(path.with_name("missing.part").exists())

    def test_prepare_is_repeatable_and_checks_pixels(self):
        config = self.fixture()
        original = sha256(config["manifest_dir"] / "20.json")
        prepare(config)
        self.assertEqual(original, sha256(config["manifest_dir"] / "20.json"))
        manifest, _, subset = prepared_inputs(config)
        self.assertEqual(manifest["image_ids"], [i["id"] for i in subset["images"]])
        image_file(config["images_dir"], subset["images"][0]).write_bytes(b"broken image")
        with self.assertRaises(Exception):
            prepared_inputs(config)

    def test_prepare_reuses_valid_manifest_from_other_numpy_version(self):
        import numpy as np
        config = self.fixture()
        before = {}
        other_version = "1.26.4" if np.__version__ != "1.26.4" else "2.2.6"
        for count in (20, 200):
            path = config["manifest_dir"] / (str(count) + ".json")
            manifest = read_json(path)
            manifest["numpy_version"] = other_version
            manifest["dataset_id"] = identity("dataset", {
                key: value for key, value in manifest.items() if key != "dataset_id"})
            write_json(path, manifest)
            before[count] = sha256(path)
        report = prepare(config)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["dataset_id"], read_json(config["manifest_dir"] / "20.json")["dataset_id"])
        for count in (20, 200):
            self.assertEqual(sha256(config["manifest_dir"] / (str(count) + ".json")), before[count])
        prepared_inputs(config)

    def test_prepare_rejects_changed_selection_even_with_valid_identity(self):
        config = self.fixture()
        path = config["manifest_dir"] / "20.json"
        manifest = read_json(path)
        manifest["image_ids"][0], manifest["image_ids"][1] = manifest["image_ids"][1], manifest["image_ids"][0]
        manifest["dataset_id"] = identity("dataset", {
            key: value for key, value in manifest.items() if key != "dataset_id"})
        write_json(path, manifest)
        before = sha256(path)
        with self.assertRaisesRegex(ValueError, "existing manifest differs"):
            prepare(config)
        self.assertEqual(sha256(path), before)

    def test_prepare_rejects_invalid_manifest_identity(self):
        config = self.fixture()
        path = config["manifest_dir"] / "20.json"
        manifest = read_json(path)
        manifest["dataset_id"] = "dataset_invalid"
        write_json(path, manifest)
        before = sha256(path)
        with self.assertRaisesRegex(ValueError, "existing manifest differs"):
            prepare(config)
        self.assertEqual(sha256(path), before)

    def test_missing_image_is_reported_without_substitution(self):
        config = self.fixture()
        manifest, _, subset = prepared_inputs(config)
        target = subset["images"][0]
        image_file(config["images_dir"], target).unlink()
        with patch("vision_workbench.data.urlopen", side_effect=OSError("offline")):
            with patch("vision_workbench.data.time.sleep"), self.assertRaises(ValueError):
                prepare(config)
        report = read_json(config["output_dir"] / "preparation.json")
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["missing"][0]["image_id"], target["id"])
        self.assertEqual(read_json(config["manifest_dir"] / "20.json"), manifest)

    def test_synthetic_file_evaluation_and_cache_validation(self):
        config = self.fixture()
        manifest, preparation, subset = prepared_inputs(config)
        experiment_id = identity("experiment", {"fixture": True})
        directory = config["output_dir"] / "experiments" / experiment_id
        rows = [{"schema_version": 1, "experiment_id": experiment_id, "image_id": i["id"],
                 "predictions": []} for i in subset["images"]]
        write_jsonl(directory / "predictions.jsonl", rows)
        info = {"schema_version": 1, "status": "complete", "experiment_id": experiment_id,
                "dataset_id": manifest["dataset_id"], "manifest_sha256": preparation["manifest_sha256"],
                "image_ids": manifest["image_ids"], "inference_config": {"conf": .001},
                "predictions_sha256": sha256(directory / "predictions.jsonl"),
                "image_sha256": {str(i["id"]): sha256(image_file(config["images_dir"], i)) for i in subset["images"]}}
        write_json(directory / "metadata.json", info)
        write_json(config["output_dir"] / "active-experiment.json", {"experiment_id": experiment_id})
        result = evaluate(config)
        self.assertEqual(result["overall"]["fn"], 20)
        self.assertEqual(result["overall"]["image_count"], 20)
        self.assertEqual(result, evaluate(config))
        bundle = artifact_bundle(config)
        self.assertEqual(len(bundle["results"]), 20)
        self.assertEqual(bundle["summary"]["overall"]["fn"], 20)
        old_path = config["output_dir"] / "evaluations" / result["eval_id"] / "metadata.json"
        config["evaluation"]["confidence"] = .5
        self.assertNotEqual(result["eval_id"], evaluate(config)["eval_id"])
        self.assertTrue(old_path.exists())
        write_jsonl(directory / "predictions.jsonl", rows[:-1])
        with self.assertRaises(ValueError):
            experiment_inputs(config, manifest, preparation, subset)

    def test_loader_rejects_corrupt_evaluation(self):
        config = self.fixture()
        manifest, preparation, subset = prepared_inputs(config)
        experiment_id = identity("experiment", {"fixture": "tamper"})
        directory = config["output_dir"] / "experiments" / experiment_id
        rows = [{"schema_version": 1, "experiment_id": experiment_id, "image_id": i["id"],
                 "predictions": []} for i in subset["images"]]
        write_jsonl(directory / "predictions.jsonl", rows)
        write_json(directory / "metadata.json", {
            "schema_version": 1, "status": "complete", "experiment_id": experiment_id,
            "dataset_id": manifest["dataset_id"], "manifest_sha256": preparation["manifest_sha256"],
            "image_ids": manifest["image_ids"], "inference_config": {"conf": .001},
            "predictions_sha256": sha256(directory / "predictions.jsonl"),
            "image_sha256": {str(i["id"]): sha256(image_file(config["images_dir"], i)) for i in subset["images"]}})
        write_json(config["output_dir"] / "active-experiment.json", {"experiment_id": experiment_id})
        run = evaluate(config)
        path = config["output_dir"] / "evaluations" / run["eval_id"] / "results.jsonl"
        path.write_text(path.read_text() + '{}\n')
        with self.assertRaises(ValueError):
            artifact_bundle(config)

    def test_nonfinite_json_rejected(self):
        with self.assertRaises(ValueError):
            write_json(self.root / "invalid.json", {"x": float("nan")})
        path = self.root / "invalid.json"
        path.write_text('{"x": NaN}')
        with self.assertRaises(ValueError):
            read_json(path)

    def test_configs(self):
        root = Path(__file__).resolve().parents[1]
        smoke = load_config(root / "configs/smoke.yaml")
        full = load_config(root / "configs/default.yaml")
        self.assertEqual(smoke["count"], 20)
        self.assertEqual(full["count"], 200)
        self.assertEqual(smoke["inference"], full["inference"])
        self.assertEqual(smoke["inference"]["device"], "auto")


if __name__ == "__main__":
    unittest.main()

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

"""The database loader must retain an excluded model box as invalid."""

from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from vision_workbench.database import _load_rows


class CapturingConnection:
    def __init__(self):
        self.calls = []

    def execute(self, statement, parameters=None):
        self.calls.append((statement, parameters))


class DatabaseInvalidTests(unittest.TestCase):
    def test_below_threshold_invalid_prediction_uses_sql_null_and_false(self):
        raw = {"image_id": 8844, "prediction_id": 212, "category_id": 67,
               "yolo_class_id": 60, "confidence": 0.004051223397254944,
               "bbox_xyxy": [140.25491333007812, 426.0, 508.9309997558594, 426.0]}
        bundle = {
            "manifest": {"dataset_id": "dataset_test", "image_ids": [8844],
                         "annotation_sha256": "a" * 64},
            "preparation": {"manifest_sha256": "b" * 64},
            "subset": {"images": [{"id": 8844, "file_name": "000000008844.jpg",
                                   "width": 640, "height": 426}],
                       "categories": [{"id": 67, "name": "fixture class"}], "annotations": []},
            "experiment": {"experiment_id": "experiment_test", "model_name": "yolo11n.pt",
                           "model_sha256": "c" * 64, "inference_config": {}, "environment": {}},
            "evaluation": {"eval_id": "eval_test", "confidence_threshold": 0.25,
                           "matching_iou": 0.5, "algorithm_version": "test"},
            "raw_predictions": [{"image_id": 8844, "predictions": [raw]}],
            "results": [{"image_id": 8844, "ground_truth": [], "events": [],
                         "predictions": [{"prediction_id": 212, "bbox_xyxy": None, "valid": False}],
                         "summary": {"gt_count": 0, "kept_pred_count": 0, "tp": 0, "fp": 0,
                                     "fn": 0, "ignored_pred_count": 0}}],
        }
        json_module = types.ModuleType("psycopg.types.json")
        json_module.Jsonb = lambda value: value
        modules = {name: types.ModuleType(name) for name in ("psycopg", "psycopg.types")}
        modules["psycopg.types.json"] = json_module
        conn = CapturingConnection()
        with patch.dict(sys.modules, modules):
            _load_rows(conn, bundle)
        prediction_calls = [params for sql, params in conn.calls
                            if "INSERT INTO vision.predictions" in sql]
        self.assertEqual(len(prediction_calls), 1)
        self.assertIsNone(prediction_calls[0][-2])
        self.assertIs(prediction_calls[0][-1], False)


if __name__ == "__main__":
    unittest.main()

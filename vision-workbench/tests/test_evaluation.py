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

"""Synthetic, hand-computable fixtures; these are not COCO/YOLO results."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from vision_workbench.evaluation import aggregate, evaluate_image, metrics
from vision_workbench.geometry import clip_box, crowd_ioa, iou, xywh_to_xyxy, xyxy_to_xywh
from vision_workbench.mapping import category_mapping

IMAGE = {"id": 10, "width": 100, "height": 100}
CATEGORIES = [{"id": 1, "name": "person"}, {"id": 3, "name": "car"}]


def gt(index=1, category=1, box=(0, 0, 10, 10), crowd=0):
    return {"id": index, "image_id": 10, "category_id": category, "bbox": list(box),
            "iscrowd": crowd, "area": box[2] * box[3]}


def pred(index=1, category=1, box=(0, 0, 10, 10), confidence=.9):
    return {"prediction_id": index, "image_id": 10, "category_id": category,
            "bbox_xyxy": list(box), "confidence": confidence}


def evaluate(g, p, **options):
    return evaluate_image(IMAGE, g, p, CATEGORIES, **options)


class EvaluationTests(unittest.TestCase):
    def counts(self, result, tp, fp, fn, ignored=0):
        summary = result["summary"]
        self.assertEqual([summary[k] for k in ("tp", "fp", "fn", "ignored_pred_count")],
                         [tp, fp, fn, ignored])
        self.assertEqual(tp + fn, summary["gt_count"])
        self.assertEqual(tp + fp + ignored, summary["kept_pred_count"])

    def test_exact_match(self):
        self.counts(evaluate([gt()], [pred()]), 1, 0, 0)

    def test_duplicate_detection(self):
        self.counts(evaluate([gt()], [pred(), pred(2)]), 1, 1, 0)

    def test_wrong_class(self):
        result = evaluate([gt()], [pred(category=3)])
        self.counts(result, 0, 1, 1)
        self.assertEqual([(e["status"], e["category_id"]) for e in result["events"]],
                         [("FP", 3), ("FN", 1)])

    def test_no_overlap(self):
        self.counts(evaluate([gt()], [pred(box=(20, 20, 30, 30))]), 0, 1, 1)

    def test_no_predictions(self):
        self.counts(evaluate([gt(), gt(2)], []), 0, 0, 2)

    def test_no_gt(self):
        self.counts(evaluate([], [pred(), pred(2)]), 0, 2, 0)

    def test_empty_image_retained(self):
        result = evaluate([], [])
        self.counts(result, 0, 0, 0)
        self.assertEqual(result["summary"]["image_id"], 10)
        self.assertEqual(aggregate([result], CATEGORIES)["overall"]["image_count"], 1)

    def test_confidence_below_threshold(self):
        self.counts(evaluate([gt()], [pred(confidence=.24)]), 0, 0, 1)

    def test_confidence_at_threshold(self):
        self.counts(evaluate([gt()], [pred(confidence=.25)]), 1, 0, 0)

    def test_iou_at_threshold(self):
        self.counts(evaluate([gt()], [pred(box=(0, 0, 20, 10))]), 1, 0, 0)

    def test_score_order_precedes_prediction_id(self):
        result = evaluate([gt()], [pred(1, confidence=.5), pred(2, confidence=.9)])
        self.assertEqual(result["events"][0]["prediction_id"], 2)

    def test_deterministic_ties(self):
        g, p = [gt(20), gt(10)], [pred(20), pred(10)]
        result = evaluate(g, p)
        self.assertEqual(result["events"], evaluate(list(reversed(g)), list(reversed(p)))["events"])
        self.assertEqual([(e["prediction_id"], e["annotation_id"]) for e in result["events"]],
                         [(10, 10), (20, 20)])

    def test_best_iou_precedes_annotation_id(self):
        result = evaluate([gt(1, box=(0, 0, 20, 10)), gt(2)], [pred()])
        self.assertEqual(result["events"][0]["annotation_id"], 2)

    def test_crowd_same_class_uses_ioa(self):
        result = evaluate([gt(box=(0, 0, 100, 100), crowd=1)], [pred()])
        self.counts(result, 0, 0, 0, 1)
        self.assertIsNone(result["events"][0]["matched_iou"])
        self.assertEqual(result["events"][0]["crowd_ioa"], 1)

    def test_crowd_wrong_class(self):
        self.counts(evaluate([gt(crowd=1)], [pred(category=3)]), 0, 1, 0)

    def test_crowd_many_predictions(self):
        self.counts(evaluate([gt(crowd=1)], [pred(), pred(2)]), 0, 0, 0, 2)

    def test_regular_match_precedes_crowd(self):
        self.counts(evaluate([gt(), gt(2, crowd=1)], [pred()]), 1, 0, 0)

    def test_crowd_threshold_fixed_and_inclusive(self):
        self.counts(evaluate([gt(crowd=1)], [pred(box=(0, 0, 20, 10))], matching_iou=.75),
                    0, 0, 0, 1)
        self.counts(evaluate([gt(crowd=1)], [pred(box=(0, 0, 21, 10))]), 0, 1, 0)

    def test_invalid_boxes_logged_and_excluded(self):
        result = evaluate([gt(box=(0, 0, 0, 10))], [pred(box=(0, 0, float("nan"), 10))])
        self.counts(result, 0, 0, 0)
        self.assertEqual(len(result["invalid"]), 2)

    def test_low_confidence_zero_area_prediction_stays_invalid_but_cannot_block_evaluation(self):
        image = {"id": 8844, "width": 640, "height": 426}
        raw = {"prediction_id": 212, "image_id": 8844, "category_id": 1,
               "bbox_xyxy": [140.25491333007812, 426.0, 508.9309997558594, 426.0],
               "confidence": 0.004051223397254944}
        result = evaluate_image(image, [], [raw], CATEGORIES)
        self.assertEqual(result["summary"]["invalid_count"], 0)
        self.assertEqual(result["summary"]["excluded_invalid_count"], 1)
        self.assertEqual(result["summary"]["kept_pred_count"], 0)
        self.assertEqual(result["invalid"], [])
        self.assertEqual(result["excluded_invalid"][0]["reason"], "bbox has non-positive area")
        self.assertFalse(result["predictions"][0]["valid"])
        self.assertIsNone(result["predictions"][0]["bbox_xyxy"])
        self.assertEqual(result["predictions"][0]["raw_bbox_xyxy"], raw["bbox_xyxy"])
        self.assertEqual(raw["bbox_xyxy"], [140.25491333007812, 426.0, 508.9309997558594, 426.0])
        high_confidence = dict(raw, confidence=0.25)
        blocked = evaluate_image(image, [], [high_confidence], CATEGORIES)
        self.assertEqual(blocked["summary"]["invalid_count"], 1)
        self.assertEqual(blocked["summary"]["excluded_invalid_count"], 0)

    def test_invalid_confidence(self):
        for score in (float("nan"), float("inf"), -.1, 1.1):
            with self.subTest(score=score):
                result = evaluate([], [pred(confidence=score)])
                self.assertEqual(result["summary"]["invalid_count"], 1)

    def test_duplicate_ids_fail(self):
        with self.assertRaises(ValueError):
            evaluate([gt(), gt()], [])
        with self.assertRaises(ValueError):
            evaluate([], [pred(), pred()])

    def test_unknown_references_fail(self):
        with self.assertRaises(ValueError):
            evaluate([], [pred(category=999)])
        p = pred()
        p["image_id"] = 99
        with self.assertRaises(ValueError):
            evaluate([], [p])

    def test_original_gt_unchanged(self):
        original = gt(box=(-5, -5, 15, 15))
        copy = deepcopy(original)
        result = evaluate([original], [pred()])
        self.assertEqual(original, copy)
        self.assertEqual(result["ground_truth"][0]["bbox_xyxy"], [0, 0, 10, 10])
        self.assertEqual(result["ground_truth"][0]["area"], 225)

    def test_metrics_zero_denominators(self):
        self.assertEqual(metrics(0, 0, 0), {"precision": None, "recall": None, "f1": None})
        self.assertEqual(metrics(0, 1, 0), {"precision": 0, "recall": None, "f1": 0})
        self.assertEqual(metrics(0, 0, 1), {"precision": None, "recall": 0, "f1": 0})

    def test_aggregate_micro_and_absent_class(self):
        result = aggregate([evaluate([gt()], [pred(), pred(2)])], CATEGORIES)
        self.assertEqual(result["overall"]["precision"], .5)
        self.assertEqual(result["overall"]["recall"], 1)
        self.assertAlmostEqual(result["overall"]["f1"], 2 / 3)
        self.assertEqual(result["classes"][1]["gt_count"], 0)
        self.assertIsNone(result["classes"][1]["precision"])


class GeometryTests(unittest.TestCase):
    def test_round_trip(self):
        self.assertEqual(xyxy_to_xywh(xywh_to_xyxy((2, 3, 4, 5))), (2, 3, 4, 5))

    def test_hand_calculated_iou(self):
        self.assertEqual(iou((0, 0, 10, 10), (0, 0, 10, 10)), 1)
        self.assertEqual(iou((0, 0, 10, 10), (10, 0, 20, 10)), 0)
        self.assertAlmostEqual(iou((0, 0, 10, 10), (5, 0, 15, 10)), 1 / 3)
        self.assertEqual(crowd_ioa((0, 0, 10, 10), (0, 0, 100, 100)), 1)

    def test_clipping(self):
        self.assertEqual(clip_box((-10, -5, 110, 105), 100, 100), (0, 0, 100, 100))
        with self.assertRaises(ValueError):
            clip_box((-10, -10, -5, -5), 100, 100)

    def test_invalid_boxes(self):
        for box in ((0, 0, 0, 1), (0, 0, -1, 2), (0, 0, float("nan"), 2), (0, 0, float("inf"), 2)):
            with self.subTest(box=box), self.assertRaises(ValueError):
                clip_box(box, 100, 100)


class MappingTests(unittest.TestCase):
    def test_canonical_noncontiguous_ids(self):
        result = category_mapping({0: "person", 1: "car"}, CATEGORIES, 2)
        self.assertEqual([r["coco_category_id"] for r in result], [1, 3])

    def test_invalid_mapping(self):
        for names, categories in ((["person", "dog"], CATEGORIES),
                                  (["person", "person"], CATEGORIES),
                                  ({1: "person", 2: "car"}, CATEGORIES),
                                  (["person", "car"], [CATEGORIES[0], CATEGORIES[0]])):
            with self.subTest(names=names), self.assertRaises(ValueError):
                category_mapping(names, categories, 2)


if __name__ == "__main__":
    unittest.main()

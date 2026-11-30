-- Licensed to the Apache Software Foundation (ASF) under one
-- or more contributor license agreements.  See the NOTICE file
-- distributed with this work for additional information
-- regarding copyright ownership.  The ASF licenses this file
-- to you under the Apache License, Version 2.0 (the
-- "License"); you may not use this file except in compliance
-- with the License.  You may obtain a copy of the License at
--
--   http://www.apache.org/licenses/LICENSE-2.0
--
-- Unless required by applicable law or agreed to in writing,
-- software distributed under the License is distributed on an
-- "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
-- KIND, either express or implied.  See the License for the
-- specific language governing permissions and limitations
-- under the License.

CREATE OR REPLACE VIEW vision.v_overall_metrics AS
SELECT r.eval_id, r.experiment_id, r.dataset_id, d.image_count,
       COALESCE(SUM(s.gt_count), 0)::bigint AS gt_count,
       COALESCE(SUM(s.tp), 0)::bigint AS tp,
       COALESCE(SUM(s.fp), 0)::bigint AS fp,
       COALESCE(SUM(s.fn), 0)::bigint AS fn,
       COALESCE(SUM(s.ignored_pred_count), 0)::bigint AS ignored_pred_count,
       SUM(s.tp)::double precision / NULLIF(SUM(s.tp + s.fp), 0) AS precision,
       SUM(s.tp)::double precision / NULLIF(SUM(s.tp + s.fn), 0) AS recall,
       (2 * SUM(s.tp))::double precision / NULLIF(SUM(2 * s.tp + s.fp + s.fn), 0) AS f1
FROM vision.eval_runs r
JOIN vision.datasets d ON d.dataset_id = r.dataset_id
JOIN vision.image_summary s ON s.eval_id = r.eval_id
WHERE r.status = 'complete'
GROUP BY r.eval_id, r.experiment_id, r.dataset_id, d.image_count;

CREATE OR REPLACE VIEW vision.v_class_metrics AS
SELECT r.eval_id, r.experiment_id, c.category_id, c.class_name,
       COALESCE(x.tp, 0)::bigint AS tp,
       COALESCE(x.fp, 0)::bigint AS fp,
       COALESCE(x.fn, 0)::bigint AS fn,
       (COALESCE(x.tp, 0) + COALESCE(x.fn, 0))::bigint AS gt_count,
       COALESCE(x.ignored_pred_count, 0)::bigint AS ignored_pred_count,
       x.tp::double precision / NULLIF(x.tp + x.fp, 0) AS precision,
       x.tp::double precision / NULLIF(x.tp + x.fn, 0) AS recall,
       (2 * x.tp)::double precision / NULLIF(2 * x.tp + x.fp + x.fn, 0) AS f1
FROM vision.eval_runs r
JOIN vision.categories c ON c.dataset_id = r.dataset_id
LEFT JOIN (
    SELECT eval_id, category_id,
           COUNT(*) FILTER (WHERE status = 'TP') AS tp,
           COUNT(*) FILTER (WHERE status = 'FP') AS fp,
           COUNT(*) FILTER (WHERE status = 'FN') AS fn,
           COUNT(*) FILTER (WHERE status = 'IGNORE') AS ignored_pred_count
    FROM vision.events GROUP BY eval_id, category_id
) x ON x.eval_id = r.eval_id AND x.category_id = c.category_id
WHERE r.status = 'complete';

CREATE OR REPLACE VIEW vision.v_image_metrics AS
SELECT s.eval_id, s.experiment_id, s.dataset_id, s.image_id, i.filename, i.image_path,
       s.gt_count, s.kept_pred_count, s.tp, s.fp, s.fn, s.ignored_pred_count,
       (s.fp > 0 OR s.fn > 0) AS has_error,
       (s.tp > 0 AND s.fp = 0 AND s.fn = 0) AS tp_only
FROM vision.image_summary s
JOIN vision.eval_runs r ON r.eval_id = s.eval_id AND r.status = 'complete'
JOIN vision.images i ON i.dataset_id = s.dataset_id AND i.image_id = s.image_id;

CREATE OR REPLACE VIEW vision.v_viewer_rows AS
SELECT 1 AS schema_version, s.eval_id, s.experiment_id, x.model_name, s.image_id, i.image_path,
       i.width, i.height, r.confidence_threshold, r.matching_iou,
       s.tp, s.fp, s.fn, s.ignored_pred_count,
       d.image_count AS expected_image_count,
       jsonb_build_object(
         'schema_version', 1, 'eval_id', s.eval_id, 'image_id', s.image_id,
         'image_path', i.image_path, 'width', i.width, 'height', i.height,
         'ground_truth', COALESCE(gt.items, '[]'::jsonb),
         'predictions', COALESCE(pred.items, '[]'::jsonb),
         'events', COALESCE(ev.items, '[]'::jsonb)
       )::text AS payload_json
FROM vision.image_summary s
JOIN vision.eval_runs r ON r.eval_id = s.eval_id AND r.status = 'complete'
JOIN vision.experiments x ON x.experiment_id = s.experiment_id
JOIN vision.images i ON i.dataset_id = s.dataset_id AND i.image_id = s.image_id
JOIN vision.datasets d ON d.dataset_id = s.dataset_id
LEFT JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object(
        'annotation_id', g.annotation_id, 'category_id', g.category_id,
        'class_name', c.class_name, 'bbox_xyxy', g.bbox_xyxy,
        'bbox_xywh', g.bbox_xywh, 'area', g.original_area,
        'iscrowd', g.iscrowd, 'valid', g.valid
    ) ORDER BY g.annotation_id) AS items
    FROM vision.ground_truth g
    JOIN vision.categories c ON c.dataset_id = g.dataset_id AND c.category_id = g.category_id
    WHERE g.dataset_id = s.dataset_id AND g.image_id = s.image_id
) gt ON true
LEFT JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object(
        'prediction_id', p.prediction_id, 'category_id', p.coco_category_id,
        'class_name', c.class_name, 'yolo_class_id', p.yolo_class_id,
        'bbox_xyxy', p.bbox_xyxy, 'confidence', p.confidence, 'valid', p.valid
    ) ORDER BY p.prediction_id) AS items
    FROM vision.predictions p
    JOIN vision.categories c ON c.dataset_id = p.dataset_id AND c.category_id = p.coco_category_id
    WHERE p.experiment_id = s.experiment_id AND p.image_id = s.image_id AND p.valid
) pred ON true
LEFT JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object(
        'event_id', e.event_id, 'status', e.status, 'category_id', e.category_id,
        'annotation_id', e.annotation_id, 'prediction_id', e.prediction_id,
        'matched_iou', e.matched_iou, 'crowd_ioa', e.crowd_ioa
    ) ORDER BY e.event_id) AS items
    FROM vision.events e WHERE e.eval_id = s.eval_id AND e.image_id = s.image_id
) ev ON true;

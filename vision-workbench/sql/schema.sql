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

CREATE SCHEMA IF NOT EXISTS vision;

CREATE TABLE IF NOT EXISTS vision.datasets (
    dataset_id text PRIMARY KEY,
    split text NOT NULL CHECK (split = 'val2017'),
    seed integer NOT NULL,
    image_count integer NOT NULL CHECK (image_count > 0),
    manifest_sha256 char(64) NOT NULL,
    annotation_sha256 char(64) NOT NULL,
    schema_version integer NOT NULL CHECK (schema_version = 1)
);

CREATE TABLE IF NOT EXISTS vision.images (
    dataset_id text NOT NULL REFERENCES vision.datasets(dataset_id),
    image_id bigint NOT NULL,
    filename text NOT NULL,
    image_path text NOT NULL,
    width integer NOT NULL CHECK (width > 0),
    height integer NOT NULL CHECK (height > 0),
    source_url text,
    license_id integer,
    PRIMARY KEY (dataset_id, image_id)
);

CREATE TABLE IF NOT EXISTS vision.categories (
    dataset_id text NOT NULL REFERENCES vision.datasets(dataset_id),
    category_id integer NOT NULL,
    class_name text NOT NULL,
    PRIMARY KEY (dataset_id, category_id),
    UNIQUE (dataset_id, class_name)
);

CREATE TABLE IF NOT EXISTS vision.ground_truth (
    dataset_id text NOT NULL,
    annotation_id bigint NOT NULL,
    image_id bigint NOT NULL,
    category_id integer NOT NULL,
    bbox_xywh jsonb NOT NULL,
    bbox_xyxy jsonb,
    original_area double precision,
    iscrowd boolean NOT NULL,
    valid boolean NOT NULL,
    PRIMARY KEY (dataset_id, annotation_id),
    FOREIGN KEY (dataset_id, image_id) REFERENCES vision.images(dataset_id, image_id),
    FOREIGN KEY (dataset_id, category_id) REFERENCES vision.categories(dataset_id, category_id),
    CHECK ((valid AND bbox_xyxy IS NOT NULL) OR (NOT valid AND bbox_xyxy IS NULL))
);

CREATE TABLE IF NOT EXISTS vision.experiments (
    experiment_id text PRIMARY KEY,
    dataset_id text NOT NULL REFERENCES vision.datasets(dataset_id),
    model_name text NOT NULL,
    model_sha256 char(64) NOT NULL,
    inference_config jsonb NOT NULL,
    environment jsonb NOT NULL,
    schema_version integer NOT NULL CHECK (schema_version = 1),
    UNIQUE (experiment_id, dataset_id)
);

CREATE TABLE IF NOT EXISTS vision.predictions (
    experiment_id text NOT NULL,
    dataset_id text NOT NULL,
    image_id bigint NOT NULL,
    prediction_id integer NOT NULL,
    coco_category_id integer NOT NULL,
    yolo_class_id integer NOT NULL,
    confidence double precision NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    bbox_xyxy jsonb,
    valid boolean NOT NULL,
    PRIMARY KEY (experiment_id, image_id, prediction_id),
    FOREIGN KEY (experiment_id, dataset_id) REFERENCES vision.experiments(experiment_id, dataset_id),
    FOREIGN KEY (dataset_id, image_id) REFERENCES vision.images(dataset_id, image_id),
    FOREIGN KEY (dataset_id, coco_category_id) REFERENCES vision.categories(dataset_id, category_id),
    CHECK ((valid AND bbox_xyxy IS NOT NULL) OR (NOT valid AND bbox_xyxy IS NULL))
);

CREATE TABLE IF NOT EXISTS vision.eval_runs (
    eval_id text PRIMARY KEY,
    experiment_id text NOT NULL,
    dataset_id text NOT NULL,
    confidence_threshold double precision NOT NULL CHECK (confidence_threshold >= 0 AND confidence_threshold <= 1),
    matching_iou double precision NOT NULL CHECK (matching_iou > 0 AND matching_iou <= 1),
    algorithm_version text NOT NULL,
    status text NOT NULL CHECK (status IN ('loading', 'complete')),
    schema_version integer NOT NULL CHECK (schema_version = 1),
    FOREIGN KEY (experiment_id, dataset_id) REFERENCES vision.experiments(experiment_id, dataset_id),
    UNIQUE (eval_id, dataset_id, experiment_id)
);

CREATE TABLE IF NOT EXISTS vision.image_summary (
    eval_id text NOT NULL,
    dataset_id text NOT NULL,
    experiment_id text NOT NULL,
    image_id bigint NOT NULL,
    gt_count integer NOT NULL CHECK (gt_count >= 0),
    kept_pred_count integer NOT NULL CHECK (kept_pred_count >= 0),
    tp integer NOT NULL CHECK (tp >= 0),
    fp integer NOT NULL CHECK (fp >= 0),
    fn integer NOT NULL CHECK (fn >= 0),
    ignored_pred_count integer NOT NULL CHECK (ignored_pred_count >= 0),
    PRIMARY KEY (eval_id, image_id),
    FOREIGN KEY (eval_id, dataset_id, experiment_id) REFERENCES vision.eval_runs(eval_id, dataset_id, experiment_id),
    FOREIGN KEY (dataset_id, image_id) REFERENCES vision.images(dataset_id, image_id),
    CHECK (tp + fn = gt_count),
    CHECK (tp + fp + ignored_pred_count = kept_pred_count)
);

CREATE TABLE IF NOT EXISTS vision.events (
    eval_id text NOT NULL,
    dataset_id text NOT NULL,
    experiment_id text NOT NULL,
    image_id bigint NOT NULL,
    event_id integer NOT NULL,
    status text NOT NULL CHECK (status IN ('TP', 'FP', 'FN', 'IGNORE')),
    category_id integer NOT NULL,
    annotation_id bigint,
    prediction_id integer,
    matched_iou double precision CHECK (matched_iou >= 0 AND matched_iou <= 1),
    crowd_ioa double precision CHECK (crowd_ioa >= 0 AND crowd_ioa <= 1),
    PRIMARY KEY (eval_id, image_id, event_id),
    FOREIGN KEY (eval_id, image_id) REFERENCES vision.image_summary(eval_id, image_id),
    FOREIGN KEY (dataset_id, category_id) REFERENCES vision.categories(dataset_id, category_id),
    FOREIGN KEY (dataset_id, annotation_id) REFERENCES vision.ground_truth(dataset_id, annotation_id),
    FOREIGN KEY (experiment_id, image_id, prediction_id) REFERENCES vision.predictions(experiment_id, image_id, prediction_id),
    CHECK ((status = 'TP' AND annotation_id IS NOT NULL AND prediction_id IS NOT NULL AND matched_iou IS NOT NULL)
        OR (status = 'FP' AND annotation_id IS NULL AND prediction_id IS NOT NULL)
        OR (status = 'FN' AND annotation_id IS NOT NULL AND prediction_id IS NULL)
        OR (status = 'IGNORE' AND annotation_id IS NOT NULL AND prediction_id IS NOT NULL AND crowd_ioa IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS vision_predictions_image_idx ON vision.predictions(experiment_id, image_id);
CREATE INDEX IF NOT EXISTS vision_events_category_idx ON vision.events(eval_id, category_id, status);

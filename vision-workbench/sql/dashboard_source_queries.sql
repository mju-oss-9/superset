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

-- Run each SELECT separately in Superset SQL Lab after connecting the analysis DB.
-- This is the active, validated 20-image evaluation.

SELECT eval_id, image_count, gt_count, tp, fp, fn, ignored_pred_count,
       precision, recall, f1
FROM vision.v_overall_metrics
WHERE eval_id = 'eval_0309701563fb632ed5190f84429f9f45ac2d9e058a42eca49744082e1cba88a4';

SELECT class_name, tp, fp, fn, gt_count, precision, recall, f1
FROM vision.v_class_metrics
WHERE eval_id = 'eval_0309701563fb632ed5190f84429f9f45ac2d9e058a42eca49744082e1cba88a4'
ORDER BY fn DESC, fp DESC, class_name;

SELECT COUNT(*) AS class_rows, SUM(tp) AS tp, SUM(fp) AS fp, SUM(fn) AS fn
FROM vision.v_class_metrics
WHERE eval_id = 'eval_0309701563fb632ed5190f84429f9f45ac2d9e058a42eca49744082e1cba88a4';

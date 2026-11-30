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

"""Validate names instead of treating YOLO indexes as COCO category IDs."""


def category_mapping(names, categories, expected_count=80):
    names = dict(enumerate(names)) if isinstance(names, list) else names
    names = {int(k): v for k, v in names.items()}
    if len(names) != expected_count or set(names) != set(range(expected_count)):
        raise ValueError("model class indexes must be contiguous and complete")
    if len(categories) != expected_count:
        raise ValueError("annotation must contain all expected categories")
    ids = [c["id"] for c in categories]
    labels = [c["name"] for c in categories]
    if len(set(ids)) != len(ids) or len(set(labels)) != len(labels):
        raise ValueError("duplicate category ID or name")
    if len(set(names.values())) != len(names):
        raise ValueError("duplicate model class name")
    if set(names.values()) != set(labels):
        raise ValueError("model and annotation category names differ")
    by_name = {c["name"]: c["id"] for c in categories}
    return [{"yolo_class_id": i, "coco_category_id": by_name[names[i]],
             "class_name": names[i]} for i in sorted(names)]

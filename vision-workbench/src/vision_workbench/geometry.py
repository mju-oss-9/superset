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

"""Original-pixel box conversions. Area uses continuous coordinates (no +1)."""

import math


def coordinates(box):
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        raise ValueError("bbox must contain four coordinates")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in box):
        raise ValueError("bbox coordinates must be numbers")
    result = tuple(float(v) for v in box)
    if not all(math.isfinite(v) for v in result):
        raise ValueError("bbox contains non-finite coordinates")
    return result


def xywh_to_xyxy(box):
    x, y, w, h = coordinates(box)
    if w <= 0 or h <= 0:
        raise ValueError("bbox has non-positive area")
    return (x, y, x + w, y + h)


def xyxy_to_xywh(box):
    x1, y1, x2, y2 = coordinates(box)
    if x2 <= x1 or y2 <= y1:
        raise ValueError("bbox has non-positive area")
    return (x1, y1, x2 - x1, y2 - y1)


def clip_box(box, width, height):
    if not all(math.isfinite(v) and v > 0 for v in (width, height)):
        raise ValueError("image dimensions must be positive and finite")
    x1, y1, x2, y2 = coordinates(box)
    xyxy_to_xywh((x1, y1, x2, y2))
    clipped = (max(0, min(width, x1)), max(0, min(height, y1)),
               max(0, min(width, x2)), max(0, min(height, y2)))
    xyxy_to_xywh(clipped)
    return clipped


def area(box):
    _, _, w, h = xyxy_to_xywh(box)
    return w * h


def intersection(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(
        0, min(a[3], b[3]) - max(a[1], b[1]))


def iou(a, b):
    overlap = intersection(a, b)
    return overlap / (area(a) + area(b) - overlap)


def crowd_ioa(prediction, crowd):
    return intersection(prediction, crowd) / area(prediction)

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

"""Read-only PostgreSQL checks for the active COCO dashboard source views."""

import argparse
import math
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vision_workbench.database import artifact_bundle, verify_database  # noqa: E402
from vision_workbench.io import canonical, load_config, write_json  # noqa: E402


OVERALL_COLUMNS = ("image_count", "gt_count", "tp", "fp", "fn",
                   "ignored_pred_count", "precision", "recall", "f1")
CLASS_COLUMNS = ("category_id", "class_name", "tp", "fp", "fn",
                 "gt_count", "ignored_pred_count", "precision", "recall", "f1")


def equal(actual, expected):
    if actual is None or expected is None:
        return actual is None and expected is None
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return math.isclose(actual, expected, rel_tol=0, abs_tol=1e-9)
    return actual == expected


def verify(config):
    import psycopg

    bundle = artifact_bundle(config)
    eval_id = bundle["evaluation"]["eval_id"]
    port = int(os.environ["VISION_DB_PORT"])
    connection = {"host": "127.0.0.1", "port": port,
                  "dbname": os.environ["VISION_DB_NAME"],
                  "user": os.environ["VISION_DB_USER"],
                  "password": os.environ["VISION_DB_PASSWORD"], "connect_timeout": 5}
    try:
        with psycopg.connect(**connection) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            checked = verify_database(conn, bundle)
            overall_row = conn.execute(
                "SELECT image_count,gt_count,tp,fp,fn,ignored_pred_count,"
                "precision,recall,f1 FROM vision.v_overall_metrics WHERE eval_id=%s",
                (eval_id,)).fetchone()
            class_rows = conn.execute(
                "SELECT category_id,class_name,tp,fp,fn,gt_count,ignored_pred_count,"
                "precision,recall,f1 FROM vision.v_class_metrics WHERE eval_id=%s "
                "ORDER BY category_id", (eval_id,)).fetchall()
    except psycopg.OperationalError as exc:
        raise ValueError("analysis DB connection unavailable; check host DB settings or execution sandbox limits") from exc
    except psycopg.Error as exc:
        raise ValueError("analysis DB SQL query failed (SQLSTATE {})".format(exc.sqlstate or "unknown")) from exc

    if overall_row is None:
        raise ValueError("active evaluation missing from overall view")
    overall = dict(zip(OVERALL_COLUMNS, overall_row))
    expected_overall = bundle["summary"]["overall"]
    if any(not equal(overall[key], expected_overall[key]) for key in OVERALL_COLUMNS):
        raise ValueError("overall view differs from evaluation summary")
    expected_classes = bundle["summary"]["classes"]
    if len(class_rows) != len(expected_classes):
        raise ValueError("class view row count differs from evaluation summary")
    for row, expected in zip(class_rows, expected_classes):
        if any(not equal(actual, expected[key])
               for key, actual in zip(CLASS_COLUMNS, row)):
            raise ValueError("class view differs from evaluation summary: " + expected["class_name"])
    totals = {key: sum(row[CLASS_COLUMNS.index(key)] for row in class_rows)
              for key in ("tp", "fp", "fn")}
    report = {"status": "verified", "eval_id": eval_id,
              "database_host": connection["host"], "database_port": port,
              "database_name": connection["dbname"], "overall": overall,
              "class_rows": len(class_rows), "class_totals": totals,
              "nonzero_class_rows": sum(any(row[CLASS_COLUMNS.index(key)] for key in ("tp", "fp", "fn"))
                                        for row in class_rows),
              "excluded_invalid_prediction_rows": checked["excluded_invalid_count"],
              "image_view_rows": checked["image_count"]}
    write_json(config["output_dir"] / "dashboard-source-verification.json", report)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    try:
        print(canonical(verify(load_config(args.config))))
    except (KeyError, ValueError) as exc:
        print(f"ERROR [{type(exc).__name__}]: {exc}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()

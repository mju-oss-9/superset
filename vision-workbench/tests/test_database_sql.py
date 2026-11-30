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

"""_apply_sql must not cut the licensed SQL files into comment fragments."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from vision_workbench.database import _apply_sql, SQL_DIR


class CapturingConnection:
    def __init__(self):
        self.calls = []

    def execute(self, statement, parameters=None):
        self.calls.append((statement, parameters))


def _code_lines(sql):
    return [line for line in sql.splitlines()
            if line.strip() and not line.lstrip().startswith("--")]


class ApplySqlTests(unittest.TestCase):
    def test_license_headers_are_present_in_real_sql_files(self):
        for name in ("schema.sql", "views.sql"):
            text = (SQL_DIR / name).read_text(encoding="utf-8")
            self.assertIn('-- "License"); you may not use', text, name)

    def test_every_executed_statement_starts_with_sql_not_a_comment_fragment(self):
        conn = CapturingConnection()
        _apply_sql(conn)
        self.assertTrue(conn.calls)
        for statement, parameters in conn.calls:
            self.assertIsNone(parameters)
            first = statement.lstrip()
            # Each chunk is either a whole file (starting with the ASF header)
            # or real SQL; never the tail of a split comment line.
            self.assertFalse(first.startswith("you may not"), first[:60])
            self.assertFalse(first.startswith(" you may not"), first[:60])
            code = _code_lines(statement)
            self.assertTrue(code, "statement contains only comments")
            self.assertNotIn("you may not use", "\n".join(code))

    def test_all_sql_from_both_files_is_executed_in_order(self):
        conn = CapturingConnection()
        _apply_sql(conn)
        executed = "\n".join(statement for statement, _ in conn.calls)
        expected = []
        for name in ("schema.sql", "views.sql"):
            expected += _code_lines((SQL_DIR / name).read_text(encoding="utf-8"))
        self.assertEqual(_code_lines(executed), expected)
        self.assertLess(executed.index("CREATE SCHEMA IF NOT EXISTS vision"),
                        executed.index("CREATE OR REPLACE VIEW"))


if __name__ == "__main__":
    unittest.main()

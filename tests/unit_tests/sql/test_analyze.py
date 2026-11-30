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
"""Unit tests for the SQL Lab static query analysis rules."""

from __future__ import annotations

import itertools
import logging

import pytest
from pytest_mock import MockerFixture

from superset.sql.analyze import (
    analysis_unavailable,
    AnalysisLevel,
    AnalysisResult,
    analyze_script,
    analyze_sql,
    CartesianJoinRule,
    Finding,
    PARSE_RULE_ID,
    RULES,
    RuleSettings,
)
from superset.sql.parse import SQLScript

ALL_RULES_ON: RuleSettings = {
    rule_id: {"enabled": True} for rule_id in ("R1", "R2", "R3", "R4", "R5")
}


def only(rule_id: str) -> RuleSettings:
    """
    Settings that enable a single rule, so other rules don't add noise.
    """
    return {rule.rule_id: {"enabled": rule.rule_id == rule_id} for rule in RULES}


def rule_ids(result: AnalysisResult) -> list[str]:
    return [finding.rule_id for finding in result.findings]


def test_analysis_level_ordering() -> None:
    """
    Levels are comparable: info < warning < danger.
    """
    assert AnalysisLevel.INFO < AnalysisLevel.WARNING < AnalysisLevel.DANGER
    assert AnalysisLevel.DANGER > AnalysisLevel.INFO
    assert AnalysisLevel.WARNING >= AnalysisLevel.WARNING
    assert max(AnalysisLevel.INFO, AnalysisLevel.DANGER, AnalysisLevel.WARNING) == (
        AnalysisLevel.DANGER
    )
    assert sorted(
        [AnalysisLevel.DANGER, AnalysisLevel.INFO, AnalysisLevel.WARNING]
    ) == [AnalysisLevel.INFO, AnalysisLevel.WARNING, AnalysisLevel.DANGER]


def test_default_rules() -> None:
    """
    The registry has the five rules with the designed defaults.
    """
    assert {
        rule.rule_id: (rule.default_level, rule.default_enabled) for rule in RULES
    } == {
        "R1": (AnalysisLevel.DANGER, True),
        "R2": (AnalysisLevel.INFO, True),
        "R3": (AnalysisLevel.INFO, True),
        "R4": (AnalysisLevel.INFO, False),
        "R5": (AnalysisLevel.DANGER, True),
    }


# ---------------------------------------------------------------------------
# R1: join without a join condition
#
# Every SELECT (and UPDATE/DELETE) block is checked on its own. Sources that
# provably return at most one row are set aside, and the other sources must
# all be linked by conditions that use the columns of two of them.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        # a source that returns at most one row doesn't multiply the others,
        # wherever it is written
        "WITH m AS (SELECT max(x) AS mx FROM t) SELECT * FROM m CROSS JOIN a",
        "SELECT * FROM (SELECT max(x) AS mx FROM t) s, a",
        (
            "WITH m AS (SELECT max(x) AS mx FROM t), w AS (SELECT * FROM m) "
            "SELECT * FROM a CROSS JOIN w"
        ),
        "WITH m AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN M",
        "SELECT * FROM a CROSS JOIN (SELECT x FROM b ORDER BY ts DESC LIMIT 1) s",
        "SELECT * FROM a CROSS JOIN (SELECT 0.1 AS rate) p",
        (
            "SELECT * FROM a CROSS JOIN "
            "(SELECT COALESCE(max(x), 0) AS mx, count(*) AS n FROM b) s"
        ),
        # conditions that use the columns of two sources link them
        "SELECT * FROM a, b WHERE lower(a.email) = lower(b.email)",
        "SELECT * FROM a JOIN b ON a.ts BETWEEN b.start_ts AND b.end_ts",
        "SELECT * FROM a, b, c WHERE a.id = b.id AND b.id = c.id",
        (
            "WITH m AS (SELECT max(x) AS mx FROM t) "
            "SELECT * FROM a, m, b WHERE a.x = m.mx AND b.y = m.mx"
        ),
        # a source that reads the columns of another source is linked to it
        "SELECT * FROM t, unnest(t.arr) AS x",
        (
            "SELECT * FROM a CROSS JOIN LATERAL "
            "(SELECT max(x) FROM b WHERE b.aid = a.id) s"
        ),
    ],
)
def test_cartesian_join_required_examples_not_reported(sql: str) -> None:
    """
    The examples that define what R1 must not report.
    """
    assert analyze_sql(sql, "postgresql", only("R1")).findings == []


@pytest.mark.parametrize(
    "sql, tables",
    [
        # two groups of sources that no condition links
        (
            "SELECT * FROM a, b, c, d WHERE a.id = b.id AND c.id = d.id",
            ["a", "b", "c"],
        ),
        # conditions that don't link two sources
        ("SELECT * FROM a JOIN b ON TRUE", ["a", "b"]),
        ("SELECT * FROM a JOIN b ON 1 = 1", ["a", "b"]),
        ("SELECT * FROM a LEFT JOIN b ON b.active", ["a", "b"]),
        ("SELECT * FROM a, b WHERE a.id = a.parent_id", ["a", "b"]),
        ("SELECT * FROM a, b WHERE a.id = b.id OR a.x = 1", ["a", "b"]),
        ("SELECT * FROM a, b WHERE NOT (a.id = b.id)", ["a", "b"]),
        ("SELECT * FROM a, b WHERE a.id <> b.id", ["a", "b"]),
        (
            "SELECT * FROM a, b WHERE a.id IN (SELECT c.id FROM c WHERE c.x = c.y)",
            ["a", "b"],
        ),
        # sources that can return more than one row
        (
            "SELECT * FROM a CROSS JOIN (SELECT max(x) OVER () AS mx FROM b) s",
            ["a", "s"],
        ),
        (
            "SELECT * FROM a CROSS JOIN "
            "(SELECT max(x) AS mx, generate_series(1, 3) AS g FROM b) s",
            ["a", "s"],
        ),
        (
            "SELECT * FROM a CROSS JOIN "
            "(SELECT max(x) FROM b UNION ALL SELECT x FROM b) s",
            ["a", "s"],
        ),
        (
            "WITH RECURSIVE r AS "
            "(SELECT 1 AS n UNION ALL SELECT n + 1 FROM r WHERE n < 5) "
            "SELECT * FROM a CROSS JOIN r",
            ["a", "r"],
        ),
        # quoted names are case sensitive: these are tables, not the CTE
        (
            'WITH "M" AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN m',
            ["a", "m"],
        ),
        (
            'WITH m AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN "M"',
            ["a", "M"],
        ),
        # a single row source doesn't excuse the product of the others
        (
            "WITH m AS (SELECT max(x) AS mx FROM t) "
            "SELECT * FROM m CROSS JOIN a CROSS JOIN b",
            ["m", "a", "b"],
        ),
        ("SELECT count(*) FROM a, b", ["a", "b"]),
        # the blocks inside a statement are checked on their own
        ("SELECT * FROM z WHERE x IN (SELECT a.x FROM a, b)", ["a", "b"]),
        ("INSERT INTO z SELECT a.x FROM a, b", ["a", "b"]),
        ("CREATE TABLE z AS SELECT a.x FROM a, b", ["a", "b"]),
        ("SELECT * FROM a UNION ALL SELECT * FROM b, c", ["b", "c"]),
        ("WITH m AS (SELECT max(a.x) FROM a, b) SELECT * FROM m", ["a", "b"]),
    ],
)
def test_cartesian_join_required_examples_reported(
    sql: str,
    tables: list[str],
) -> None:
    """
    The examples that define what R1 must report.
    """
    result = analyze_sql(sql, "postgresql", only("R1"))

    assert [finding.detail for finding in result.findings] == [{"tables": tables}]


def test_cartesian_join_with_a_repeated_name() -> None:
    """
    `FROM a, a` (rejected by most databases) is analyzed without errors.
    """
    result = analyze_sql("SELECT * FROM a, a", "postgresql", only("R1"))

    assert [finding.detail for finding in result.findings] == [{"tables": ["a", "a"]}]


def _joined(sources: tuple[str, ...], conditions: list[str], syntax: str) -> str:
    """
    Write a query that joins the sources with the given syntax.

    With ``"on"`` every condition goes to the ``ON`` clause of the last join, the
    only one that can see all the sources.
    """
    where = ""
    if syntax == "on":
        joins = [f"JOIN {source} ON TRUE" for source in sources[1:-1]]
        joins.append(f"JOIN {sources[-1]} ON {' AND '.join(conditions) or 'TRUE'}")
        from_ = " ".join([sources[0], *joins])
    else:
        from_ = (", " if syntax == "comma" else " CROSS JOIN ").join(sources)
        if conditions:
            where = " WHERE " + " AND ".join(conditions)
    # the query is made of the fixed fragments of the test parameters
    return "SELECT 1 FROM " + from_ + where  # noqa: S608


@pytest.mark.parametrize("syntax", ["comma", "cross", "on"])
@pytest.mark.parametrize(
    "sources, conditions, reported",
    [
        (["a", "b"], [], 1),
        (["a", "b"], ["a.id = b.id"], 0),
        (["a", "b", "c"], ["a.id = b.id"], 1),
        (["a", "b", "c"], ["a.id = b.id", "b.k = c.k"], 0),
        (["a", "b", "c", "d"], ["a.id = b.id", "c.id = d.id"], 1),
        (["a", "b", "c", "d"], [], 3),
        (["a", "(SELECT max(x) AS mx FROM t) m"], [], 0),
        (["a", "(SELECT max(x) AS mx FROM t) m", "b"], [], 1),
        (
            ["a", "(SELECT max(x) AS mx FROM t) m", "b"],
            ["a.x = m.mx", "b.y = m.mx"],
            0,
        ),
        (["a", "(SELECT 1 AS one) o", "b", "c"], ["a.id = c.id"], 1),
    ],
)
def test_cartesian_join_does_not_depend_on_order(
    sources: list[str],
    conditions: list[str],
    reported: int,
    syntax: str,
) -> None:
    """
    The order of the sources and the join syntax don't change the outcome.
    """
    for order in itertools.permutations(sources):
        sql = _joined(order, conditions, syntax)

        assert len(analyze_sql(sql, "postgresql", only("R1")).findings) == reported, sql


@pytest.mark.parametrize(
    "engine, sql, reported",
    [
        # PostgreSQL folds unquoted names to lower case
        (
            "postgresql",
            "WITH m AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN M",
            False,
        ),
        (
            "postgresql",
            'WITH "m" AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN m',
            False,
        ),
        (
            "postgresql",
            'WITH "M" AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN m',
            True,
        ),
        # Snowflake folds them to upper case
        (
            "snowflake",
            'WITH m AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN "M"',
            False,
        ),
        (
            "snowflake",
            'WITH "M" AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN m',
            False,
        ),
        (
            "snowflake",
            'WITH "m" AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN m',
            True,
        ),
        # MySQL (as sqlglot reads it) compares names as they are written
        (
            "mysql",
            "WITH m AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN M",
            True,
        ),
        (
            "mysql",
            "WITH `m` AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN m",
            False,
        ),
        # SQLite ignores the case, even in quoted names
        (
            "sqlite",
            "WITH m AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN M",
            False,
        ),
        (
            "sqlite",
            'WITH "M" AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN m',
            False,
        ),
        # BigQuery CTE names aren't case sensitive
        (
            "bigquery",
            "WITH m AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN M",
            False,
        ),
        (
            "bigquery",
            "WITH `M` AS (SELECT max(x) AS mx FROM t) SELECT * FROM a CROSS JOIN m",
            False,
        ),
        # a qualified name is a table, never a CTE
        (
            "postgresql",
            "WITH m AS (SELECT max(x) AS mx FROM t) "
            "SELECT * FROM a CROSS JOIN public.m",
            True,
        ),
        (
            "bigquery",
            "WITH m AS (SELECT max(x) AS mx FROM t) "
            "SELECT * FROM a CROSS JOIN dataset.m",
            True,
        ),
        # column qualifiers follow the same rules: both columns are of `a`
        ("postgresql", 'SELECT * FROM a AS "A", b WHERE "A".id = "A".parent_id', True),
        ("snowflake", "SELECT * FROM a AS x, b WHERE X.id = X.parent_id", True),
    ],
)
def test_cartesian_join_names_follow_the_dialect(
    engine: str,
    sql: str,
    reported: bool,
) -> None:
    """
    Names are compared with the rules of the dialect for case and quotes.
    """
    assert bool(analyze_sql(sql, engine, only("R1")).findings) == reported


@pytest.mark.parametrize(
    "sql, engine, tables",
    [
        ("SELECT a.x FROM a, b", "postgresql", ["a", "b"]),
        ("SELECT a.x FROM a CROSS JOIN b", "postgresql", ["a", "b"]),
        ("SELECT a.x FROM a JOIN b", "mysql", ["a", "b"]),
        ("SELECT a.x FROM a INNER JOIN b", "mysql", ["a", "b"]),
        ("SELECT a.x FROM a INNER JOIN b ON TRUE", "postgresql", ["a", "b"]),
        # a filter on a single table doesn't connect the two tables
        ("SELECT a.x FROM a, b WHERE a.x = 1", "postgresql", ["a", "b"]),
        ("SELECT a.x FROM a, b WHERE a.x = a.y", "postgresql", ["a", "b"]),
        # an explicit CROSS JOIN needs a link just like a comma join
        ("SELECT a.x FROM a CROSS JOIN b WHERE a.x = 1", "postgresql", ["a", "b"]),
        (
            "SELECT a.x FROM a CROSS JOIN b CROSS JOIN c WHERE a.id = b.id",
            "postgresql",
            ["a", "b", "c"],
        ),
        # only the table without a link is reported
        ("SELECT a.x FROM a, b, c WHERE a.id = b.id", "postgresql", ["a", "b", "c"]),
        # aliases and schema-qualified names report the table name
        (
            "SELECT o.id FROM public.orders o, public.customers c",
            "postgresql",
            ["orders", "customers"],
        ),
        ("SELECT a.x FROM a, (VALUES (1), (2)) v(y)", "postgresql", ["a", "v"]),
        # inside a CTE or a subquery
        (
            "WITH x AS (SELECT a.id FROM a, b) SELECT id FROM x WHERE id > 1",
            "postgresql",
            ["a", "b"],
        ),
        (
            "SELECT id FROM (SELECT a.id FROM a CROSS JOIN b) x WHERE id > 1",
            "postgresql",
            ["a", "b"],
        ),
        ("SELECT a.x FROM a STRAIGHT_JOIN b", "mysql", ["a", "b"]),
        # negations don't link the tables
        (
            "SELECT a.x FROM a, b WHERE a.id IS DISTINCT FROM b.id",
            "postgresql",
            ["a", "b"],
        ),
        (
            "SELECT a.x FROM a, b WHERE a.name NOT LIKE b.pattern",
            "postgresql",
            ["a", "b"],
        ),
        ("SELECT a.x FROM a, b WHERE a.id = b.id XOR a.x = 1", "mysql", ["a", "b"]),
        # a subquery that reads only one of the tables doesn't link them
        (
            "SELECT a.x FROM a, b WHERE EXISTS (SELECT 1 FROM c WHERE c.a_id = a.id)",
            "postgresql",
            ["a", "b"],
        ),
        # a correlated subquery: only `a` is linked to the outer query
        (
            "SELECT 1 FROM o WHERE EXISTS (SELECT 1 FROM a, b WHERE a.id = o.id)",
            "postgresql",
            ["a", "b"],
        ),
        # one condition with unqualified columns links two groups, not three
        ("SELECT x FROM a, b, c WHERE id = other_id", "postgresql", ["a", "b", "c"]),
        # a table function that reads no column of the other tables
        ("SELECT a.x FROM a, generate_series(1, 3) g", "postgresql", ["a", "g"]),
        (
            "SELECT a.x FROM a CROSS JOIN UNNEST(ARRAY[1, 2]) AS u(v)",
            "postgresql",
            ["a", "u"],
        ),
        # an UNNEST of an unqualified column is linked to one table only
        ("SELECT 1 FROM a, b, UNNEST(arr) AS u(v)", "postgresql", ["a", "b"]),
    ],
)
def test_cartesian_join_detected(sql: str, engine: str, tables: list[str]) -> None:
    """
    R1 reports joins that have no join condition.
    """
    result = analyze_sql(sql, engine, only("R1"))

    assert rule_ids(result) == ["R1"]
    finding = result.findings[0]
    assert finding.level == AnalysisLevel.DANGER
    assert finding.statement_index == 0
    assert finding.detail == {"tables": tables}
    assert f'"{tables[-1]}"' in finding.message
    assert result.level == AnalysisLevel.DANGER


@pytest.mark.parametrize(
    "sql, engine",
    [
        ("SELECT a.x FROM a, b WHERE a.id = b.id", "postgresql"),
        ("SELECT a.x FROM a, b WHERE b.id = a.id AND a.x > 1", "postgresql"),
        ("SELECT a.x FROM a NATURAL JOIN b", "postgresql"),
        ("SELECT a.x FROM a JOIN b USING (id)", "postgresql"),
        ("SELECT a.x FROM a JOIN b ON a.id = b.id", "postgresql"),
        ("SELECT a.x FROM a LEFT JOIN b ON a.id = b.id", "postgresql"),
        # aliases are used as qualifiers
        (
            "SELECT o.id FROM orders o, customers c WHERE o.customer_id = c.id",
            "postgresql",
        ),
        ("SELECT a.x FROM a JOIN b WHERE a.id = b.id", "mysql"),
        # an explicit CROSS JOIN linked by the WHERE clause is an inner join
        ("SELECT a.x FROM a CROSS JOIN b WHERE a.id = b.id", "postgresql"),
        ("SELECT a.x FROM a CROSS JOIN b WHERE b.id = a.id AND a.x > 1", "mysql"),
        (
            "SELECT a.x FROM a CROSS JOIN b CROSS JOIN c "
            "WHERE a.id = b.id AND b.k = c.k",
            "postgresql",
        ),
        (
            "SELECT a.x FROM a CROSS JOIN b JOIN c ON c.a_id = a.id AND c.b_id = b.id",
            "trino",
        ),
        # unqualified columns: which table they belong to is unknown, so each
        # such condition is taken to link two groups of tables
        ("SELECT x FROM a, b WHERE id = other_id", "postgresql"),
        ("SELECT x FROM a, b WHERE a.id = other_id", "postgresql"),
        ("SELECT x FROM a, b, c WHERE id = other_id AND k = other_k", "postgresql"),
        # expressions around the columns still link the tables
        ("SELECT a.x FROM a, b WHERE CAST(a.id AS TEXT) = LOWER(b.code)", "postgresql"),
        ("SELECT a.x FROM a, b WHERE a.id IS NOT DISTINCT FROM b.id", "postgresql"),
        # so do range conditions and other comparisons
        ("SELECT a.x FROM a, b WHERE a.id > b.id", "postgresql"),
        ("SELECT a.x FROM a CROSS JOIN b WHERE a.id > b.id", "postgresql"),
        ("SELECT a.x FROM a, b WHERE a.name LIKE b.pattern", "postgresql"),
        # OR links the tables that every branch links
        ("SELECT a.x FROM a, b WHERE a.id = b.id OR a.alt_id = b.id", "postgresql"),
        (
            "SELECT a.x FROM a, b WHERE (a.id = b.id AND a.k = b.k) OR a.y = b.y",
            "postgresql",
        ),
        # every comma-joined table is linked to another one
        ("SELECT a.x FROM a, b, c WHERE a.id = b.id AND b.k = c.k", "postgresql"),
        # the link comes from the ON clause of a later join
        (
            "SELECT a.x FROM a, b JOIN c ON c.a_id = a.id AND c.b_id = b.id",
            "postgresql",
        ),
        # correlated joins expand rows instead of multiplying tables
        (
            "SELECT a.x FROM a, LATERAL (SELECT * FROM b WHERE b.id = a.id) s",
            "postgresql",
        ),
        ("SELECT a.x FROM a CROSS JOIN LATERAL (SELECT 1) s", "postgresql"),
        ("SELECT a.x FROM a, UNNEST(a.arr) AS u(x)", "postgresql"),
        ("SELECT a.x FROM a CROSS JOIN UNNEST(a.arr) AS u (x)", "trino"),
        ("SELECT a.x FROM a, jsonb_array_elements(a.data) AS e", "postgresql"),
        ("SELECT t.x FROM t ARRAY JOIN arr AS a", "clickhousedb"),
        ("SELECT t.x FROM tbl t, t.items AS item", "bigquery"),
        ("SELECT a.x FROM a CROSS APPLY fn(a.id) x", "mssql"),
        ("SELECT t.x FROM t LATERAL VIEW explode(t.arr) e AS v", "hive"),
        ("SELECT a.x FROM a, LATERAL FLATTEN(input => a.arr) f", "snowflake"),
        ("SELECT a.x FROM a, TABLE(FLATTEN(input => a.arr)) f", "snowflake"),
        # joins that never multiply the rows of the left side
        ("SELECT a.x FROM a LEFT SEMI JOIN b ON b.flag", "spark"),
        ("SELECT a.x FROM a ANTI JOIN b ON b.flag", "duckdb"),
        ("SELECT a.x FROM a POSITIONAL JOIN b", "duckdb"),
        (
            "SELECT a.x FROM a ASOF JOIN b MATCH_CONDITION (a.ts >= b.ts) ON a.k = b.k",
            "snowflake",
        ),
        # a struct field: the qualifier of `e.payload.user_id` is `e`
        ("SELECT 1 FROM users u, events e WHERE e.payload.user_id = u.id", "trino"),
        ("SELECT 1 FROM events e, users u WHERE e.payload.user_id = u.id", "trino"),
        ("SELECT 1 FROM users u, events e WHERE e.payload.user_id = u.id", "bigquery"),
        # two tables with the same name: the schema tells them apart
        ("SELECT 1 FROM s1.t, s2.t WHERE s1.t.id = s2.t.id", "postgresql"),
        # linked through a table of the outer query
        (
            "SELECT 1 FROM o "
            "WHERE EXISTS (SELECT 1 FROM a, b WHERE a.id = o.id AND b.id = o.id)",
            "postgresql",
        ),
        ("SELECT a.x FROM a", "postgresql"),
        ("SELECT 1", "postgresql"),
    ],
)
def test_cartesian_join_not_detected(sql: str, engine: str) -> None:
    """
    R1 ignores joins with a condition and correlated joins.
    """
    result = analyze_sql(sql, engine, only("R1"))

    assert result.findings == []
    assert result.level is None


def test_cartesian_join_reports_each_join() -> None:
    """
    Every group of tables that isn't linked to the ones before it gets its own
    finding.
    """
    result = analyze_sql("SELECT a.x FROM a, b, c", "postgresql", only("R1"))

    assert [finding.detail["tables"] for finding in result.findings] == [
        ["a", "b"],
        ["a", "b", "c"],
    ]


@pytest.mark.parametrize(
    "engine",
    [
        "postgresql",
        "mysql",
        "mssql",
        "trino",
        "snowflake",
        # these dialects parse `FROM a, b` as a CROSS JOIN
        "sqlite",
        "bigquery",
        "clickhousedb",
        "databricks",
        "hive",
        "spark",
        "base",
        "unknown",
    ],
)
@pytest.mark.parametrize(
    "sql, expected",
    [
        ("SELECT a.x FROM a, b", ["R1"]),
        ("SELECT a.x FROM a CROSS JOIN b", ["R1"]),
        ("SELECT a.x FROM a, b WHERE a.x = 1", ["R1"]),
        ("SELECT a.x FROM a CROSS JOIN b WHERE a.x = 1", ["R1"]),
        ("SELECT a.x FROM a, b WHERE a.id = b.id", []),
        ("SELECT a.x FROM a CROSS JOIN b WHERE a.id = b.id", []),
        ("SELECT a.x FROM a, (SELECT MAX(x) AS mx FROM t) m", []),
        ("SELECT a.x FROM a CROSS JOIN (SELECT MAX(x) AS mx FROM t) m", []),
        ("SELECT a.x FROM (SELECT MAX(x) AS mx FROM t) m CROSS JOIN a", []),
        ("SELECT a.x FROM a CROSS JOIN (SELECT x FROM t) s", ["R1"]),
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a CROSS JOIN m",
            [],
        ),
        ("WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a, m", []),
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t), w AS (SELECT * FROM m) "
            "SELECT a.x FROM w, a",
            [],
        ),
        ("WITH m AS (SELECT x FROM t) SELECT a.x FROM a CROSS JOIN m", ["R1"]),
    ],
)
def test_cartesian_join_same_criteria_in_every_dialect(
    engine: str,
    sql: str,
    expected: list[str],
) -> None:
    """
    Comma joins and explicit CROSS JOINs are judged alike, whatever the dialect.
    """
    assert rule_ids(analyze_sql(sql, engine, only("R1"))) == expected


@pytest.mark.parametrize(
    "subquery",
    [
        # an aggregate without GROUP BY returns one row
        "SELECT MAX(x) FROM t",
        "SELECT MAX(x) AS mx FROM t",
        "SELECT MIN(x) AS lo, MAX(x) AS hi, COUNT(*) AS n, AVG(x) AS mean FROM t",
        "SELECT SUM(x) AS total FROM t WHERE k = 1",
        "SELECT COUNT(DISTINCT x) AS n FROM t",
        "SELECT COUNT(*) AS n FROM t HAVING COUNT(*) > 0",
        "SELECT 1 AS one FROM t HAVING COUNT(*) > 0",
        # ... whatever else is selected next to the aggregate
        "SELECT COALESCE(MAX(x), 0) AS mx FROM t",
        "SELECT MAX(x) - MIN(x) AS span FROM t",
        "SELECT CAST(MAX(ts) AS DATE) AS last_day FROM t",
        "SELECT SUM(x) * 1.0 / COUNT(*) AS mean FROM t",
        "SELECT MAX(x) AS mx, 1 AS one FROM t",
        "SELECT k, MAX(x) AS mx FROM t",
        "SELECT MAX(x) + y AS mx FROM t",
        # modifiers that wrap the aggregate
        "SELECT COUNT(*) FILTER (WHERE ok) AS n FROM t",
        "SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY x) AS median FROM t",
        "SELECT ARRAY_AGG(x ORDER BY y) AS xs FROM t",
        "SELECT STRING_AGG(x, ',') AS xs FROM t",
        # the aggregate reads from a join or from another subquery
        "SELECT COUNT(*) AS n FROM t JOIN u ON t.id = u.id",
        "SELECT MAX(x) AS mx FROM (SELECT x FROM t GROUP BY x) s",
        # a row limit of one
        "SELECT x FROM t ORDER BY ts DESC LIMIT 1",
        "SELECT x FROM t LIMIT 1 OFFSET 5",
        "SELECT x FROM t LIMIT 0",
        "SELECT x FROM t FETCH FIRST ROW ONLY",
        "SELECT x FROM t FETCH FIRST 1 ROWS ONLY",
        "SELECT MAX(x) AS mx FROM t GROUP BY k LIMIT 1",
        "SELECT x FROM t UNION ALL SELECT x FROM u LIMIT 1",
        # no FROM clause
        "SELECT 1 AS one",
        "SELECT 0.1 AS rate, 'x' AS label",
        "VALUES (1)",
        # every source returns at most one row
        "SELECT * FROM (SELECT MAX(x) AS mx FROM t) s",
        "SELECT s.mx * 2 AS v FROM (SELECT MAX(x) AS mx FROM t) s, (SELECT 1 AS k) o",
    ],
)
@pytest.mark.parametrize(
    "template",
    [
        "SELECT a.x FROM a CROSS JOIN ({subquery}) m",
        "SELECT a.x FROM a, ({subquery}) m",
        "SELECT a.x FROM ({subquery}) m, a",
        "SELECT a.x FROM a INNER JOIN b ON a.id = b.id CROSS JOIN ({subquery}) m",
    ],
)
def test_cartesian_join_with_single_row_subquery(template: str, subquery: str) -> None:
    """
    R1 ignores a joined subquery that never returns more than one row.
    """
    sql = template.format(subquery=subquery)

    assert analyze_sql(sql, "postgresql", only("R1")).findings == []


@pytest.mark.parametrize(
    "subquery",
    [
        "SELECT x FROM t",
        "SELECT * FROM t",
        # one row per group
        "SELECT MAX(x) AS mx FROM t GROUP BY k",
        "SELECT k, MAX(x) AS mx FROM t GROUP BY k",
        "SELECT k, SUM(x) AS s FROM (SELECT 1 AS k, 2 AS x) v GROUP BY ROLLUP (k)",
        # a window function returns one row per input row
        "SELECT MAX(x) OVER () AS mx FROM t",
        "SELECT COUNT(*) FILTER (WHERE ok) OVER () AS n FROM t",
        # an aggregate inside a scalar subquery doesn't aggregate the outer query
        "SELECT (SELECT MAX(x) FROM t) AS mx FROM u",
        # one row per branch
        "SELECT MAX(x) AS v FROM t UNION ALL SELECT MIN(x) FROM t",
        # a function that isn't known to be an aggregate
        "SELECT my_function(x) AS v FROM t",
        # functions that return many rows per call
        "SELECT generate_series(1, 3) AS g",
        "SELECT unnest(ARRAY[1, 2]) AS v",
        "SELECT MAX(x) AS mx, unnest(ARRAY[1, 2]) AS v FROM t",
        # an unknown function outside the aggregate may be one of them
        "SELECT jsonb_array_elements(jsonb_agg(x)) AS v FROM t",
        # limits that allow more than one row
        "SELECT x FROM t LIMIT 2",
        "SELECT x FROM t LIMIT ALL",
        "SELECT x FROM t ORDER BY x FETCH FIRST 1 ROWS WITH TIES",
        # one of the sources returns many rows
        "SELECT x FROM (SELECT 1 AS x) s, t",
        "VALUES (1), (2)",
    ],
)
@pytest.mark.parametrize(
    "template",
    [
        "SELECT a.x FROM a CROSS JOIN ({subquery}) m",
        "SELECT a.x FROM a, ({subquery}) m",
    ],
)
def test_cartesian_join_with_other_subquery(template: str, subquery: str) -> None:
    """
    R1 still reports subqueries that can return more than one row.
    """
    sql = template.format(subquery=subquery)
    result = analyze_sql(sql, "postgresql", only("R1"))

    assert [finding.detail for finding in result.findings] == [{"tables": ["a", "m"]}]


@pytest.mark.parametrize(
    "sql, engine, reported",
    [
        (
            "SELECT a.x FROM a CROSS JOIN (SELECT TOP 1 x FROM t ORDER BY x) m",
            "mssql",
            False,
        ),
        (
            "SELECT a.x FROM a CROSS JOIN (SELECT TOP 1 PERCENT x FROM t ORDER BY x) m",
            "mssql",
            True,
        ),
        (
            "SELECT a.x FROM a CROSS JOIN "
            "(SELECT TOP 1 WITH TIES x FROM t ORDER BY x) m",
            "mssql",
            True,
        ),
        (
            "SELECT a.x FROM a CROSS JOIN (SELECT x FROM t LIMIT 1) m",
            "clickhousedb",
            False,
        ),
        # one row for each value of `k`
        (
            "SELECT a.x FROM a CROSS JOIN (SELECT x FROM t LIMIT 1 BY k) m",
            "clickhousedb",
            True,
        ),
        ("SELECT a.x FROM a CROSS JOIN (SELECT COUNT(*) AS n FROM t) m", "hive", False),
        (
            "SELECT a.x FROM a CROSS JOIN (SELECT explode(arr) AS v FROM t) m",
            "hive",
            True,
        ),
        # SQLite `MAX(a, b)` is a scalar function, so the subquery has many rows
        (
            "SELECT a.x FROM a CROSS JOIN (SELECT MAX(x, y) AS v FROM t) m",
            "sqlite",
            True,
        ),
        ("SELECT a.x FROM a CROSS JOIN (SELECT MAX(x) AS v FROM t) m", "sqlite", False),
    ],
)
def test_cartesian_join_single_row_by_dialect(
    sql: str,
    engine: str,
    reported: bool,
) -> None:
    """
    Row limits and functions are read with the syntax of each dialect.
    """
    assert bool(analyze_sql(sql, engine, only("R1")).findings) == reported


def test_cartesian_join_single_row_subquery_edge_cases() -> None:
    """
    A single row source only excuses itself.
    """
    # redundant parentheses around the subquery
    assert (
        analyze_sql(
            "SELECT a.x FROM a CROSS JOIN ((SELECT MAX(x) AS mx FROM t)) m",
            "postgresql",
            only("R1"),
        ).findings
        == []
    )

    # other joins of the same query are still checked
    result = analyze_sql(
        "SELECT a.x FROM a, (SELECT MAX(x) AS mx FROM t) m, b",
        "postgresql",
        only("R1"),
    )
    assert [finding.detail for finding in result.findings] == [
        {"tables": ["a", "m", "b"]}
    ]
    assert (
        analyze_sql(
            "SELECT a.x FROM a, (SELECT MAX(x) AS mx FROM t) m, b WHERE a.id = b.id",
            "postgresql",
            only("R1"),
        ).findings
        == []
    )

    # a Cartesian product inside the subquery is still reported
    result = analyze_sql(
        "SELECT a.x FROM a CROSS JOIN (SELECT COUNT(*) AS n FROM b, c) m",
        "postgresql",
        only("R1"),
    )
    assert [finding.detail for finding in result.findings] == [{"tables": ["b", "c"]}]

    # UNPIVOT turns the single row into one row per column
    result = analyze_sql(
        "SELECT a.x FROM a CROSS JOIN (SELECT MAX(p) AS p, MAX(q) AS q FROM t) "
        "UNPIVOT (v FOR k IN (p, q)) u",
        "snowflake",
        only("R1"),
    )
    assert len(result.findings) == 1

    # the tables of a parenthesized join are sources of the query
    result = analyze_sql(
        "SELECT a.x FROM a CROSS JOIN ((SELECT MAX(x) AS mx FROM t) m CROSS JOIN b)",
        "postgresql",
        only("R1"),
    )
    assert [finding.detail for finding in result.findings] == [
        {"tables": ["a", "m", "b"]}
    ]
    result = analyze_sql(
        "SELECT a.x FROM a JOIN (b JOIN c ON b.id = c.id) ON a.id = b.id",
        "postgresql",
        only("R1"),
    )
    assert result.findings == []


@pytest.mark.parametrize(
    "sql",
    [
        "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a CROSS JOIN m",
        "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a, m",
        "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM m CROSS JOIN a",
        "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a CROSS JOIN m AS s",
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t) "
            "SELECT a.x FROM a JOIN b ON a.id = b.id CROSS JOIN m"
        ),
        "WITH m AS (SELECT k, MAX(x) AS mx FROM t) SELECT a.x FROM a, m",
        "WITH m AS (SELECT x FROM t ORDER BY x LIMIT 1) SELECT a.x FROM a, m",
        "WITH v(x) AS (VALUES (1)) SELECT a.x FROM a CROSS JOIN v",
        # the name of a CTE isn't case sensitive
        "WITH M AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a CROSS JOIN m",
        # redundant parentheses
        "WITH m AS ((SELECT MAX(x) AS mx FROM t)) SELECT a.x FROM a CROSS JOIN m",
        "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a CROSS JOIN (m) s",
        # the CTE reads from another CTE
        (
            "WITH u AS (SELECT x FROM t), m AS (SELECT COUNT(*) AS n FROM u) "
            "SELECT u.x FROM u CROSS JOIN m"
        ),
        # a CTE that reads only from single row sources
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t), n AS (SELECT * FROM m) "
            "SELECT a.x FROM a CROSS JOIN n"
        ),
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t), n AS (SELECT mx * 2 AS v FROM m), "
            "o AS (SELECT * FROM n) SELECT a.x FROM o, a"
        ),
        # joined in the body of a CTE that is defined after it
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t), "
            "r AS (SELECT a.x FROM a CROSS JOIN m) SELECT x FROM r WHERE x > 1"
        ),
        # joined in a subquery of the query that defines it
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t) "
            "SELECT x FROM (SELECT a.x FROM a CROSS JOIN m) s WHERE x > 1"
        ),
        # the closest definition wins
        (
            "WITH m AS (SELECT x FROM t) SELECT x FROM "
            "(WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a CROSS JOIN m) s "
            "WHERE x > 1"
        ),
        # next to a recursive CTE
        (
            "WITH RECURSIVE r AS "
            "(SELECT 1 AS n UNION ALL SELECT n + 1 FROM r WHERE n < 5), "
            "m AS (SELECT MAX(n) AS mx FROM r) SELECT r.n FROM r CROSS JOIN m"
        ),
        # in the FROM clause of an UPDATE
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM s) "
            "UPDATE t SET a = m.mx FROM u, m WHERE t.id = u.id"
        ),
    ],
)
def test_cartesian_join_with_single_row_cte(sql: str) -> None:
    """
    R1 ignores a joined CTE that always returns one row, just like a subquery.
    """
    assert analyze_sql(sql, "postgresql", only("R1")).findings == []


@pytest.mark.parametrize(
    "sql, tables",
    [
        # the CTE can return more than one row
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t GROUP BY k) "
            "SELECT a.x FROM a CROSS JOIN m",
            ["a", "m"],
        ),
        (
            "WITH m AS (SELECT MAX(x) AS v FROM t UNION ALL SELECT MIN(x) FROM t) "
            "SELECT a.x FROM a CROSS JOIN m",
            ["a", "m"],
        ),
        (
            "WITH m AS (SELECT x FROM t), n AS (SELECT * FROM m) "
            "SELECT a.x FROM a CROSS JOIN n",
            ["a", "n"],
        ),
        # a qualified name is a table of that schema, not the CTE
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t) "
            "SELECT a.x FROM a CROSS JOIN public.m",
            ["a", "m"],
        ),
        # inside its own body the name of a CTE means the real table
        (
            "WITH m AS (SELECT MAX(a.x) AS mx FROM a CROSS JOIN m) SELECT mx FROM m",
            ["a", "m"],
        ),
        # ... and so does the name of a CTE that is defined later
        (
            "WITH r AS (SELECT a.x FROM a CROSS JOIN m), "
            "m AS (SELECT MAX(x) AS mx FROM t) SELECT x FROM r WHERE x > 1",
            ["a", "m"],
        ),
        # the closest definition wins
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT x FROM "
            "(WITH m AS (SELECT x FROM t) SELECT a.x FROM a CROSS JOIN m) s "
            "WHERE x > 1",
            ["a", "m"],
        ),
    ],
)
def test_cartesian_join_with_other_cte(sql: str, tables: list[str]) -> None:
    """
    R1 still reports joined CTEs that aren't known to return a single row.
    """
    result = analyze_sql(sql, "postgresql", only("R1"))

    assert [finding.detail for finding in result.findings] == [{"tables": tables}]


def test_cartesian_join_single_row_cte_edge_cases() -> None:
    """
    A CTE is only visible in the statement that defines it.
    """
    result = analyze_sql(
        "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT mx FROM m; "
        "SELECT a.x FROM a CROSS JOIN m",
        "postgresql",
        only("R1"),
    )
    assert [
        (finding.statement_index, finding.detail) for finding in result.findings
    ] == [(1, {"tables": ["a", "m"]})]

    # UNPIVOT turns the single row into one row per column
    result = analyze_sql(
        "WITH m AS (SELECT MAX(p) AS p, MAX(q) AS q FROM t) "
        "SELECT a.x FROM a CROSS JOIN m UNPIVOT (v FOR k IN (p, q)) u",
        "snowflake",
        only("R1"),
    )
    assert len(result.findings) == 1


@pytest.mark.parametrize(
    "sql, engine, expected",
    [
        # the target of a T-SQL UPDATE or a MySQL DELETE names an item of FROM
        ("UPDATE o SET o.x = 1 FROM orders AS o WHERE o.flag = 1", "mssql", []),
        (
            "UPDATE t SET t.col = s.col "
            "FROM dbo.target t INNER JOIN dbo.source s ON t.id = s.id",
            "mssql",
            [],
        ),
        (
            "UPDATE orders SET status = c.status "
            "FROM orders JOIN customers c ON orders.cid = c.id",
            "mssql",
            [],
        ),
        (
            "UPDATE orders SET status = c.status "
            "FROM orders o2 JOIN customers c ON o2.cid = c.id",
            "mssql",
            [],
        ),
        (
            "DELETE FROM o USING orders AS o JOIN customers AS c ON o.cid = c.id",
            "mysql",
            [],
        ),
        (
            "UPDATE o SET o.x = 1 FROM orders AS o CROSS JOIN customers c",
            "mssql",
            [["orders", "customers"]],
        ),
        # ... while in PostgreSQL it is a second copy of the table
        (
            "UPDATE orders SET status = 'x' FROM orders o2, customers c "
            "WHERE o2.cid = c.id",
            "postgresql",
            [["orders", "orders"]],
        ),
        # the columns of a subquery inside a condition don't link the tables of
        # the query, even when the subquery happens to connect them (a limitation:
        # telling these apart from anti joins written as `(SELECT COUNT(*) ...) =
        # 0` or from subqueries that read each table on its own isn't possible)
        (
            "SELECT * FROM customers c JOIN orders o "
            "ON o.id = (SELECT max(o2.id) FROM orders o2 WHERE o2.cid = c.id)",
            "postgresql",
            [["customers", "orders"]],
        ),
        (
            "SELECT * FROM customers c LEFT JOIN orders o ON o.id = "
            "(SELECT o2.id FROM orders o2 WHERE o2.customer_id = c.id "
            "ORDER BY o2.created_at DESC LIMIT 1)",
            "mysql",
            [["customers", "orders"]],
        ),
        (
            "SELECT * FROM a, b "
            "WHERE EXISTS (SELECT 1 FROM c WHERE c.a_id = a.id AND c.b_id = b.id)",
            "postgresql",
            [["a", "b"]],
        ),
        (
            "SELECT * FROM a, b "
            "WHERE NOT EXISTS (SELECT 1 FROM c WHERE c.a_id = a.id AND c.b_id = b.id)",
            "postgresql",
            [["a", "b"]],
        ),
        # USING and NATURAL pair with the closest source that may have many rows
        (
            "SELECT * FROM orders o "
            "CROSS JOIN (SELECT max(dt) AS asof FROM snapshots) m "
            "JOIN order_items i USING (order_id)",
            "postgresql",
            [],
        ),
        (
            "SELECT * FROM (SELECT max(dt) AS asof FROM snapshots) m "
            "CROSS JOIN orders o JOIN order_items i USING (order_id)",
            "postgresql",
            [],
        ),
        (
            "SELECT * FROM orders o CROSS JOIN (SELECT 1 AS one) k "
            "NATURAL JOIN order_items i",
            "postgresql",
            [],
        ),
        # an anti join keeps the rows that its condition doesn't match
        (
            "SELECT u.id, p.id FROM users u CROSS JOIN products p "
            "LEFT ANTI JOIN purchases x ON x.user_id = u.id AND x.product_id = p.id",
            "spark",
            [["users", "products"]],
        ),
        (
            "SELECT u.id, p.id FROM users u CROSS JOIN products p "
            "ANTI JOIN purchases x ON x.user_id = u.id AND x.product_id = p.id",
            "duckdb",
            [["users", "products"]],
        ),
        (
            "SELECT u.id, p.id FROM users u CROSS JOIN products p "
            "LEFT SEMI JOIN purchases x ON x.user_id = u.id AND x.product_id = p.id",
            "spark",
            [],
        ),
        # a LEFT or FULL join keeps its left side whole: its condition only links
        # the right side to one source of the left side
        (
            "SELECT * FROM orders o CROSS JOIN customers c "
            "LEFT JOIN regions r ON o.cid = c.id AND r.id = c.rid",
            "postgresql",
            [["orders", "customers"]],
        ),
        (
            "SELECT * FROM orders o CROSS JOIN customers c "
            "FULL JOIN regions r ON o.cid = c.id AND r.id = c.rid",
            "postgresql",
            [["orders", "customers"]],
        ),
        (
            "SELECT * FROM orders o JOIN customers c "
            "LEFT JOIN regions r ON o.cid = c.id AND r.id = c.rid",
            "mysql",
            [["orders", "customers"]],
        ),
        (
            "SELECT * FROM a CROSS JOIN b "
            "LEFT JOIN c ON c.a_id = a.id AND c.b_id = b.id",
            "postgresql",
            [["a", "b"]],
        ),
        (
            "SELECT * FROM a CROSS JOIN b LEFT JOIN LATERAL "
            "(SELECT * FROM x WHERE x.a_id = a.id AND x.b_id = b.id) l ON TRUE",
            "postgresql",
            [["a", "b"]],
        ),
        (
            "SELECT * FROM a LEFT JOIN b ON b.a_id = a.id LEFT JOIN c ON c.b_id = b.id",
            "postgresql",
            [],
        ),
        (
            "SELECT * FROM a JOIN b ON a.id = b.a_id "
            "LEFT JOIN c ON c.a_id = a.id AND c.b_id = b.id",
            "postgresql",
            [],
        ),
        (
            "SELECT * FROM a LEFT JOIN b ON a.id = b.a_id AND a.kind = 'x'",
            "postgresql",
            [],
        ),
        # a RIGHT join drops the rows of the left side that don't match
        (
            "SELECT * FROM a CROSS JOIN b "
            "RIGHT JOIN c ON c.a_id = a.id AND c.b_id = b.id",
            "postgresql",
            [],
        ),
        # the row of the enclosing query is one source, whichever table it is
        (
            "SELECT * FROM a, x WHERE a.id = x.id "
            "AND EXISTS (SELECT 1 FROM b, c WHERE b.k = a.k AND c.k = x.k)",
            "postgresql",
            [],
        ),
        # OR links the sources that every branch connects
        (
            "SELECT * FROM orders o, customers c, regions r "
            "WHERE (o.cid = c.id AND c.region = r.id) "
            "OR (o.cid = c.id AND o.region = r.id)",
            "postgresql",
            [],
        ),
        # more single row sources
        (
            "SELECT * FROM big CROSS JOIN (SELECT sum(count(*)) OVER () AS n FROM t) s",
            "postgresql",
            [],
        ),
        (
            "SELECT * FROM big CROSS JOIN (SELECT x FROM t LIMIT (1)) s",
            "postgresql",
            [],
        ),
        ("SELECT * FROM t CROSS JOIN (SELECT sysdate AS d FROM dual) n", "oracle", []),
        ("SELECT * FROM t CROSS JOIN (SELECT 1 AS one FROM DUAL) n", "mysql", []),
        # names: the reported source comes last, unnamed sources show their SQL
        (
            "SELECT * FROM orders o1 JOIN items i1 ON o1.id = i1.oid, orders o2",
            "postgresql",
            [["orders", "items", "orders"]],
        ),
        ("SELECT * FROM s1.orders, s2.orders", "postgresql", [["orders", "orders"]]),
        (
            "SELECT * FROM t, generate_series(1, 3)",
            "postgresql",
            [["t", "GENERATE_SERIES(1, 3)"]],
        ),
        (
            "SELECT * FROM t, UNNEST(ARRAY[1, 2])",
            "postgresql",
            [["t", "UNNEST(ARRAY[1, 2])"]],
        ),
        ("SELECT * FROM ((a)), b", "postgresql", [["a", "b"]]),
        # --- second round
        # a window function with IGNORE NULLS isn't an aggregate
        (
            "SELECT d.day, s.v FROM ds.calendar d CROSS JOIN (SELECT ts, "
            "LAST_VALUE(price IGNORE NULLS) OVER (ORDER BY ts) AS v FROM ds.prices) s",
            "bigquery",
            [["calendar", "s"]],
        ),
        (
            "SELECT * FROM t CROSS JOIN "
            "(SELECT FIRST_VALUE(x) IGNORE NULLS OVER (ORDER BY ts) AS v FROM u) s",
            "snowflake",
            [["t", "s"]],
        ),
        # an outer join links to a source of the kept side that may have many
        # rows, wherever a single row source is written
        (
            "WITH params AS (SELECT DATE '2024-01-01' AS start_dt) "
            "SELECT c.id, count(o.id) FROM params p CROSS JOIN customers c "
            "LEFT JOIN orders o ON o.customer_id = c.id AND o.created_at >= p.start_dt "
            "GROUP BY c.id",
            "postgresql",
            [],
        ),
        (
            "WITH params AS (SELECT DATE '2024-01-01' AS start_dt) "
            "SELECT c.id, count(o.id) FROM customers c CROSS JOIN params p "
            "LEFT JOIN orders o ON o.customer_id = c.id AND o.created_at >= p.start_dt "
            "GROUP BY c.id",
            "postgresql",
            [],
        ),
        # subqueries that don't link the tables, written in many ways
        (
            "SELECT * FROM users u CROSS JOIN products p WHERE (SELECT COUNT(*) "
            "FROM purchases x WHERE x.user_id = u.id AND x.product_id = p.id) = 0",
            "mysql",
            [["users", "products"]],
        ),
        (
            "SELECT * FROM a, b "
            "WHERE EXISTS (SELECT 1 FROM c WHERE c.a_id = a.id OR c.b_id = b.id)",
            "postgresql",
            [["a", "b"]],
        ),
        (
            "SELECT * FROM a, b "
            "WHERE EXISTS (SELECT 1 FROM c, d WHERE c.a_id = a.id AND d.b_id = b.id)",
            "postgresql",
            [["a", "b"]],
        ),
        # the correlation and the condition of a LEFT JOIN LATERAL together link
        # one source of the left side
        (
            "SELECT * FROM a CROSS JOIN b "
            "LEFT JOIN LATERAL (SELECT * FROM c WHERE c.aid = a.id) l ON l.bid = b.id",
            "postgresql",
            [["a", "b"]],
        ),
        # a RIGHT join keeps its right side whole
        (
            "SELECT * FROM sales x RIGHT JOIN (calendar d CROSS JOIN stores s) "
            "ON x.day = d.day AND x.store_id = s.id",
            "postgresql",
            [["sales", "calendar", "stores"]],
        ),
        (
            "SELECT * FROM a LEFT JOIN (b CROSS JOIN c) ON b.x = a.x AND c.y = a.y",
            "postgresql",
            [],
        ),
        # a target with an alias of its own is a second copy of the table
        (
            "UPDATE orders o SET x = 1 FROM orders, customers c "
            "WHERE orders.cid = c.id",
            "postgresql",
            [["orders", "orders"]],
        ),
        # T-SQL: `dbo.orders` is `orders`
        ("UPDATE dbo.orders SET x = 1 FROM orders o WHERE o.flag = 1", "mssql", []),
        # USING pairs within its FROM item: the comma binds looser than JOIN
        (
            "SELECT * FROM orders o, (SELECT max(dt) AS dt FROM snapshots) m "
            "JOIN balances b USING (dt)",
            "postgresql",
            [["orders", "m", "balances"]],
        ),
        # ... and with the subquery that has the USING column
        (
            "SELECT * FROM accounts a CROSS JOIN "
            "(SELECT max(snapshot_date) AS snapshot_date FROM balances) latest "
            "JOIN balances b USING (snapshot_date)",
            "postgresql",
            [["accounts", "latest", "balances"]],
        ),
    ],
)
def test_cartesian_join_review_cases(
    sql: str,
    engine: str,
    expected: list[list[str]],
) -> None:
    """
    Cases found by a black-box review of R1 (2026-11-25).
    """
    result = analyze_sql(sql, engine, only("R1"))

    assert [finding.detail["tables"] for finding in result.findings] == expected


@pytest.mark.parametrize(
    "sql, engine, tables",
    [
        # the table being changed is a source of the statement
        (
            "UPDATE t SET a = 1 FROM u, v WHERE t.id = u.id",
            "postgresql",
            ["t", "u", "v"],
        ),
        ("UPDATE t SET a = 1 FROM u", "postgresql", ["t", "u"]),
        ("DELETE FROM t USING u", "postgresql", ["t", "u"]),
        ("UPDATE a JOIN b ON TRUE SET a.x = 1", "mysql", ["a", "b"]),
    ],
)
def test_cartesian_join_in_update_and_delete(
    sql: str,
    engine: str,
    tables: list[str],
) -> None:
    """
    UPDATE and DELETE statements are checked like a SELECT.
    """
    result = analyze_sql(sql, engine, only("R1"))

    assert [finding.detail for finding in result.findings] == [{"tables": tables}]


@pytest.mark.parametrize(
    "sql, engine",
    [
        ("UPDATE t SET a = 1 FROM u, v WHERE t.id = u.id AND u.k = v.k", "postgresql"),
        ("DELETE FROM t USING u WHERE t.id = u.id", "postgresql"),
        ("UPDATE a JOIN b ON a.id = b.id SET a.x = b.y", "mysql"),
        ("DELETE a FROM a JOIN b ON a.id = b.id", "mysql"),
        ("UPDATE t SET a = 1", "postgresql"),
    ],
)
def test_cartesian_join_not_in_update_and_delete(sql: str, engine: str) -> None:
    """
    UPDATE and DELETE statements whose sources are linked aren't reported.
    """
    assert analyze_sql(sql, engine, only("R1")).findings == []


# ---------------------------------------------------------------------------
# R2: SELECT without WHERE
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql, tables",
    [
        ("SELECT a FROM t", ["t"]),
        ("SELECT a FROM t ORDER BY a LIMIT 10", ["t"]),
        ("SELECT COUNT(*) FROM t", ["t"]),
        ("SELECT a, SUM(b) FROM s.t GROUP BY a HAVING SUM(b) > 1", ["t"]),
        ("SELECT t.a FROM t JOIN u ON t.id = u.id", ["t"]),
        ("SELECT a FROM t UNION ALL SELECT b FROM u WHERE b > 1", ["t"]),
        ("SELECT a FROM t WHERE a > 1 UNION SELECT b FROM u", ["u"]),
        (
            "SELECT a FROM t UNION SELECT a FROM u UNION SELECT a FROM v",
            ["t", "u", "v"],
        ),
        ("WITH c AS (SELECT a FROM t WHERE a > 1) SELECT a FROM c", ["c"]),
        ("SELECT a FROM (SELECT a FROM t WHERE a > 1) x", ["x"]),
    ],
)
def test_missing_where_detected(sql: str, tables: list[str]) -> None:
    """
    R2 reports a SELECT with a FROM clause and no WHERE clause.
    """
    result = analyze_sql(sql, "postgresql", only("R2"))

    assert rule_ids(result) == ["R2"]
    assert result.findings[0].level == AnalysisLevel.INFO
    assert result.findings[0].detail == {"tables": tables}
    assert result.level == AnalysisLevel.INFO


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "SELECT NOW()",
        "SELECT a FROM t WHERE a > 1",
        "SELECT a FROM t WHERE a IN (SELECT b FROM u)",
        "SELECT a FROM t WHERE a > 1 UNION SELECT b FROM u WHERE b > 1",
        # only the outermost SELECT is checked
        "WITH c AS (SELECT a FROM t) SELECT a FROM c WHERE a > 1",
        "SELECT a FROM (SELECT a FROM t) x WHERE a > 1",
        # not a SELECT statement
        "INSERT INTO t SELECT a FROM u",
        "CREATE TABLE x AS SELECT a FROM t",
        "UPDATE t SET a = 1",
        "DELETE FROM t",
    ],
)
def test_missing_where_not_detected(sql: str) -> None:
    """
    R2 ignores queries without FROM, with WHERE, and non-SELECT statements.
    """
    assert analyze_sql(sql, "postgresql", only("R2")).findings == []


# ---------------------------------------------------------------------------
# R3: SELECT *
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql, engine",
    [
        ("SELECT * FROM t WHERE a = 1", "postgresql"),
        ("SELECT t.* FROM t WHERE a = 1", "postgresql"),
        ("SELECT a, * FROM t WHERE a = 1", "postgresql"),
        ("SELECT DISTINCT * FROM t WHERE a = 1", "postgresql"),
        ("SELECT t.*, u.a FROM t JOIN u ON t.id = u.id WHERE u.a = 1", "postgresql"),
        ("SELECT a FROM t WHERE a = 1 UNION ALL SELECT * FROM u WHERE a = 1", "mysql"),
        ("SELECT * EXCEPT (a) FROM t WHERE b = 1", "bigquery"),
        ("SELECT TOP 10 * FROM t WHERE a = 1", "mssql"),
    ],
)
def test_select_star_detected(sql: str, engine: str) -> None:
    """
    R3 reports a star in the column list, including `t.*`.
    """
    result = analyze_sql(sql, engine, only("R3"))

    assert rule_ids(result) == ["R3"]
    assert result.findings[0].level == AnalysisLevel.INFO
    assert result.findings[0].detail == {}


@pytest.mark.parametrize(
    "sql",
    [
        # the star inside COUNT isn't a column list star
        "SELECT COUNT(*) FROM t",
        "SELECT COUNT(*) AS c, MAX(a) FROM t WHERE a = 1",
        "SELECT a, b FROM t WHERE a = 1",
        "SELECT a * b AS product FROM t",
        # only the outermost SELECT is checked
        "SELECT a FROM t WHERE EXISTS (SELECT * FROM u WHERE u.id = t.id)",
        "WITH c AS (SELECT * FROM t) SELECT a FROM c",
        "SELECT a FROM (SELECT * FROM t) x",
        "INSERT INTO t SELECT * FROM u",
    ],
)
def test_select_star_not_detected(sql: str) -> None:
    """
    R3 ignores stars that aren't in the outermost column list.
    """
    assert analyze_sql(sql, "postgresql", only("R3")).findings == []


# ---------------------------------------------------------------------------
# R4: SELECT without LIMIT
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql, engine",
    [
        ("SELECT a FROM t WHERE a > 1", "postgresql"),
        ("SELECT a FROM t", "mysql"),
        ("SELECT a FROM t UNION SELECT b FROM u", "postgresql"),
        ("SELECT a FROM t ORDER BY a", "sqlite"),
        # a limit inside a CTE doesn't limit the result
        ("WITH c AS (SELECT a FROM t LIMIT 5) SELECT a FROM c", "postgresql"),
        ("SELECT a FROM t LIMIT ALL", "postgresql"),
    ],
)
def test_missing_limit_detected(sql: str, engine: str) -> None:
    """
    R4 reports a SELECT without a row limit when the rule is enabled.
    """
    result = analyze_sql(sql, engine, only("R4"))

    assert rule_ids(result) == ["R4"]
    assert result.findings[0].level == AnalysisLevel.INFO


@pytest.mark.parametrize(
    "sql, engine",
    [
        ("SELECT a FROM t LIMIT 10", "postgresql"),
        ("SELECT a FROM t LIMIT 10 OFFSET 5", "postgresql"),
        ("SELECT a FROM t LIMIT 5, 10", "mysql"),
        ("SELECT TOP 10 a FROM t", "mssql"),
        ("SELECT a FROM t FETCH FIRST 5 ROWS ONLY", "postgresql"),
        ("SELECT a FROM t UNION SELECT b FROM u LIMIT 3", "postgresql"),
        # nothing to limit without a FROM clause
        ("SELECT 1", "postgresql"),
        ("UPDATE t SET a = 1 WHERE id = 1", "postgresql"),
        ("INSERT INTO t SELECT a FROM u", "postgresql"),
    ],
)
def test_missing_limit_not_detected(sql: str, engine: str) -> None:
    """
    R4 ignores limited queries, queries without FROM and non-SELECT statements.
    """
    assert analyze_sql(sql, engine, only("R4")).findings == []


def test_missing_limit_disabled_by_default() -> None:
    """
    R4 is off unless the settings enable it.
    """
    sql = "SELECT a FROM t WHERE a > 1"

    assert analyze_sql(sql, "postgresql").findings == []
    assert rule_ids(analyze_sql(sql, "postgresql", {"R4": {"enabled": True}})) == ["R4"]


# ---------------------------------------------------------------------------
# R5: UPDATE / DELETE without WHERE
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql, engine, operation, tables",
    [
        ("UPDATE t SET a = 1", "postgresql", "UPDATE", ["t"]),
        ("UPDATE s.t SET a = 1, b = 2", "mysql", "UPDATE", ["t"]),
        ("DELETE FROM t", "postgresql", "DELETE", ["t"]),
        ("DELETE FROM t", "sqlite", "DELETE", ["t"]),
        ("DELETE FROM t LIMIT 5", "mysql", "DELETE", ["t"]),
        (
            "WITH d AS (DELETE FROM t RETURNING *) SELECT a FROM d WHERE a > 1",
            "postgresql",
            "DELETE",
            ["t"],
        ),
    ],
)
def test_unconditional_mutation_detected(
    sql: str,
    engine: str,
    operation: str,
    tables: list[str],
) -> None:
    """
    R5 reports UPDATE and DELETE statements without a WHERE clause.
    """
    result = analyze_sql(sql, engine, only("R5"))

    assert rule_ids(result) == ["R5"]
    finding = result.findings[0]
    assert finding.level == AnalysisLevel.DANGER
    assert finding.detail == {"operation": operation, "tables": tables}
    assert finding.message.startswith(operation)


@pytest.mark.parametrize(
    "sql, engine",
    [
        ("UPDATE a JOIN b ON a.id = b.id SET a.x = b.x", "mysql"),
        ("DELETE a FROM a JOIN b ON a.id = b.id", "mysql"),
        ("UPDATE a SET x = b.x FROM a INNER JOIN b ON a.id = b.id", "mssql"),
        ("DELETE a FROM a INNER JOIN b ON a.id = b.id", "mssql"),
    ],
)
def test_unconditional_mutation_not_detected_with_join_condition(
    sql: str,
    engine: str,
) -> None:
    """
    R5 ignores an UPDATE or DELETE that is filtered by a join condition.
    """
    assert analyze_sql(sql, engine, only("R5")).findings == []


@pytest.mark.parametrize(
    "sql",
    [
        # no condition between the two tables at all
        "UPDATE a SET x = b.x FROM b",
        "DELETE FROM a USING b",
        # the join condition belongs to a subquery, not to the UPDATE
        "UPDATE a SET x = (SELECT MAX(y) FROM c JOIN d ON c.id = d.id)",
    ],
)
def test_unconditional_mutation_detected_without_own_join_condition(
    sql: str,
) -> None:
    """
    R5 still reports mutations that no WHERE or join condition restricts.
    """
    assert rule_ids(analyze_sql(sql, "postgresql", only("R5"))) == ["R5"]


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE t SET a = 1 WHERE id = 2",
        "DELETE FROM t WHERE id = 1",
        "UPDATE t SET a = u.a FROM u WHERE t.id = u.id",
        "DELETE FROM t USING u WHERE t.id = u.id",
        # the join condition limits the rows that are changed
        "UPDATE a SET x = b.x FROM a INNER JOIN b ON a.id = b.id",
        "UPDATE a SET x = b.x FROM a JOIN b USING (id)",
        "INSERT INTO t (a) VALUES (1)",
        "INSERT INTO t SELECT a FROM u",
        "INSERT INTO t (id) VALUES (1) ON CONFLICT (id) DO UPDATE SET a = 1",
        "CREATE TABLE x AS SELECT a FROM t",
        "CREATE TABLE x (a INT)",
        "DROP TABLE t",
        "TRUNCATE TABLE t",
        (
            "MERGE INTO t USING s ON t.id = s.id "
            "WHEN MATCHED THEN UPDATE SET a = s.a "
            "WHEN NOT MATCHED THEN INSERT (id) VALUES (s.id)"
        ),
        "SELECT a FROM t",
    ],
)
def test_unconditional_mutation_not_detected(sql: str) -> None:
    """
    R5 ignores mutations with a WHERE clause and other kinds of statements.
    """
    assert analyze_sql(sql, "postgresql", only("R5")).findings == []


# ---------------------------------------------------------------------------
# scripts, settings, levels
# ---------------------------------------------------------------------------


def test_multiple_statements() -> None:
    """
    Every statement is analyzed and findings point to their statement.
    """
    result = analyze_sql(
        """
SELECT a FROM t WHERE a = 1;
SELECT * FROM orders, customers;
DELETE FROM t;
        """,
        "postgresql",
    )

    assert result.statement_count == 3
    assert [(f.rule_id, f.statement_index) for f in result.findings] == [
        ("R1", 1),
        ("R2", 1),
        ("R3", 1),
        ("R5", 2),
    ]
    assert result.level == AnalysisLevel.DANGER


def test_clean_query_has_no_findings() -> None:
    """
    A query that matches no rule has no findings and no level.
    """
    result = analyze_sql(
        "SELECT o.id, c.name FROM orders o JOIN customers c ON o.customer_id = c.id "
        "WHERE o.created_at >= '2024-01-01' LIMIT 100",
        "postgresql",
        ALL_RULES_ON,
    )

    assert result.findings == []
    assert result.level is None
    assert result.to_dict() == {
        "level": None,
        "statement_count": 1,
        "findings": [],
        "explain": None,
    }


@pytest.mark.parametrize("sql", ["", "   ", "-- just a comment", ";"])
def test_empty_script(sql: str) -> None:
    """
    A script without statements is not an error.
    """
    result = analyze_sql(sql, "postgresql", ALL_RULES_ON)

    assert result.statement_count == 0
    assert result.findings == []
    assert result.level is None


def test_overall_level_is_the_highest() -> None:
    """
    The level of the result is the highest level among the findings.
    """
    info = analyze_sql("SELECT * FROM t", "postgresql")
    assert {finding.level for finding in info.findings} == {AnalysisLevel.INFO}
    assert info.level == AnalysisLevel.INFO

    warning = analyze_sql(
        "SELECT * FROM t",
        "postgresql",
        {"R3": {"level": "warning"}},
    )
    assert warning.level == AnalysisLevel.WARNING

    danger = analyze_sql("SELECT * FROM t; DELETE FROM t", "postgresql")
    assert danger.level == AnalysisLevel.DANGER


def test_rule_can_be_disabled() -> None:
    """
    A disabled rule produces no findings; the other rules still run.
    """
    sql = "SELECT * FROM a, b"

    assert rule_ids(analyze_sql(sql, "postgresql")) == ["R1", "R2", "R3"]

    result = analyze_sql(sql, "postgresql", {"R1": {"enabled": False}})
    assert rule_ids(result) == ["R2", "R3"]
    assert result.level == AnalysisLevel.INFO


def test_rule_level_can_be_overridden() -> None:
    """
    The level from the settings replaces the default level of the rule.
    """
    result = analyze_sql(
        "SELECT * FROM a, b",
        "postgresql",
        {
            "R1": {"enabled": True, "level": "warning"},
            "R2": {"enabled": False},
            "R3": {"level": "danger"},
        },
    )

    assert [(f.rule_id, f.level) for f in result.findings] == [
        ("R1", AnalysisLevel.WARNING),
        ("R3", AnalysisLevel.DANGER),
    ]
    assert result.level == AnalysisLevel.DANGER


def test_unknown_settings_are_ignored() -> None:
    """
    Unknown rule IDs and invalid levels fall back to the defaults.
    """
    result = analyze_sql(
        "SELECT * FROM a, b",
        "postgresql",
        {
            "R1": {"level": "catastrophic"},
            "R99": {"enabled": True, "level": "danger"},
        },
    )

    assert [(f.rule_id, f.level) for f in result.findings] == [
        ("R1", AnalysisLevel.DANGER),
        ("R2", AnalysisLevel.INFO),
        ("R3", AnalysisLevel.INFO),
    ]


def test_analyze_script_with_parsed_script() -> None:
    """
    `analyze_script` works on an already parsed script.
    """
    script = SQLScript("SELECT * FROM a, b; SELECT 1", "postgresql")

    result = analyze_script(script)

    assert result.statement_count == 2
    assert rule_ids(result) == ["R1", "R2", "R3"]
    assert analyze_script(script, {"R1": {"enabled": False}}).level == (
        AnalysisLevel.INFO
    )


def test_result_serialization() -> None:
    """
    The serialized result has the shape of the API response.
    """
    result = analyze_sql("SELECT * FROM orders, customers", "postgresql", only("R1"))

    assert result.to_dict() == {
        "level": "danger",
        "statement_count": 1,
        "findings": [
            {
                "rule_id": "R1",
                "level": "danger",
                "statement_index": 0,
                "message": (
                    '"customers" is joined without a join condition, which '
                    "produces a Cartesian product."
                ),
                "detail": {"tables": ["orders", "customers"]},
            }
        ],
        "explain": None,
    }


# ---------------------------------------------------------------------------
# failures must never block the query
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql, engine",
    [
        ("SELECT FROM WHERE", "postgresql"),
        ("SELEC a FROM t", "postgresql"),
        ("SELECT a FROM t WHERE (a = 1", "mysql"),
        ("SELECT 'unterminated FROM t", "sqlite"),
        ("SELECT a FROM t; SELECT FROM WHERE", "postgresql"),
    ],
)
def test_parse_failure(sql: str, engine: str) -> None:
    """
    SQL that can't be parsed gives a single informational PARSE finding.
    """
    result = analyze_sql(sql, engine, ALL_RULES_ON)

    assert rule_ids(result) == [PARSE_RULE_ID]
    finding = result.findings[0]
    assert finding.level == AnalysisLevel.INFO
    assert finding.statement_index == 0
    assert finding.detail["error"]
    assert result.statement_count == 0
    assert result.level == AnalysisLevel.INFO


def test_deeply_nested_query_is_not_an_error() -> None:
    """
    A query that the parser can't handle (too deeply nested) gets a PARSE
    finding instead of an error.
    """
    sql = "SELECT 1"
    for _ in range(200):
        # the query is made of fixed fragments
        sql = "SELECT * FROM (" + sql + ") s"  # noqa: S608

    result = analyze_sql(sql, "postgresql")

    assert rule_ids(result) == [PARSE_RULE_ID]
    assert result.findings[0].detail["error"]


def test_failing_rule_does_not_fail_the_analysis(
    mocker: MockerFixture,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """
    An unexpected error in one rule is logged and the other rules still run.
    """
    mocker.patch.object(
        CartesianJoinRule,
        "check",
        side_effect=RuntimeError("unexpected AST"),
    )

    with caplog.at_level(logging.ERROR, logger="superset.sql.analyze"):
        result = analyze_sql("SELECT * FROM a, b", "postgresql")

    assert rule_ids(result) == ["R2", "R3"]
    assert "Query analysis rule R1 failed" in caplog.text


def test_error_inside_a_rule_does_not_fail_the_analysis(
    mocker: MockerFixture,
) -> None:
    """
    An error deep inside R1, while it compares names, only drops R1.
    """
    mocker.patch(
        "superset.sql.analyze._is_normalized",
        side_effect=RuntimeError("unexpected AST"),
    )

    result = analyze_sql(
        "SELECT * FROM a, b; UPDATE t SET x = 1",
        "postgresql",
        ALL_RULES_ON,
    )

    assert [(f.rule_id, f.statement_index) for f in result.findings] == [
        ("R2", 0),
        ("R3", 0),
        ("R4", 0),
        ("R5", 1),
    ]


def test_analysis_unavailable() -> None:
    """
    The result for a query that wasn't analyzed has one informational finding.
    """
    result = analysis_unavailable("Not analyzed.", "the reason")

    assert result.to_dict() == {
        "level": "info",
        "statement_count": 0,
        "findings": [
            {
                "rule_id": PARSE_RULE_ID,
                "level": "info",
                "statement_index": 0,
                "message": "Not analyzed.",
                "detail": {"error": "the reason"},
            }
        ],
        "explain": None,
    }


def test_non_sqlglot_engine_is_skipped() -> None:
    """
    Kusto KQL isn't parsed by sqlglot, so no rule applies.
    """
    result = analyze_sql("StormEvents | take 10", "kustokql", ALL_RULES_ON)

    assert result.statement_count == 1
    assert result.findings == []


# ---------------------------------------------------------------------------
# engines
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("engine", ["postgresql", "mysql", "sqlite", "base", "unknown"])
def test_same_result_across_engines(engine: str) -> None:
    """
    Standard SQL gets the same findings regardless of the engine.
    """
    result = analyze_sql(
        "SELECT * FROM orders, customers; "
        "SELECT o.id FROM orders o, customers c WHERE o.customer_id = c.id; "
        "UPDATE orders SET status = 'x'",
        engine,
    )

    assert [(f.rule_id, f.statement_index) for f in result.findings] == [
        ("R1", 0),
        ("R2", 0),
        ("R3", 0),
        ("R5", 2),
    ]


@pytest.mark.parametrize(
    "sql, engine, expected",
    [
        # backticks are MySQL identifiers
        ("SELECT * FROM `my table`, `other`", "mysql", ["R1", "R2", "R3"]),
        # ... but not in PostgreSQL, where the query doesn't parse
        ("SELECT * FROM `my table`, `other`", "postgresql", [PARSE_RULE_ID]),
        ('SELECT * FROM "my table", "other"', "postgresql", ["R1", "R2", "R3"]),
        ("SELECT * FROM [my table], [other]", "mssql", ["R1", "R2", "R3"]),
        # MySQL allows JOIN without ON
        ("SELECT a.x FROM a JOIN b WHERE a.x > 1", "mysql", ["R1"]),
        # LIMIT in a DELETE is MySQL syntax
        ("DELETE FROM t ORDER BY id LIMIT 1", "mysql", ["R5"]),
        ("SELECT a FROM t WHERE a = 1 LIMIT 5", "sqlite", []),
    ],
)
def test_engine_specific_syntax(sql: str, engine: str, expected: list[str]) -> None:
    """
    The dialect of the engine is used to parse the query.
    """
    assert rule_ids(analyze_sql(sql, engine)) == expected


def test_finding_is_immutable() -> None:
    """
    Findings are value objects.
    """
    finding = Finding(
        rule_id="R3",
        level=AnalysisLevel.INFO,
        statement_index=0,
        message="message",
    )

    assert finding.detail == {}
    with pytest.raises(AttributeError):
        finding.level = AnalysisLevel.DANGER  # type: ignore[misc]

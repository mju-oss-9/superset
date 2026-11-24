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
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql, engine, tables",
    [
        ("SELECT a.x FROM a, b", "postgresql", ["a", "b"]),
        ("SELECT a.x FROM a CROSS JOIN b", "postgresql", ["a", "b"]),
        ("SELECT a.x FROM a JOIN b", "mysql", ["a", "b"]),
        ("SELECT a.x FROM a INNER JOIN b", "mysql", ["a", "b"]),
        # a filter on a single table doesn't connect the two tables
        ("SELECT a.x FROM a, b WHERE a.x = 1", "postgresql", ["a", "b"]),
        ("SELECT a.x FROM a, b WHERE a.x = a.y", "postgresql", ["a", "b"]),
        # an explicit CROSS JOIN needs a link just like a comma join
        ("SELECT a.x FROM a CROSS JOIN b WHERE a.x = 1", "postgresql", ["a", "b"]),
        ("SELECT a.x FROM a CROSS JOIN b WHERE a.id > b.id", "postgresql", ["a", "b"]),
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
        ("SELECT a.x FROM a, (SELECT 1 AS y) s", "postgresql", ["a", "s"]),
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
        # non-equality conditions aren't join conditions for this rule
        ("SELECT a.x FROM a, b WHERE a.id > b.id", "postgresql", ["a", "b"]),
        ("SELECT a.x FROM a STRAIGHT_JOIN b", "mysql", ["a", "b"]),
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
        ("SELECT a.x FROM a INNER JOIN b ON TRUE", "postgresql"),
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
        # unqualified columns: which table they belong to is unknown
        ("SELECT x FROM a, b WHERE id = other_id", "postgresql"),
        ("SELECT x FROM a, b WHERE a.id = other_id", "postgresql"),
        # expressions around the columns still link the tables
        ("SELECT a.x FROM a, b WHERE CAST(a.id AS TEXT) = LOWER(b.code)", "postgresql"),
        ("SELECT a.x FROM a, b WHERE a.id IS NOT DISTINCT FROM b.id", "postgresql"),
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
        ("SELECT a.x FROM a, generate_series(1, 3) g", "postgresql"),
        ("SELECT t.x FROM t ARRAY JOIN arr AS a", "clickhousedb"),
        ("SELECT t.x FROM tbl t, t.items AS item", "bigquery"),
        ("SELECT a.x FROM a CROSS APPLY fn(a.id) x", "mssql"),
        # a struct field: the qualifier of `e.payload.user_id` is `e`
        ("SELECT 1 FROM users u, events e WHERE e.payload.user_id = u.id", "trino"),
        ("SELECT 1 FROM events e, users u WHERE e.payload.user_id = u.id", "trino"),
        ("SELECT 1 FROM users u, events e WHERE e.payload.user_id = u.id", "bigquery"),
        # two sources with the same name: which one a column means is unknown
        ("SELECT 1 FROM s1.t, s2.t WHERE s1.t.id = s2.t.id", "postgresql"),
        # a column of a table that isn't a source of this query (correlated)
        (
            "SELECT 1 FROM o WHERE EXISTS (SELECT 1 FROM a, b WHERE a.id = o.id)",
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
    Every join without a condition gets its own finding.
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
        ("SELECT a.x FROM a CROSS JOIN (SELECT x FROM t) s", ["R1"]),
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a CROSS JOIN m",
            [],
        ),
        ("WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a, m", []),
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
        "SELECT MAX(x) FROM t",
        "SELECT MAX(x) AS mx FROM t",
        "SELECT MIN(x) AS lo, MAX(x) AS hi, COUNT(*) AS n, AVG(x) AS mean FROM t",
        "SELECT SUM(x) AS total FROM t WHERE k = 1",
        "SELECT COUNT(DISTINCT x) AS n FROM t",
        "SELECT COUNT(*) AS n FROM t HAVING COUNT(*) > 0",
        # expressions made of aggregates only
        "SELECT COALESCE(MAX(x), 0) AS mx FROM t",
        "SELECT MAX(x) - MIN(x) AS span FROM t",
        "SELECT CAST(MAX(ts) AS DATE) AS last_day FROM t",
        "SELECT SUM(x) * 1.0 / COUNT(*) AS mean FROM t",
        # modifiers that wrap the aggregate
        "SELECT COUNT(*) FILTER (WHERE ok) AS n FROM t",
        "SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY x) AS median FROM t",
        "SELECT ARRAY_AGG(x ORDER BY y) AS xs FROM t",
        "SELECT STRING_AGG(x, ',') AS xs FROM t",
        # the aggregate reads from a join or from another subquery
        "SELECT COUNT(*) AS n FROM t JOIN u ON t.id = u.id",
        "SELECT MAX(x) AS mx FROM (SELECT x FROM t GROUP BY x) s",
    ],
)
@pytest.mark.parametrize(
    "template",
    [
        "SELECT a.x FROM a CROSS JOIN ({subquery}) m",
        "SELECT a.x FROM a, ({subquery}) m",
        "SELECT a.x FROM a INNER JOIN b ON a.id = b.id CROSS JOIN ({subquery}) m",
    ],
)
def test_cartesian_join_with_single_row_subquery(template: str, subquery: str) -> None:
    """
    R1 ignores a joined subquery that always returns one row: every selected
    column is an aggregate and there is no GROUP BY.
    """
    sql = template.format(subquery=subquery)

    assert analyze_sql(sql, "postgresql", only("R1")).findings == []


@pytest.mark.parametrize(
    "subquery",
    [
        "SELECT x FROM t",
        "SELECT * FROM t",
        # a single row, but not an aggregate
        "SELECT 1 AS one",
        # one row per group
        "SELECT MAX(x) AS mx FROM t GROUP BY k",
        "SELECT k, MAX(x) AS mx FROM t GROUP BY k",
        # not every selected column is an aggregate
        "SELECT k, MAX(x) AS mx FROM t",
        "SELECT MAX(x) AS mx, 1 AS one FROM t",
        "SELECT MAX(x) + y AS mx FROM t",
        # a window function returns one row per input row
        "SELECT MAX(x) OVER () AS mx FROM t",
        "SELECT COUNT(*) FILTER (WHERE ok) OVER () AS n FROM t",
        # an aggregate inside a scalar subquery doesn't aggregate the outer query
        "SELECT (SELECT MAX(x) FROM t) AS mx FROM u",
        # one row per branch
        "SELECT MAX(x) AS v FROM t UNION ALL SELECT MIN(x) FROM t",
        # a function that isn't known to be an aggregate
        "SELECT my_function(x) AS v FROM t",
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
    R1 still reports subqueries that aren't made of aggregates only, even the
    few that happen to return a single row.
    """
    sql = template.format(subquery=subquery)
    result = analyze_sql(sql, "postgresql", only("R1"))

    assert [finding.detail for finding in result.findings] == [{"tables": ["a", "m"]}]


def test_cartesian_join_single_row_subquery_edge_cases() -> None:
    """
    The single row exception only covers the joined subquery itself.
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

    # only the joined side is checked: a single row source that comes first in
    # the FROM clause doesn't excuse the table that is joined to it
    result = analyze_sql(
        "SELECT a.x FROM (SELECT MAX(x) AS mx FROM t) m CROSS JOIN a",
        "postgresql",
        only("R1"),
    )
    assert [finding.detail for finding in result.findings] == [{"tables": ["m", "a"]}]

    # UNPIVOT turns the single row into one row per column
    result = analyze_sql(
        "SELECT a.x FROM a CROSS JOIN (SELECT MAX(p) AS p, MAX(q) AS q FROM t) "
        "UNPIVOT (v FOR k IN (p, q)) u",
        "snowflake",
        only("R1"),
    )
    assert len(result.findings) == 1

    # a parenthesized join isn't a single row source, whatever it starts with
    result = analyze_sql(
        "SELECT a.x FROM a CROSS JOIN ((SELECT MAX(x) AS mx FROM t) m CROSS JOIN b)",
        "postgresql",
        only("R1"),
    )
    assert len(result.findings) == 2

    # SQLite `MAX(a, b)` is a scalar function, so the subquery has many rows
    result = analyze_sql(
        "SELECT a.x FROM a CROSS JOIN (SELECT MAX(x, y) AS v FROM t) m",
        "sqlite",
        only("R1"),
    )
    assert [finding.detail for finding in result.findings] == [{"tables": ["a", "m"]}]


@pytest.mark.parametrize(
    "sql",
    [
        "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a CROSS JOIN m",
        "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a, m",
        "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM a CROSS JOIN m AS s",
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t) "
            "SELECT a.x FROM a JOIN b ON a.id = b.id CROSS JOIN m"
        ),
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
        ("WITH m AS (SELECT k, MAX(x) AS mx FROM t) SELECT a.x FROM a, m", ["a", "m"]),
        (
            "WITH m AS (SELECT MAX(x) AS v FROM t UNION ALL SELECT MIN(x) FROM t) "
            "SELECT a.x FROM a CROSS JOIN m",
            ["a", "m"],
        ),
        # a CTE that selects everything from a single row CTE isn't followed
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t), n AS (SELECT * FROM m) "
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
        # only the joined side is checked
        (
            "WITH m AS (SELECT MAX(x) AS mx FROM t) SELECT a.x FROM m CROSS JOIN a",
            ["m", "a"],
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


def test_cartesian_join_in_update() -> None:
    """
    Joins in the FROM clause of an UPDATE use the WHERE clause of the UPDATE.
    """
    result = analyze_sql(
        "UPDATE t SET a = 1 FROM u, v WHERE t.id = u.id",
        "postgresql",
        only("R1"),
    )
    assert [finding.detail["tables"] for finding in result.findings] == [["u", "v"]]

    result = analyze_sql(
        "UPDATE t SET a = 1 FROM u, v WHERE t.id = u.id AND u.k = v.k",
        "postgresql",
        only("R1"),
    )
    assert result.findings == []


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


def test_failing_rule_does_not_fail_the_analysis(mocker: MockerFixture) -> None:
    """
    An unexpected error in one rule is skipped and the other rules still run.
    """
    mocker.patch.object(
        CartesianJoinRule,
        "check",
        side_effect=RuntimeError("unexpected AST"),
    )

    result = analyze_sql("SELECT * FROM a, b", "postgresql")

    assert rule_ids(result) == ["R2", "R3"]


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

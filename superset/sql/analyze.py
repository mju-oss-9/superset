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
"""
Static analysis of SQL Lab queries.

A script is split into statements and every enabled rule is applied to each
statement. Rules inspect the sqlglot AST only, so the analysis itself sends
nothing to the analytical database. Each match is reported as a ``Finding``
with one of three levels (info < warning < danger); the level of the whole
script is the highest level among its findings.
"""

from __future__ import annotations

import enum
import functools
import logging
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from typing import Any, TypedDict

from flask_babel import gettext as __
from sqlglot import exp

from superset.exceptions import SupersetParseError
from superset.sql.parse import SQLScript, SQLStatement

logger = logging.getLogger(__name__)

# ``rule_id`` of the single finding returned when the script can't be parsed
PARSE_RULE_ID = "PARSE"

_LEVEL_ORDER = ("info", "warning", "danger")


@functools.total_ordering
class AnalysisLevel(enum.Enum):
    """
    Severity of a finding, ordered as ``INFO < WARNING < DANGER``.
    """

    INFO = "info"
    WARNING = "warning"
    DANGER = "danger"

    @property
    def severity(self) -> int:
        """
        Position of the level in the severity order, starting at 0 for info.
        """
        return _LEVEL_ORDER.index(self.value)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, AnalysisLevel):
            return NotImplemented
        return self.severity < other.severity


class RuleSetting(TypedDict, total=False):
    """
    Per-rule override. Missing keys fall back to the defaults of the rule.
    """

    enabled: bool
    level: str


RuleSettings = dict[str, RuleSetting]


@dataclass(frozen=True)
class Finding:
    """
    A single rule match in one statement of the script.
    """

    rule_id: str
    level: AnalysisLevel
    statement_index: int
    message: str
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize the finding for the API response.
        """
        return {
            "rule_id": self.rule_id,
            "level": self.level.value,
            "statement_index": self.statement_index,
            "message": self.message,
            "detail": self.detail,
        }


@dataclass
class AnalysisResult:
    """
    Outcome of analyzing a script.

    ``explain`` is reserved for the ``EXPLAIN`` integration and is always empty.
    """

    statement_count: int
    findings: list[Finding] = field(default_factory=list)
    explain: dict[str, Any] | None = None

    @property
    def level(self) -> AnalysisLevel | None:
        """
        Highest level among the findings, or ``None`` when there are none.
        """
        return max((finding.level for finding in self.findings), default=None)

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize the result for the API response.
        """
        level = self.level
        return {
            "level": level.value if level else None,
            "statement_count": self.statement_count,
            "findings": [finding.to_dict() for finding in self.findings],
            "explain": self.explain,
        }


def _get_from(node: exp.Expression) -> exp.Expression | None:
    """
    Return the ``FROM`` clause of a query node, if it has one.
    """
    return node.args.get("from_") or node.args.get("from")


def _top_level_selects(node: exp.Expression) -> list[exp.Select]:
    """
    Return the ``SELECT`` nodes that produce the result of a statement.

    For a plain ``SELECT`` this is the statement itself. Set operations
    (``UNION``, ``INTERSECT``, ``EXCEPT``) contribute each of their branches and
    parentheses are unwrapped. CTEs and nested subqueries are not included.
    """
    selects: list[exp.Select] = []
    pending = [node]
    while pending:
        current = pending.pop()
        if isinstance(current, exp.Select):
            selects.append(current)
        elif isinstance(current, exp.SetOperation):
            # pushed in reverse so the left branch is visited first
            pending.extend([current.expression, current.this])
        elif isinstance(current, exp.Subquery):
            pending.append(current.this)
    return selects


def _source_name(source: exp.Expression) -> str:
    """
    Human readable name of a ``FROM``/``JOIN`` source.
    """
    if isinstance(source, exp.Table) and source.name:
        return source.name
    return source.alias_or_name or "(subquery)"


def _unique_nodes(nodes: list[exp.Expression]) -> list[exp.Expression]:
    """
    Remove repeated nodes (the same object) while keeping the original order.
    """
    seen: set[int] = set()
    unique = []
    for node in nodes:
        if id(node) not in seen:
            seen.add(id(node))
            unique.append(node)
    return unique


def _enclosing_query(join: exp.Join) -> exp.Expression | None:
    """
    Return the closest query that owns the join and its ``WHERE`` clause.
    """
    node = join.parent
    while node is not None and not isinstance(
        node, (exp.Select, exp.Update, exp.Delete)
    ):
        node = node.parent
    return node


def _own_joins(query: exp.Expression) -> list[exp.Join]:
    """
    Return the joins of a query, leaving out the joins of nested subqueries.
    """
    return [
        join for join in query.find_all(exp.Join) if _enclosing_query(join) is query
    ]


def _unique(names: list[str]) -> list[str]:
    """
    Remove duplicates while keeping the original order.
    """
    return list(dict.fromkeys(names))


def _is_aggregate_call(node: exp.Expression) -> bool:
    """
    Check if a node is a call to an aggregate function.

    ``COUNT(*) FILTER (WHERE ...)`` and ``... WITHIN GROUP (ORDER BY ...)`` wrap
    the function, so the wrapper is taken as the call.
    """
    if isinstance(node, (exp.Filter, exp.WithinGroup)):
        node = node.this
    if isinstance(node, (exp.Max, exp.Min)) and node.expressions:
        # SQLite `MAX(a, b)` is the scalar function that compares its arguments
        return False
    return isinstance(node, exp.AggFunc)


def _is_aggregate_expression(expression: exp.Expression) -> bool:
    """
    Check if a selected column is computed from aggregate functions only.

    ``MAX(x)``, ``COALESCE(MAX(x), 0)`` and ``MAX(x) - MIN(x)`` qualify. A column
    outside an aggregate, a window function, a nested query and an expression
    without any aggregate don't.
    """
    has_aggregate = False
    for node in expression.walk(prune=_is_aggregate_call):
        if _is_aggregate_call(node):
            has_aggregate = True
        elif isinstance(node, (exp.Column, exp.Window, exp.Query)):
            return False
    return has_aggregate


def _find_cte(table: exp.Table) -> exp.CTE | None:
    """
    Return the CTE that a table name refers to, if it refers to one.

    The closest ``WITH`` clause wins. Inside the body of a CTE only the CTEs
    defined before it are searched. Without ``RECURSIVE`` the name of the CTE
    itself and the names of the ones that follow mean something else there; with
    it, not finding them only means the join is checked like a join to a table.
    """
    # a qualified name is a table of that schema, never a CTE
    if table.db or table.catalog:
        return None

    name = table.name.lower()
    child: exp.Expression = table
    node = table.parent
    while node is not None:
        visible: list[exp.CTE] = []
        if isinstance(node, exp.With):
            # reached from the body of one of the CTEs of this clause
            for cte in node.expressions:
                if cte is child:
                    break
                visible.append(cte)
        else:
            with_ = node.args.get("with_") or node.args.get("with")
            if with_ is not None and with_ is not child:
                visible = with_.expressions

        for cte in visible:
            if cte.alias.lower() == name:
                return cte
        child, node = node, node.parent
    return None


class QueryRule(ABC):
    """
    Base class for static analysis rules.
    """

    rule_id: str
    default_level: AnalysisLevel
    default_enabled: bool = True

    @abstractmethod
    def check(self, statement: SQLStatement, index: int) -> list[Finding]:
        """
        Apply the rule to a statement and return one finding per match.

        :param statement: The parsed statement.
        :param index: Position of the statement in the script, starting at 0.
        """

    def finding(self, index: int, message: str, **detail: Any) -> Finding:
        """
        Build a finding for this rule using its default level.
        """
        return Finding(
            rule_id=self.rule_id,
            level=self.default_level,
            statement_index=index,
            message=message,
            detail=detail,
        )


class CartesianJoinRule(QueryRule):
    """
    R1: a join without a join condition, which produces a Cartesian product.

    Comma joins, ``JOIN`` without ``ON`` and explicit ``CROSS JOIN`` are judged
    alike in every dialect: the join is reported unless an equality predicate
    links the joined table to another one, or the joined subquery or CTE never
    returns more than one row.
    """

    rule_id = "R1"
    default_level = AnalysisLevel.DANGER

    # join methods that pair rows without needing ``ON``/``USING``
    conditionless_methods = {"NATURAL", "POSITIONAL", "ASOF"}

    def check(self, statement: SQLStatement, index: int) -> list[Finding]:
        parsed = statement._parsed  # pylint: disable=protected-access

        findings = []
        for join in parsed.find_all(exp.Join):
            if (
                not self._is_candidate(join)
                or self._is_single_row(join.this)
                or self._is_linked(join)
            ):
                continue

            table = _source_name(join.this)
            tables = _unique(
                [_source_name(source) for source in self._preceding_sources(join)]
                + [table]
            )
            findings.append(
                self.finding(
                    index,
                    __(
                        '"%(table)s" is joined without a join condition, which '
                        "produces a Cartesian product.",
                        table=table,
                    ),
                    tables=tables,
                )
            )
        return findings

    def _is_candidate(self, join: exp.Join) -> bool:
        """
        Check if the join combines two row sources without any join condition.

        Correlated joins (``LATERAL``, ``UNNEST``, table functions, ClickHouse
        ``ARRAY JOIN``) are skipped because they expand rows of the left side
        instead of multiplying two independent tables.
        """
        if join.args.get("on") or join.args.get("using"):
            return False
        if join.args.get("match_condition"):
            return False
        if str(join.args.get("method") or "").upper() in self.conditionless_methods:
            return False

        target = join.this
        if isinstance(target, exp.Table):
            # a function in the FROM clause, eg, `generate_series(1, 3)`
            return isinstance(target.this, exp.Identifier)
        return isinstance(target, (exp.Subquery, exp.Values))

    @staticmethod
    def _is_single_row(source: exp.Expression) -> bool:
        """
        Check if a joined subquery or CTE never returns more than one row.

        That is the case when every selected column is an aggregate and there is
        no ``GROUP BY``, eg, ``(SELECT MAX(x) FROM t)``. Joining it never
        multiplies the rows of the other side. A table name is followed to the
        CTE it refers to.
        """
        query: exp.Expression | None = source
        while isinstance(query, (exp.Subquery, exp.Table)):
            # a parenthesized join or an `UNPIVOT` can return more rows
            if query.args.get("joins") or query.args.get("pivots"):
                return False
            if isinstance(query, exp.Table):
                cte = _find_cte(query)
                query = cte.this if cte else None
            else:
                query = query.this

        if not isinstance(query, exp.Select) or query.args.get("group"):
            return False
        return bool(query.expressions) and all(
            _is_aggregate_expression(expression) for expression in query.expressions
        )

    @staticmethod
    def _preceding_sources(join: exp.Join) -> list[exp.Expression]:
        """
        Return the sources on the left side of the join, in order.
        """
        parent = join.parent
        if parent is None:
            return []

        sources: list[exp.Expression] = []
        if from_ := _get_from(parent):
            sources.append(from_.this)
        elif isinstance(parent, (exp.Table, exp.Subquery)):
            # nested join, eg, `FROM (a CROSS JOIN b)`: joins hang off the table
            sources.append(parent)

        for sibling in parent.args.get("joins") or []:
            if sibling is join:
                break
            sources.append(sibling.this)
        return sources

    def _conditions(self, query: exp.Expression) -> Iterator[exp.Expression]:
        """
        Yield equality predicates of a query: its ``WHERE`` clause and the ``ON``
        clauses of its own joins. Nested subqueries are not searched.
        """
        clauses = [query.args.get("where")]
        clauses.extend(other.args.get("on") for other in _own_joins(query))
        for clause in clauses:
            if clause is None:
                continue
            for node in clause.walk(prune=lambda n: isinstance(n, exp.Select)):
                if isinstance(node, (exp.EQ, exp.NullSafeEQ)):
                    yield node

    @staticmethod
    def _source_keys(query: exp.Expression) -> list[str]:
        """
        Return the names that columns can use to refer to the sources of a query.
        """
        sources: list[exp.Expression] = []
        if from_ := _get_from(query):
            sources.append(from_.this)
        if isinstance(query, (exp.Update, exp.Delete)) and query.this:
            sources.append(query.this)
        for join in _own_joins(query):
            sources.append(join.this)
            # nested join, eg, `FROM (a CROSS JOIN b)`: joins hang off the table
            if isinstance(join.parent, exp.Table):
                sources.append(join.parent)

        keys = [source.alias_or_name.lower() for source in _unique_nodes(sources)]
        return [key for key in keys if key]

    @staticmethod
    def _column_source(column: exp.Column, sources: set[str]) -> str:
        """
        Return the source a column belongs to, or "" when it can't be told.

        The qualifier isn't always in the table part: a struct field such as
        `e.payload.user_id` is parsed with `payload` as its table and `e` as its
        schema.
        """
        for part in (column.table, column.db, column.catalog):
            if part and part.lower() in sources:
                return part.lower()
        return ""

    def _is_linked(self, join: exp.Join) -> bool:
        """
        Check if an equality predicate connects the joined table to another one.

        When there is no way of telling which table a column belongs to (no
        qualifier, or two sources with the same name), any equality between
        columns counts as a link. This favors missing a Cartesian product over
        reporting a false one.
        """
        query = _enclosing_query(join)
        if query is None:
            return False

        keys = self._source_keys(query)
        sources = set(keys)
        joined = join.this.alias_or_name.lower()
        ambiguous = keys.count(joined) > 1

        for condition in self._conditions(query):
            left = {
                self._column_source(column, sources)
                for column in condition.this.find_all(exp.Column)
            }
            right = {
                self._column_source(column, sources)
                for column in condition.expression.find_all(exp.Column)
            }
            if not left or not right:
                continue
            if ambiguous or "" in left or "" in right:
                return True
            if (joined in left and right - {joined}) or (
                joined in right and left - {joined}
            ):
                return True
        return False


class MissingWhereRule(QueryRule):
    """
    R2: a ``SELECT`` that reads from a table without a ``WHERE`` clause.
    """

    rule_id = "R2"
    default_level = AnalysisLevel.INFO

    def check(self, statement: SQLStatement, index: int) -> list[Finding]:
        parsed = statement._parsed  # pylint: disable=protected-access
        sources = [
            from_.this
            for select in _top_level_selects(parsed)
            if (from_ := _get_from(select)) and not select.args.get("where")
        ]
        if not sources:
            return []

        return [
            self.finding(
                index,
                __("The query has no WHERE clause, so every row is read."),
                tables=_unique([_source_name(source) for source in sources]),
            )
        ]


class SelectStarRule(QueryRule):
    """
    R3: ``SELECT *`` (or ``SELECT t.*``) in the column list.
    """

    rule_id = "R3"
    default_level = AnalysisLevel.INFO

    def check(self, statement: SQLStatement, index: int) -> list[Finding]:
        parsed = statement._parsed  # pylint: disable=protected-access
        has_star = any(
            expression.is_star
            for select in _top_level_selects(parsed)
            for expression in select.expressions
        )
        if not has_star:
            return []

        return [
            self.finding(
                index,
                __("SELECT * returns every column. List only the columns you need."),
            )
        ]


class MissingLimitRule(QueryRule):
    """
    R4: a ``SELECT`` that reads from a table without a row limit.
    """

    rule_id = "R4"
    default_level = AnalysisLevel.INFO
    default_enabled = False

    def check(self, statement: SQLStatement, index: int) -> list[Finding]:
        parsed = statement._parsed  # pylint: disable=protected-access
        if not any(_get_from(select) for select in _top_level_selects(parsed)):
            return []

        # `FETCH FIRST n ROWS` limits the result but isn't read by
        # `get_limit_value()`
        if statement.get_limit_value() is not None or isinstance(
            parsed.args.get("limit"), exp.Fetch
        ):
            return []

        return [self.finding(index, __("The query has no LIMIT clause."))]


class UnconditionalMutationRule(QueryRule):
    """
    R5: an ``UPDATE`` or ``DELETE`` without a ``WHERE`` clause.
    """

    rule_id = "R5"
    default_level = AnalysisLevel.DANGER

    def check(self, statement: SQLStatement, index: int) -> list[Finding]:
        parsed = statement._parsed  # pylint: disable=protected-access

        findings = []
        for node in parsed.find_all(exp.Update, exp.Delete):
            # `MERGE ... WHEN MATCHED THEN UPDATE` is filtered by the merge
            # condition and never has a WHERE clause of its own
            if isinstance(node.parent, exp.When) or node.args.get("where"):
                continue

            # `UPDATE a JOIN b ON a.id = b.id SET ...` only changes the rows
            # that match the join condition
            if any(
                join.args.get("on") or join.args.get("using")
                for join in _own_joins(node)
            ):
                continue

            operation = "UPDATE" if isinstance(node, exp.Update) else "DELETE"
            table = _source_name(node.this) if node.this else ""
            findings.append(
                self.finding(
                    index,
                    __(
                        "%(operation)s without a WHERE clause changes every row "
                        "of the table.",
                        operation=operation,
                    ),
                    operation=operation,
                    tables=[table] if table else [],
                )
            )
        return findings


RULES: tuple[QueryRule, ...] = (
    CartesianJoinRule(),
    MissingWhereRule(),
    SelectStarRule(),
    MissingLimitRule(),
    UnconditionalMutationRule(),
)


def _resolve_level(value: Any, default: AnalysisLevel) -> AnalysisLevel:
    """
    Convert a level name from the settings, falling back to the rule default.
    """
    try:
        return AnalysisLevel(value)
    except ValueError:
        return default


def analyze_script(
    script: SQLScript,
    rule_settings: RuleSettings | None = None,
) -> AnalysisResult:
    """
    Apply the enabled rules to every statement of a parsed script.

    :param script: The parsed script.
    :param rule_settings: Overrides keyed by rule ID, eg,
        ``{"R1": {"enabled": False}, "R3": {"level": "warning"}}``.
    """
    settings = rule_settings or {}
    active: list[tuple[QueryRule, AnalysisLevel]] = []
    for rule in RULES:
        setting = settings.get(rule.rule_id) or {}
        if setting.get("enabled", rule.default_enabled):
            level = _resolve_level(setting.get("level"), rule.default_level)
            active.append((rule, level))

    findings: list[Finding] = []
    for index, statement in enumerate(script.statements):
        # engines that aren't parsed by sqlglot (Kusto KQL) have no AST to inspect
        if not isinstance(statement, SQLStatement):
            continue

        for rule, level in active:
            try:
                matches = rule.check(statement, index)
            except Exception:  # pylint: disable=broad-except
                # a rule tripping over an unusual AST must not fail the analysis
                logger.exception("Query analysis rule %s failed", rule.rule_id)
                continue
            findings.extend(replace(match, level=level) for match in matches)

    return AnalysisResult(statement_count=len(script.statements), findings=findings)


def analysis_unavailable(message: str, error: str) -> AnalysisResult:
    """
    Build the result for a query that could not be analyzed.

    It has a single informational ``PARSE`` finding, so the user is told why
    there is no analysis while the query is still free to run.

    :param message: What went wrong, shown to the user.
    :param error: The underlying error, kept in the detail of the finding.
    """
    return AnalysisResult(
        statement_count=0,
        findings=[
            Finding(
                rule_id=PARSE_RULE_ID,
                level=AnalysisLevel.INFO,
                statement_index=0,
                message=message,
                detail={"error": error},
            )
        ],
    )


def analyze_sql(
    sql: str,
    engine: str,
    rule_settings: RuleSettings | None = None,
) -> AnalysisResult:
    """
    Parse and analyze a SQL script.

    SQL that can't be parsed doesn't raise: the result has a single informational
    ``PARSE`` finding instead, so that a failed analysis never blocks execution.

    :param sql: The SQL script, with one or more statements.
    :param engine: The ``engine`` attribute of the DB engine spec.
    :param rule_settings: Overrides keyed by rule ID.
    """
    try:
        script = SQLScript(sql, engine)
    except SupersetParseError as ex:
        return analysis_unavailable(
            __("The query could not be parsed, so it was not analyzed."),
            str(ex),
        )

    return analyze_script(script, rule_settings)

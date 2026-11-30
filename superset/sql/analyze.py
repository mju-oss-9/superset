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
import itertools
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from typing import Any, cast, TypedDict

from flask_babel import gettext as __
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect, Dialects, DialectType
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers

from superset.exceptions import SupersetParseError
from superset.sql.parse import SQLGLOT_DIALECTS, SQLScript, SQLStatement

logger = logging.getLogger(__name__)

# ``rule_id`` of the single finding returned when the script can't be parsed
PARSE_RULE_ID = "PARSE"

_LEVEL_ORDER = ("info", "warning", "danger")

# join kinds whose right side only filters the left side, never adding rows
_FILTERING_JOIN_KINDS = {"SEMI", "ANTI"}

# join methods that pair the rows of both sides without a condition
_PAIRING_JOIN_METHODS = {"NATURAL", "POSITIONAL", "ASOF"}

# outer joins, which keep every row of one side (both for FULL)
_OUTER_SIDES = {"LEFT", "RIGHT", "FULL"}

# nodes that wrap the function of a window, eg, `LAST_VALUE(x) IGNORE NULLS`
_CALL_WRAPPERS = (exp.Filter, exp.WithinGroup, exp.IgnoreNulls, exp.RespectNulls)

# stands for the current row of the queries around a correlated subquery
_ENCLOSING = -1

# functions of a select list that can return many rows for each input row; an
# unknown function might be one of them
_SET_RETURNING = (exp.UDTF, exp.GenerateSeries, exp.Inline, exp.Anonymous)

# conditions that never link two sources
_NEGATIONS = (exp.Not, exp.NEQ, exp.NullSafeNEQ, exp.Xor)

# `GROUP BY` modifiers that add rows of subtotals
_SUBTOTALS = ("rollup", "cube", "grouping_sets", "totals")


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


def _source_name(source: exp.Expression, dialect: DialectType = None) -> str:
    """
    Human readable name of a ``FROM``/``JOIN`` source.

    A table is named after the table, other sources after their alias. A
    function or ``VALUES`` without an alias is shown as SQL of the dialect.
    """
    # parentheses around a table, eg, `((orders))`
    while (
        isinstance(source, exp.Subquery)
        and not source.alias
        and isinstance(source.this, (exp.Subquery, exp.Table))
    ):
        source = source.this
    if isinstance(source, exp.Table) and isinstance(source.this, exp.Identifier):
        return source.name
    if name := source.alias_or_name:
        return name
    if isinstance(source, exp.Query):
        return "(subquery)"
    text = source.sql(dialect=dialect)
    return text if len(text) <= 40 else f"{text[:39]}…"


def _enclosing_query(node: exp.Expression) -> exp.Expression | None:
    """
    Return the closest query around a node: a ``SELECT``, ``UPDATE`` or
    ``DELETE``, which owns its joins and its ``WHERE`` clause.
    """
    parent = node.parent
    while parent is not None and not isinstance(
        parent, (exp.Select, exp.Update, exp.Delete)
    ):
        parent = parent.parent
    return parent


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


def _is_within(node: exp.Expression | None, ancestor: exp.Expression) -> bool:
    """
    Check if a node is the ancestor or one of its descendants.
    """
    while node is not None:
        if node is ancestor:
            return True
        node = node.parent
    return False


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


def _has_aggregate(select: exp.Select) -> bool:
    """
    Check if the select list or ``HAVING`` calls an aggregate function.

    The function of a window, eg, ``MAX(x) OVER ()``, doesn't aggregate the
    query, but an aggregate in its arguments does: ``SUM(COUNT(*)) OVER ()``.
    Nested queries aren't looked into.
    """
    having = select.args.get("having")
    windowed: set[int] = set()
    for expression in [*select.expressions, *([having] if having else [])]:
        # a window is reached before the function that it wraps
        for node in expression.walk(prune=lambda node: isinstance(node, exp.Query)):
            if isinstance(node, exp.Window):
                call = node.this
                while isinstance(call, _CALL_WRAPPERS):
                    windowed.add(id(call))
                    call = call.this
                windowed.add(id(call))
            elif id(node) not in windowed and _is_aggregate_call(node):
                return True
    return False


def _has_set_returning(select: exp.Select) -> bool:
    """
    Check if the select list calls a function that can return many rows, like
    ``generate_series()`` or ``UNNEST()``. An unknown function might.
    """
    return any(
        isinstance(node, _SET_RETURNING)
        for expression in select.expressions
        for node in expression.walk(
            prune=lambda node: isinstance(node, (exp.Window, exp.Query))
            or _is_aggregate_call(node)
        )
    )


def _limited_to_one_row(query: exp.Expression) -> bool:
    """
    Check if a query ends with a row limit of one (or zero).

    ``LIMIT 1``, ``TOP 1`` and ``FETCH FIRST ROW ONLY`` qualify. ``PERCENT``,
    ``WITH TIES`` and ClickHouse ``LIMIT 1 BY`` (one row per group) don't.
    """
    limit = query.args.get("limit")
    if isinstance(limit, exp.Limit) and not limit.expressions:
        count = limit.expression
    elif isinstance(limit, exp.Fetch):
        # `FETCH FIRST ROW ONLY` has no count
        count = limit.args.get("count") or exp.Literal.number(1)
    else:
        return False

    options = limit.args.get("limit_options")
    if options and (options.args.get("percent") or options.args.get("with_ties")):
        return False
    if isinstance(count, exp.Expression):
        # `LIMIT (1)`
        count = count.unnest()
    return isinstance(count, exp.Literal) and count.is_int and int(count.name) <= 1


def _is_dual(table: exp.Table) -> bool:
    """
    Check if a table is ``DUAL``, the single row table of Oracle and MySQL.
    """
    return (
        isinstance(table.this, exp.Identifier)
        and not table.db
        and table.name.upper() == "DUAL"
    )


def _is_correlated(source: exp.Expression) -> bool:
    """
    Check if a source expands the rows of other sources: a ``LATERAL`` join,
    ``UNNEST``, a table function or a ClickHouse ``ARRAY JOIN``.
    """
    if isinstance(source, exp.Table):
        return not isinstance(source.this, exp.Identifier)
    return not isinstance(source, (exp.Subquery, exp.Values))


def _pairs(groups: list[set[int]]) -> set[frozenset[int]]:
    """
    Return the pairs of sources that a list of groups connects, directly or
    through other sources.
    """
    connected: list[set[int]] = []
    for group in groups:
        overlapping = [component for component in connected if component & group]
        connected = [component for component in connected if not component & group]
        connected.append(set(group).union(*overlapping))
    return {
        frozenset(pair)
        for component in connected
        for pair in itertools.combinations(sorted(component), 2)
    }


def _combines_sources(statement: exp.Expression) -> bool:
    """
    Check if a statement reads from more than one source anywhere: a join, a
    ``LATERAL`` or the ``FROM``/``USING`` clause of an ``UPDATE``/``DELETE``.
    """
    return statement.find(exp.Join, exp.Lateral) is not None or any(
        _get_from(node) is not None or node.args.get("using")
        for node in statement.find_all(exp.Update, exp.Delete)
    )


def _is_normalized(tree: exp.Expression, dialect: Dialect) -> bool:
    """
    Check if normalizing the identifiers for the dialect would leave every name
    unchanged.

    Each identifier is normalized on its own, without the context that a few
    dialects (BigQuery) use to keep some names as they are. Without it the
    check can only fail more often, never wrongly succeed.
    """
    names = {(node.this, node.quoted) for node in tree.find_all(exp.Identifier)}
    return all(
        dialect.normalize_identifier(exp.Identifier(this=name, quoted=quoted)).this
        == name
        for name, quoted in names
    )


def _find_cte(table: exp.Table) -> exp.CTE | None:
    """
    Return the CTE that a table name refers to, if it refers to one.

    The closest ``WITH`` clause wins. Inside the body of a CTE only the CTEs
    defined before it are searched. Without ``RECURSIVE`` the name of the CTE
    itself and the names of the ones that follow mean something else there; with
    it, not finding them only means the join is checked like a join to a table.

    Names are compared as they are: the identifiers of the AST must be
    normalized for the dialect first.
    """
    # a qualified name is a table of that schema and a function isn't a CTE
    if table.db or table.catalog or not isinstance(table.this, exp.Identifier):
        return None

    name = table.name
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
            if cte.alias == name:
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


@dataclass
class _Block:
    """
    The row sources of a ``SELECT``, ``UPDATE`` or ``DELETE``.
    """

    # in the order they are written
    sources: list[exp.Expression] = field(default_factory=list)
    # the names that columns use to refer to the sources
    names: dict[str, list[exp.Expression]] = field(default_factory=dict)
    # the `WHERE` clause and the conditions of inner and semi joins
    conditions: list[exp.Expression] = field(default_factory=list)
    # outer joins: the position of their first source, their sources, their
    # conditions and their side
    outer_joins: list[tuple[int, list[exp.Expression], list[exp.Expression], str]] = (
        field(default_factory=list)
    )
    # sources paired by `USING`, `NATURAL JOIN` and similar joins: the position
    # of the last source before the join, of the first one it joins, and the
    # `USING` columns
    paired: list[tuple[int, int, list[str]]] = field(default_factory=list)
    # positions where a comma starts a new item of the `FROM` clause
    items: set[int] = field(default_factory=set)
    # ids of the sources of semi and anti joins, which never add rows
    filters: set[int] = field(default_factory=set)

    def add(self, source: exp.Expression) -> None:
        """
        Add a source and the sources joined to it.

        A parenthesized join, eg, ``(b JOIN c ON ...)``, isn't a source: its
        tables are.
        """
        inner = source.this
        if (
            isinstance(source, exp.Subquery)
            and isinstance(inner, (exp.Table, exp.Subquery))
            and inner.args.get("joins")
        ):
            self.add(inner)
            return

        self.sources.append(source)
        if name := source.alias_or_name:
            self.names.setdefault(name, []).append(source)
        # the joins of a parenthesized join hang off its first source
        for join in source.args.get("joins") or []:
            self.join(join)

    def join(self, join: exp.Join) -> None:
        """
        Add the sources of a join and what the join tells about them.
        """
        previous = len(self.sources) - 1
        start = len(self.sources)
        self.add(join.this)
        joined = self.sources[start:]

        conditions = [
            condition
            for key in ("on", "match_condition")
            if (condition := join.args.get(key)) is not None
        ]
        kind = str(join.args.get("kind") or "").upper()
        side = str(join.args.get("side") or "").upper()
        method = str(join.args.get("method") or "").upper()
        using = [column.name for column in join.args.get("using") or []]
        if not (kind or side or method or using or conditions):
            # a comma, which binds looser than JOIN
            self.items.add(start)

        if kind in _FILTERING_JOIN_KINDS:
            self.filters.update(id(source) for source in joined)
            # an anti join keeps the rows that its condition doesn't match
            self.conditions.extend(conditions if kind == "SEMI" else [])
        elif side in _OUTER_SIDES:
            self.outer_joins.append((start, joined, conditions, side))
        else:
            self.conditions.extend(conditions)

        if previous >= 0 and (using or method in _PAIRING_JOIN_METHODS):
            self.paired.append((previous, start, using))


@dataclass
class _Links:
    """
    The sources that a condition links, by id.

    A condition with a column whose source is unknown adds a guess: the source
    it does know (``None`` if none) is taken to be linked to one other group.
    """

    groups: list[set[int]] = field(default_factory=list)
    guesses: list[int | None] = field(default_factory=list)


class _Groups:
    """
    Groups of linked sources, by id.
    """

    def __init__(self) -> None:
        self._parents: dict[int, int] = {}

    def find(self, key: int) -> int:
        """
        Return the id that stands for the group of a source.
        """
        while (parent := self._parents.get(key, key)) != key:
            key = parent
        return key

    def link(self, key: int, *others: int) -> None:
        """
        Merge the groups of the given sources.
        """
        for other in others:
            if (root := self.find(other)) != (target := self.find(key)):
                self._parents[root] = target

    def leaders(
        self,
        sources: list[exp.Expression],
        positions: list[int],
    ) -> dict[int, int]:
        """
        Return the first of the positions in each group, keyed by group.

        The positions must be sorted, so that groups come in the order of their
        first source.
        """
        first: dict[int, int] = {}
        for position in positions:
            first.setdefault(self.find(id(sources[position])), position)
        return first


class _ProductAnalysis:
    """
    The R1 analysis of one statement.

    Names are compared after normalizing the identifiers for the dialect, so
    that they follow its rules for case and quotes. When that would change a
    name, the analysis runs on a normalized copy of the AST. Findings use the
    names as they are written.
    """

    def __init__(self, parsed: exp.Expression, engine: str) -> None:
        # the mapping mixes `Dialects` members and dialect classes
        dialect_type = cast(DialectType, SQLGLOT_DIALECTS.get(engine))
        dialect = Dialect.get_or_raise(dialect_type)
        self._dialect = dialect
        self._tsql = dialect_type == Dialects.TSQL
        self._parsed = parsed
        self.tree = (
            parsed
            if _is_normalized(parsed, dialect)
            else normalize_identifiers(parsed.copy(), dialect=dialect)
        )
        self._has_ctes = self.tree.find(exp.CTE) is not None
        self._originals: dict[int, exp.Expression] = {}
        self._blocks: dict[int, _Block] = {}
        self._one_row: dict[int, bool] = {}

    def name(self, source: exp.Expression) -> str:
        """
        Return the name of a source as it is written in the query.
        """
        if self.tree is not self._parsed and not self._originals:
            self._originals = {
                id(node): original
                for node, original in zip(
                    self.tree.walk(), self._parsed.walk(), strict=True
                )
            }
        return _source_name(self._originals.get(id(source), source), self._dialect)

    def block(self, query: exp.Expression) -> _Block:
        """
        Collect the sources of a ``SELECT``, ``UPDATE`` or ``DELETE``.
        """
        if (block := self._blocks.get(id(query))) is not None:
            return block
        block = self._blocks[id(query)] = _Block()

        target = query.this if isinstance(query, (exp.Update, exp.Delete)) else None
        if target is not None and not self._names_from_item(target, query):
            block.add(target)
        if (from_ := _get_from(query)) is not None:
            block.add(from_.this)
        for source in query.args.get("using") or []:
            block.add(source)
        for join in query.args.get("joins") or []:
            block.join(join)
        # Hive `LATERAL VIEW`
        for lateral in query.args.get("laterals") or []:
            block.add(lateral)
        if (where := query.args.get("where")) is not None:
            block.conditions.append(where.this)
        return block

    def _names_from_item(self, target: exp.Expression, query: exp.Expression) -> bool:
        """
        Check if the target of an ``UPDATE`` or ``DELETE`` is a source of its own
        ``FROM`` or ``USING`` clause rather than a table of its own.

        That is the case when it is the alias of a source (T-SQL ``UPDATE o ...
        FROM orders o``, MySQL ``DELETE FROM o USING orders o``), or the name of
        a source written without an alias. T-SQL also matches an aliased table
        by its name. A target with an alias of its own, and PostgreSQL ``UPDATE
        t ... FROM t AS t2``, are a second copy of the table.
        """
        if (
            not isinstance(target, exp.Table)
            or not isinstance(target.this, exp.Identifier)
            or target.alias
        ):
            return False

        items = _Block()
        if (from_ := _get_from(query)) is not None:
            items.add(from_.this)
        for source in query.args.get("using") or []:
            items.add(source)

        for source in items.sources:
            if not isinstance(source, exp.Table):
                continue
            # `dbo.orders` and `orders` are taken to be the same table
            same_table = source.name == target.name and (
                not target.db or not source.db or source.db == target.db
            )
            if (source.alias and not target.db and source.alias == target.name) or (
                same_table and (self._tsql or not source.alias)
            ):
                return True
        return False

    def at_most_one_row(self, source: exp.Expression) -> bool:
        """
        Check if a source never returns more than one row.

        A source is taken to return many rows unless this can be proven.
        """
        key = id(source)
        if key not in self._one_row:
            # reads `False` if the source is reached again while it is checked
            self._one_row[key] = False
            self._one_row[key] = self._prove_one_row(source)
        return self._one_row[key]

    def _prove_one_row(self, source: exp.Expression) -> bool:
        if source.args.get("pivots"):
            # UNPIVOT turns a row into many
            return False
        if isinstance(source, exp.Table):
            # a CTE is checked through its body; tables and functions have rows,
            # except Oracle's `DUAL`
            cte = _find_cte(source) if self._has_ctes else None
            if cte is not None:
                return self.at_most_one_row(cte.this)
            return _is_dual(source)
        if isinstance(source, exp.Lateral):
            return isinstance(source.this, exp.Subquery) and self.at_most_one_row(
                source.this
            )
        if isinstance(source, exp.Values):
            return len(source.expressions) <= 1
        if not isinstance(source, exp.Query):
            # UNNEST, a table function, the expression of an ARRAY JOIN
            return False
        if _limited_to_one_row(source):
            return True
        if isinstance(source, exp.Subquery):
            return self.at_most_one_row(source.this)
        # a set operation returns the rows of all its branches
        return isinstance(source, exp.Select) and self._select_one_row(source)

    def _select_one_row(self, select: exp.Select) -> bool:
        """
        Check if a ``SELECT`` never returns more than one row.

        That's the case of an aggregate without ``GROUP BY``, and of a query
        whose sources all return at most one row, unless the select list calls a
        function that returns many rows.
        """
        if _has_set_returning(select):
            return False
        group = select.args.get("group")
        if group is None and _has_aggregate(select):
            return True
        if select.args.get("connect") or (
            group is not None and any(group.args.get(key) for key in _SUBTOTALS)
        ):
            # `CONNECT BY` and subtotals add rows
            return False
        block = self.block(select)
        return all(
            id(source) in block.filters or self.at_most_one_row(source)
            for source in block.sources
        )

    def unlinked(self, query: exp.Expression) -> list[int]:
        """
        Return the positions of the sources to report in a query.

        The sources that may return many rows are grouped by what links them,
        directly or through other sources. The first source of every group but
        the first one is reported.
        """
        block = self.block(query)
        if len(block.sources) < 2:
            return []
        many = [
            position
            for position, source in enumerate(block.sources)
            if id(source) not in block.filters and not self.at_most_one_row(source)
        ]
        if len(many) < 2:
            return []

        groups = _Groups()
        for known in self._link(block, query, groups):
            # a guess links the group of the source it knows to the first other
            # group, or the first two groups when it knows none
            roots = list(groups.leaders(block.sources, many))
            if known is None:
                groups.link(*roots[:2])
            else:
                own = groups.find(known)
                groups.link(own, *[root for root in roots if root != own][:1])
        return list(groups.leaders(block.sources, many).values())[1:]

    def _link(
        self,
        block: _Block,
        query: exp.Expression,
        groups: _Groups,
    ) -> list[int | None]:
        """
        Merge the groups of the sources that the query links: by conditions, by
        ``USING`` and similar joins, and by correlated sources that read the
        columns of another source.

        Returns the guesses left by columns whose source is unknown.
        """
        guesses: list[int | None] = []
        for condition in block.conditions:
            links = self._links(condition, query)
            for group in links.groups:
                groups.link(*group)
            guesses.extend(links.guesses)
        for outer_join in block.outer_joins:
            guesses.extend(self._attach(block, outer_join, query, groups))
        for previous, start, using in block.paired:
            groups.link(
                id(self._left_neighbor(block, previous, using)),
                id(block.sources[start]),
            )

        # the right side of a LEFT or FULL join is linked by `_attach`
        attached = {
            id(source)
            for _, joined, _, side in block.outer_joins
            if side != "RIGHT"
            for source in joined
        }
        for source in filter(_is_correlated, block.sources):
            if id(source) in attached:
                continue
            owners, unknown = self._dependencies(source, query, nested=True)
            owners.discard(id(source))
            groups.link(id(source), *owners)
            if unknown and not owners:
                guesses.append(id(source))
        return guesses

    def _attach(
        self,
        block: _Block,
        outer_join: tuple[int, list[exp.Expression], list[exp.Expression], str],
        query: exp.Expression,
        groups: _Groups,
    ) -> list[int | None]:
        """
        Link the two sides of an outer join.

        The preserved side (the left side of a LEFT or FULL join, the right side
        of a RIGHT join) keeps every row whatever the condition says, so the
        condition can't link its sources to each other: the sources of the other
        side are linked to one source of it. Returns the guesses.
        """
        start, joined, conditions, side = outer_join
        preserved = {
            id(source)
            for source in (joined if side == "RIGHT" else block.sources[:start])
        }
        links = self._outer_links(joined, conditions, side, query)

        anchors: set[int] = set()
        touched: set[int] = set()
        for group in links.groups:
            if len(free := group - preserved) > 1:
                groups.link(*free)
            if free and (kept := group & preserved):
                touched.update(free)
                anchors.update(kept)
        if anchors:
            groups.link(self._anchor(block, anchors), *touched)
        return links.guesses

    def _outer_links(
        self,
        joined: list[exp.Expression],
        conditions: list[exp.Expression],
        side: str,
        query: exp.Expression,
    ) -> _Links:
        """
        Find what the condition of an outer join links, together with the
        correlation of its joined side (``LEFT JOIN LATERAL`` and the like).
        """
        links = _Links()
        for condition in conditions:
            found = self._links(condition, query)
            links.groups.extend(found.groups)
            if found.guesses:
                # a column whose source is unknown may link the joined side
                links.guesses.append(id(joined[0]))
        for source in filter(_is_correlated, joined if side != "RIGHT" else []):
            owners, unknown = self._dependencies(source, query, nested=True)
            owners.discard(id(source))
            links.groups.append(owners | {id(source)})
            if unknown and not owners:
                links.guesses.append(id(source))
        return links

    def _anchor(self, block: _Block, keys: set[int]) -> int:
        """
        Return the source that the other side of an outer join is linked to: the
        first written one that may have many rows, otherwise the first one.
        """
        positions = {
            id(source): position for position, source in enumerate(block.sources)
        }

        def order(key: int) -> tuple[int, int]:
            if (position := positions.get(key)) is None:
                # the enclosing row
                return 2, 0
            source = block.sources[position]
            one_row = key in block.filters or self.at_most_one_row(source)
            return int(one_row), position

        return min(keys, key=order)

    def _left_neighbor(
        self,
        block: _Block,
        position: int,
        using: list[str],
    ) -> exp.Expression:
        """
        Return the source that a ``USING`` or ``NATURAL`` join pairs with.

        Only the sources of the same ``FROM`` item count, since a comma binds
        looser than ``JOIN``. A subquery or CTE whose known columns include the
        ``USING`` columns wins. Otherwise it's the closest source that may have
        many rows, so that a single row source written in between doesn't
        change the pairing.
        """
        first = max((item for item in block.items if item <= position), default=0)
        candidates = block.sources[first : position + 1][::-1]
        for source in candidates if using else []:
            if set(using) <= self._output_names(source):
                return source
        for source in candidates:
            if id(source) not in block.filters and not self.at_most_one_row(source):
                return source
        return block.sources[position]

    def _output_names(self, source: exp.Expression) -> set[str]:
        """
        Return the names of the columns of a subquery or CTE, when they are known.
        """
        body: exp.Expression | None = source.this
        alias = source.args.get("alias")
        if isinstance(source, exp.Table):
            cte = _find_cte(source) if self._has_ctes else None
            if cte is None:
                return set()
            body, alias = cte.this, cte.args.get("alias")
        if alias is not None and alias.columns:
            return {column.name for column in alias.columns}
        if isinstance(source, (exp.Table, exp.Subquery)) and isinstance(
            body, exp.Query
        ):
            return set(body.named_selects)
        return set()

    def _links(self, condition: exp.Expression, query: exp.Expression) -> _Links:
        """
        Find the sources that a condition links.

        A condition links the sources whose columns it uses; the columns of a
        subquery inside it don't count. ``AND`` keeps the links of both sides,
        ``OR`` only those that every branch makes, and negations link nothing.
        """
        condition = condition.unnest()
        if isinstance(condition, exp.And):
            left = self._links(condition.left, query)
            right = self._links(condition.right, query)
            return _Links(left.groups + right.groups, left.guesses + right.guesses)
        if isinstance(condition, exp.Or):
            left = self._links(condition.left, query)
            right = self._links(condition.right, query)
            common = _pairs(left.groups) & _pairs(right.groups)
            return _Links(groups=[set(pair) for pair in common])
        if isinstance(condition, _NEGATIONS):
            return _Links()

        owners, unknown = self._dependencies(condition, query)
        if len(owners) > 1:
            return _Links(groups=[owners])
        if unknown and len(owners) + unknown > 1:
            return _Links(guesses=[next(iter(owners), None)])
        return _Links()

    def _dependencies(
        self,
        expression: exp.Expression,
        query: exp.Expression,
        nested: bool = False,
    ) -> tuple[set[int], int]:
        """
        Find the sources of a query whose columns an expression reads.

        Columns inside a nested query count only when ``nested`` is set, which is
        for a ``LATERAL`` subquery: then they count when they refer to the query
        (a correlated reference). The columns of the queries around the query
        all stand for one source, ``_ENCLOSING``: their current row, which is
        fixed while the query runs. Returns the ids, and how many columns of the
        query can't be told apart.
        """
        owners: set[int] = set()
        unknown = 0
        for column in expression.find_all(exp.Column):
            scope = _enclosing_query(column)
            if scope is not query and not nested:
                continue
            found = self._owner(column, scope) if scope is not None else None
            if found is None:
                unknown += scope is query
            elif found[0] is query:
                owners.add(id(found[1]))
            elif _is_within(query, found[0]):
                owners.add(_ENCLOSING)
        return owners, unknown

    def _owner(
        self,
        column: exp.Column,
        query: exp.Expression,
    ) -> tuple[exp.Expression, exp.Expression] | None:
        """
        Find the query and the source that a qualified column belongs to.

        The sources of the query come first, then those of the queries around
        it. The qualifier can also be the first part of a struct field, eg, ``e``
        in ``e.payload.user_id``. Returns ``None`` when it can't be told: no
        qualifier, a qualifier that names two sources, or one that names none.
        """
        if not column.table:
            return None

        qualifiers = [column.table, column.db, column.catalog]
        scope: exp.Expression | None = query
        while scope is not None:
            names = self.block(scope).names
            for position, qualifier in enumerate(qualifiers):
                candidates = names.get(qualifier, []) if qualifier else []
                if position == 0 and len(candidates) > 1 and column.db:
                    # `s1.t.id` with the sources `s1.t` and `s2.t`
                    candidates = [
                        candidate
                        for candidate in candidates
                        if isinstance(candidate, exp.Table)
                        and not candidate.alias
                        and candidate.db == column.db
                    ]
                if len(candidates) == 1:
                    return scope, candidates[0]
                if candidates:
                    return None
            scope = _enclosing_query(scope)
        return None


class CartesianJoinRule(QueryRule):
    """
    R1: a query that multiplies the rows of sources that nothing links.

    Every ``SELECT``, ``UPDATE`` and ``DELETE`` is checked on its own, in two
    steps:

    1. A source (table, subquery, CTE, table function) that provably returns at
       most one row is set aside: it can't multiply the others.
    2. The other sources are grouped by the conditions that use the columns of
       two of them. More than one group is a Cartesian product. An outer join
       keeps one side whole, so its condition links the other side to one
       source of that side, never two of its sources to each other.

    The order of the sources and the inner join syntax (comma, ``CROSS JOIN``,
    ``JOIN ... ON``) don't change the outcome.
    """

    rule_id = "R1"
    default_level = AnalysisLevel.DANGER

    def check(self, statement: SQLStatement, index: int) -> list[Finding]:
        parsed = statement._parsed  # pylint: disable=protected-access
        if not _combines_sources(parsed):
            return []

        analysis = _ProductAnalysis(parsed, statement.engine)
        findings = []
        for query in analysis.tree.find_all(exp.Select, exp.Update, exp.Delete):
            sources = analysis.block(query).sources
            for position in analysis.unlinked(query):
                names = [analysis.name(source) for source in sources[: position + 1]]
                findings.append(
                    self.finding(
                        index,
                        __(
                            '"%(table)s" is joined without a join condition, which '
                            "produces a Cartesian product.",
                            table=names[-1],
                        ),
                        tables=names,
                    )
                )
        return findings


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
    except Exception as ex:  # pylint: disable=broad-except
        # the parser can also fail on its own, eg, on very deeply nested queries
        logger.warning("Query analysis could not parse the query: %r", ex)
        return analysis_unavailable(
            __("The query could not be parsed, so it was not analyzed."),
            str(ex) or type(ex).__name__,
        )

    return analyze_script(script, rule_settings)

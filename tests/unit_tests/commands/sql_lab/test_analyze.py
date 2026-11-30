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
"""Unit tests for QueryAnalysisCommand."""

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from marshmallow import ValidationError

from superset.commands.sql_lab.analyze import AnalyzeQueryType, QueryAnalysisCommand
from superset.errors import ErrorLevel, SupersetError, SupersetErrorType
from superset.exceptions import SupersetErrorException, SupersetSecurityException
from superset.sqllab.schemas import AnalyzeQuerySchema


def _make_params(**kwargs: Any) -> AnalyzeQueryType:
    base: AnalyzeQueryType = {"database_id": 1, "sql": "SELECT 1"}
    base.update(kwargs)  # type: ignore[typeddict-item]
    return base


def _make_database(engine: str = "postgresql") -> MagicMock:
    database = MagicMock()
    database.db_engine_spec.engine = engine
    return database


def _run(
    mock_db: MagicMock,
    database: MagicMock | None = None,
    **params: Any,
) -> dict[str, Any]:
    mock_db.session.query.return_value.get.return_value = database or _make_database()
    return QueryAnalysisCommand(_make_params(**params)).run()


def _rule_ids(result: dict[str, Any]) -> list[str]:
    return [finding["rule_id"] for finding in result["findings"]]


@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_validate_raises_when_database_not_found(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
) -> None:
    """404 is raised before the access check when the database does not exist."""
    mock_db.session.query.return_value.get.return_value = None

    command = QueryAnalysisCommand(_make_params())
    with pytest.raises(SupersetErrorException) as exc_info:
        command.run()

    assert exc_info.value.status == 404
    assert exc_info.value.error.error_type == SupersetErrorType.RESULTS_BACKEND_ERROR
    mock_security_manager.raise_for_access.assert_not_called()


@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_validate_raises_when_database_access_denied(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
) -> None:
    """The query isn't analyzed when the user can't access the database."""
    database = _make_database()
    mock_db.session.query.return_value.get.return_value = database
    mock_security_manager.raise_for_access.side_effect = SupersetSecurityException(
        SupersetError(
            message="Access denied",
            error_type=SupersetErrorType.DATASOURCE_SECURITY_ACCESS_ERROR,
            level=ErrorLevel.WARNING,
        )
    )

    command = QueryAnalysisCommand(_make_params(sql="SELECT * FROM a, b"))
    with pytest.raises(SupersetSecurityException):
        command.run()

    mock_security_manager.raise_for_access.assert_called_once_with(database=database)


@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_run_returns_serialized_result(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
) -> None:
    """The result has the shape of the API response."""
    result = _run(mock_db, sql="SELECT * FROM orders, customers")

    assert result["level"] == "danger"
    assert result["statement_count"] == 1
    assert result["explain"] is None
    assert _rule_ids(result) == ["R1", "R2", "R3"]
    assert result["findings"][0] == {
        "rule_id": "R1",
        "level": "danger",
        "statement_index": 0,
        "message": (
            '"customers" is joined without a join condition, which produces a '
            "Cartesian product."
        ),
        "detail": {"tables": ["orders", "customers"]},
    }


@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_run_clean_query(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
) -> None:
    """A query that matches no rule has no level."""
    result = _run(mock_db, sql="SELECT a FROM t WHERE a > 1 LIMIT 10")

    assert result == {
        "level": None,
        "statement_count": 1,
        "findings": [],
        "explain": None,
    }


@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_run_uses_database_dialect(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
) -> None:
    """The engine of the database decides how the SQL is parsed."""
    sql = "SELECT a FROM `my table` WHERE a > 1"

    mysql = _run(mock_db, _make_database("mysql"), sql=sql)
    assert mysql["findings"] == []

    postgres = _run(mock_db, _make_database("postgresql"), sql=sql)
    assert _rule_ids(postgres) == ["PARSE"]


@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_run_does_not_raise_on_invalid_sql(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
) -> None:
    """SQL that can't be parsed gives a PARSE finding instead of an error."""
    result = _run(mock_db, sql="SELECT FROM WHERE")

    assert result["level"] == "info"
    assert result["statement_count"] == 0
    assert _rule_ids(result) == ["PARSE"]


@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_run_applies_rules_from_request(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
) -> None:
    """Rule settings in the request override the configured defaults."""
    sql = "SELECT * FROM a, b"

    result = _run(
        mock_db,
        sql=sql,
        rules={
            "R1": {"enabled": False},
            "R3": {"level": "warning"},
            "R4": {"enabled": True},
        },
    )

    assert [(f["rule_id"], f["level"]) for f in result["findings"]] == [
        ("R2", "info"),
        ("R3", "warning"),
        ("R4", "info"),
    ]
    assert result["level"] == "warning"


@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_run_keeps_configured_level_when_request_only_toggles(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
) -> None:
    """A request that only sets `enabled` keeps the level from the config."""
    config = {
        "R1": {"enabled": False, "level": "warning"},
        "R2": {"enabled": False, "level": "info"},
        "R3": {"enabled": False, "level": "info"},
    }
    with patch.dict(
        "superset.commands.sql_lab.analyze.app.config",
        {"SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES": config},
    ):
        disabled = _run(mock_db, sql="SELECT * FROM a, b")
        enabled = _run(
            mock_db, sql="SELECT * FROM a, b", rules={"R1": {"enabled": True}}
        )

    assert disabled["findings"] == []
    assert [(f["rule_id"], f["level"]) for f in enabled["findings"]] == [
        ("R1", "warning")
    ]


@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_run_uses_configured_defaults(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
) -> None:
    """Without rules in the request the configured defaults apply."""
    result = _run(mock_db, sql="SELECT a FROM t WHERE a > 1; DELETE FROM t")

    # R4 (missing LIMIT) is off by default
    assert [(f["rule_id"], f["statement_index"]) for f in result["findings"]] == [
        ("R5", 1)
    ]
    assert result["level"] == "danger"


@patch("superset.commands.sql_lab.analyze.get_template_processor")
@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_run_renders_template_params(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
    mock_get_template_processor: MagicMock,
) -> None:
    """Jinja is rendered before the analysis when template params are given."""
    database = _make_database()
    processor = mock_get_template_processor.return_value
    processor.process_template.return_value = "SELECT a FROM t WHERE a > 1"

    result = _run(
        mock_db,
        database,
        sql="SELECT a FROM {{ table }}",
        template_params={"table": "t"},
    )

    mock_get_template_processor.assert_called_once_with(database)
    processor.process_template.assert_called_once_with(
        "SELECT a FROM {{ table }}",
        table="t",
    )
    assert result["findings"] == []


@patch("superset.commands.sql_lab.analyze.get_template_processor")
@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_run_skips_template_processing_without_params(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
    mock_get_template_processor: MagicMock,
) -> None:
    """The template processor isn't used when there are no template params."""
    _run(mock_db, sql="SELECT a FROM t WHERE a > 1", template_params={})

    mock_get_template_processor.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        ValueError("undefined template variable"),
        TypeError("got multiple values for argument 'sql'"),
    ],
)
@patch("superset.commands.sql_lab.analyze.get_template_processor")
@patch("superset.commands.sql_lab.analyze.security_manager", new_callable=MagicMock)
@patch("superset.commands.sql_lab.analyze.db")
def test_run_does_not_raise_when_template_fails(
    mock_db: MagicMock,
    mock_security_manager: MagicMock,
    mock_get_template_processor: MagicMock,
    error: Exception,
) -> None:
    """A template that doesn't render gives a PARSE finding, not an error."""
    processor = mock_get_template_processor.return_value
    processor.process_template.side_effect = error

    result = _run(
        mock_db,
        sql="SELECT * FROM a, {{ missing }}",
        template_params={"table": "t"},
    )

    assert result["level"] == "info"
    assert result["statement_count"] == 0
    assert _rule_ids(result) == ["PARSE"]
    assert result["findings"][0]["message"] == (
        "The query template could not be rendered, so it was not analyzed."
    )
    assert result["findings"][0]["detail"] == {"error": str(error)}


def test_schema_accepts_full_payload() -> None:
    """The request schema loads every documented field."""
    payload = {
        "database_id": 1,
        "sql": "SELECT 1",
        "catalog": None,
        "schema": "public",
        "template_params": {"a": 1},
        "rules": {
            "R1": {"enabled": False, "level": "warning"},
            "R4": {"enabled": True},
        },
        "with_explain": True,
    }

    assert AnalyzeQuerySchema().load(payload) == payload


@pytest.mark.parametrize(
    "payload, field",
    [
        ({"sql": "SELECT 1"}, "database_id"),
        ({"database_id": 1}, "sql"),
        ({"database_id": "one", "sql": "SELECT 1"}, "database_id"),
        (
            {"database_id": 1, "sql": "SELECT 1", "rules": {"R1": {"level": "x"}}},
            "rules",
        ),
        (
            {"database_id": 1, "sql": "SELECT 1", "rules": {"R1": {"enabled": 5}}},
            "rules",
        ),
        ({"database_id": 1, "sql": "SELECT 1", "rules": ["R1"]}, "rules"),
        (
            {"database_id": 1, "sql": "SELECT 1", "with_explain": "maybe"},
            "with_explain",
        ),
        ({"database_id": 1, "sql": "SELECT 1", "unknown": True}, "unknown"),
    ],
)
def test_schema_rejects_invalid_payload(payload: dict[str, Any], field: str) -> None:
    """Missing or malformed fields are validation errors."""
    with pytest.raises(ValidationError) as exc_info:
        AnalyzeQuerySchema().load(payload)

    assert field in exc_info.value.messages

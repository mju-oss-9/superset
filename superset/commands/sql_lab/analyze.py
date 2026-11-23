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
from __future__ import annotations

import logging
from typing import Any, TypedDict

from flask import current_app as app
from flask_babel import gettext as __

from superset import db, security_manager
from superset.commands.base import BaseCommand
from superset.errors import ErrorLevel, SupersetError, SupersetErrorType
from superset.exceptions import SupersetErrorException
from superset.jinja_context import get_template_processor
from superset.models.core import Database
from superset.sql.analyze import (
    analysis_unavailable,
    analyze_sql,
    RuleSetting,
    RuleSettings,
)

logger = logging.getLogger(__name__)


class AnalyzeQueryType(TypedDict, total=False):
    database_id: int
    sql: str
    template_params: dict[str, Any]
    catalog: str | None
    schema: str | None
    rules: RuleSettings
    with_explain: bool


class QueryAnalysisCommand(BaseCommand):
    """
    Statically analyze a SQL Lab query before it runs.

    The SQL is parsed with the dialect of the database and checked against the
    analysis rules. The analysis doesn't run the query. The only step that can
    reach the analytical database is rendering a template whose Jinja macros
    query it (eg, ``latest_partition``), same as when estimating the cost.
    """

    _database_id: int
    _sql: str
    _template_params: dict[str, Any]
    _rules: RuleSettings
    _database: Database

    def __init__(self, params: AnalyzeQueryType) -> None:
        self._database_id = params["database_id"]
        self._sql = params.get("sql", "")
        self._template_params = params.get("template_params") or {}
        self._rules = params.get("rules") or {}

    def validate(self) -> None:
        """
        Check that the database exists and the user can access it.
        """
        self._database = db.session.query(Database).get(self._database_id)
        if not self._database:
            raise SupersetErrorException(
                SupersetError(
                    message=__("The database could not be found"),
                    error_type=SupersetErrorType.RESULTS_BACKEND_ERROR,
                    level=ErrorLevel.ERROR,
                ),
                status=404,
            )
        security_manager.raise_for_access(database=self._database)

    def run(self) -> dict[str, Any]:
        """
        Analyze the query and return the serialized result.
        """
        self.validate()

        sql = self._sql
        if self._template_params:
            try:
                template_processor = get_template_processor(self._database)
                sql = template_processor.process_template(
                    sql,
                    **self._template_params,
                )
            except Exception as ex:  # pylint: disable=broad-except
                # templates are user input: a template that doesn't render is
                # reported when the query runs, it isn't an analysis error
                logger.info("Query analysis skipped, template not rendered: %s", ex)
                return analysis_unavailable(
                    __(
                        "The query template could not be rendered, so it was "
                        "not analyzed."
                    ),
                    str(ex),
                ).to_dict()

        result = analyze_sql(
            sql,
            self._database.db_engine_spec.engine,
            self._get_rule_settings(),
        )
        return result.to_dict()

    def _get_rule_settings(self) -> RuleSettings:
        """
        Merge the rule settings of the request over the configured defaults.
        """
        defaults: RuleSettings = app.config["SQLLAB_QUERY_ANALYSIS_DEFAULT_RULES"]
        rule_ids = {*defaults, *self._rules}
        settings: RuleSettings = {}
        for rule_id in rule_ids:
            setting: RuleSetting = {}
            setting.update(defaults.get(rule_id) or {})
            setting.update(self._rules.get(rule_id) or {})
            settings[rule_id] = setting
        return settings

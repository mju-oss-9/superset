/**
 * Licensed to the Apache Software Foundation (ASF) under one
 * or more contributor license agreements.  See the NOTICE file
 * distributed with this work for additional information
 * regarding copyright ownership.  The ASF licenses this file
 * to you under the Apache License, Version 2.0 (the
 * "License"); you may not use this file except in compliance
 * with the License.  You may obtain a copy of the License at
 *
 *   http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing,
 * software distributed under the License is distributed on an
 * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
 * KIND, either express or implied.  See the License for the
 * specific language governing permissions and limitations
 * under the License.
 */
import { useState } from 'react';
import { useSelector } from 'react-redux';
import { t, tn } from '@apache-superset/core/translation';
import { Alert } from '@apache-superset/core/components';
import { css, useTheme } from '@apache-superset/core/theme';
import { Button, Tag } from '@superset-ui/core/components';
import type {
  AnalysisLevel,
  QueryAnalysisFinding,
  QueryAnalysisState,
  SqlLabRootState,
} from 'src/SqlLab/types';
import {
  getAnalysisLevelLabel,
  getQueryAnalysisRuleLabel,
} from 'src/SqlLab/utils/queryAnalysisSettings';

export interface QueryAnalysisPanelProps {
  queryEditorId: string;
}

const ALERT_TYPES: Record<AnalysisLevel, 'info' | 'warning' | 'error'> = {
  info: 'info',
  warning: 'warning',
  danger: 'error',
};

const TAG_COLORS: Record<AnalysisLevel, string> = {
  info: 'processing',
  warning: 'warning',
  danger: 'error',
};

export interface QueryAnalysisFindingListProps {
  findings: QueryAnalysisFinding[];
  // statement numbers only help when the script has more than one statement
  showStatement: boolean;
}

/**
 * List of findings, shared by the banner and the confirmation modal.
 */
export const QueryAnalysisFindingList = ({
  findings,
  showStatement,
}: QueryAnalysisFindingListProps) => {
  const theme = useTheme();
  return (
    <ul
      data-test="query-analysis-findings"
      css={css`
        margin: 0;
        padding-inline-start: ${theme.sizeUnit * 4}px;
      `}
    >
      {findings.map((finding, index) => (
        <li key={`${finding.statement_index}-${finding.rule_id}-${index}`}>
          <Tag color={TAG_COLORS[finding.level]}>
            {getAnalysisLevelLabel(finding.level)}
          </Tag>
          <strong>{getQueryAnalysisRuleLabel(finding.rule_id)}</strong>
          {': '}
          {showStatement &&
            t('Statement %s: ', String(finding.statement_index + 1))}
          {finding.message}
        </li>
      ))}
    </ul>
  );
};

/**
 * Banner below the editor that shows the result of the query analysis.
 * Nothing is rendered when the query has no findings.
 */
const QueryAnalysisPanel = ({ queryEditorId }: QueryAnalysisPanelProps) => {
  const theme = useTheme();
  const [collapsed, setCollapsed] = useState(false);
  const analysis = useSelector<SqlLabRootState, QueryAnalysisState | undefined>(
    state => state.sqlLab.queryAnalyses?.[queryEditorId],
  );

  // The banner shares the pane with the editor, so it stays compact: a title
  // line and at most three findings before the list scrolls.
  const bannerCss = css`
    margin-top: ${theme.sizeUnit * 2}px;
    align-items: flex-start;
    .ant-alert-icon {
      margin-top: ${theme.sizeUnit}px;
    }
  `;

  if (analysis?.status === 'failed') {
    return (
      <Alert
        data-test="query-analysis-panel"
        type="info"
        closable={false}
        css={bannerCss}
      >
        {t('The query could not be analyzed: %s', analysis.error ?? '')}
      </Alert>
    );
  }

  const result = analysis?.result;
  if (!result?.level || result.findings.length === 0) {
    return null;
  }

  const count = result.findings.length;
  return (
    <Alert
      data-test="query-analysis-panel"
      type={ALERT_TYPES[result.level]}
      closable={false}
      css={bannerCss}
      action={
        <Button
          buttonSize="small"
          buttonStyle="link"
          onClick={() => setCollapsed(!collapsed)}
          aria-expanded={!collapsed}
        >
          {collapsed ? t('Show details') : t('Hide details')}
        </Button>
      }
    >
      {tn(
        'Query analysis: %s finding',
        'Query analysis: %s findings',
        count,
        count,
      )}
      {!collapsed && (
        <div
          css={css`
            max-height: ${theme.sizeUnit * 17}px;
            overflow-y: auto;
          `}
        >
          <QueryAnalysisFindingList
            findings={result.findings}
            showStatement={result.statement_count > 1}
          />
        </div>
      )}
    </Alert>
  );
};

export default QueryAnalysisPanel;

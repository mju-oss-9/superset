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
import configureStore from 'redux-mock-store';
import thunk from 'redux-thunk';
import { fireEvent, render } from 'spec/helpers/testing-library';
import { initialState, defaultQueryEditor } from 'src/SqlLab/fixtures';
import type {
  QueryAnalysisFinding,
  QueryAnalysisResult,
  QueryAnalysisState,
} from 'src/SqlLab/types';
import QueryAnalysisPanel from 'src/SqlLab/components/QueryAnalysisPanel';

const mockStore = configureStore([thunk]);

const cartesianJoin: QueryAnalysisFinding = {
  rule_id: 'R1',
  level: 'danger',
  statement_index: 0,
  message: '"b" is joined without a join condition.',
  detail: { tables: ['a', 'b'] },
};
const selectStar: QueryAnalysisFinding = {
  rule_id: 'R3',
  level: 'info',
  statement_index: 0,
  message: 'SELECT * returns every column.',
  detail: {},
};

const makeResult = (
  findings: QueryAnalysisFinding[],
  overrides: Partial<QueryAnalysisResult> = {},
): QueryAnalysisResult => {
  const levels = ['info', 'warning', 'danger'] as const;
  const highest = Math.max(
    -1,
    ...findings.map(finding => levels.indexOf(finding.level)),
  );
  return {
    level: highest >= 0 ? levels[highest] : null,
    statement_count: 1,
    findings,
    explain: null,
    ...overrides,
  };
};

const setup = (analysis?: QueryAnalysisState, queryEditorId?: string) =>
  render(
    <QueryAnalysisPanel
      queryEditorId={queryEditorId ?? defaultQueryEditor.id}
    />,
    {
      useRedux: true,
      store: mockStore({
        ...initialState,
        sqlLab: {
          ...initialState.sqlLab,
          ...(analysis && {
            queryAnalyses: { [defaultQueryEditor.id]: analysis },
          }),
        },
      }),
    },
  );

test('renders nothing before the query is analyzed', () => {
  const { queryByTestId } = setup();

  expect(queryByTestId('query-analysis-panel')).not.toBeInTheDocument();
});

test('renders nothing when the query has no findings', () => {
  const { queryByTestId } = setup({ status: 'done', result: makeResult([]) });

  expect(queryByTestId('query-analysis-panel')).not.toBeInTheDocument();
});

test('renders nothing while the first analysis is running', () => {
  const { queryByTestId } = setup({ status: 'running' });

  expect(queryByTestId('query-analysis-panel')).not.toBeInTheDocument();
});

test('renders nothing for the analysis of another tab', () => {
  const { queryByTestId } = setup(
    { status: 'done', result: makeResult([cartesianJoin]) },
    'another-tab',
  );

  expect(queryByTestId('query-analysis-panel')).not.toBeInTheDocument();
});

test.each([
  ['info', 'ant-alert-info'],
  ['warning', 'ant-alert-warning'],
  ['danger', 'ant-alert-error'],
] as const)('renders a %s result as an %s alert', (level, className) => {
  const { getByTestId } = setup({
    status: 'done',
    result: makeResult([{ ...selectStar, level }]),
  });

  expect(getByTestId('query-analysis-panel')).toHaveClass(className);
});

test('lists every finding with its level, rule and message', () => {
  const { getByTestId, getByText } = setup({
    status: 'done',
    result: makeResult([cartesianJoin, selectStar]),
  });

  expect(getByTestId('query-analysis-panel')).toHaveClass('ant-alert-error');
  expect(getByText('Query analysis: 2 findings')).toBeInTheDocument();
  expect(getByTestId('query-analysis-findings').children).toHaveLength(2);
  expect(getByText('Danger')).toBeInTheDocument();
  expect(getByText('Join without a join condition')).toBeInTheDocument();
  expect(
    getByText(/"b" is joined without a join condition\./),
  ).toBeInTheDocument();
  expect(getByText('Info')).toBeInTheDocument();
  expect(getByText('SELECT *')).toBeInTheDocument();
  expect(getByText(/SELECT \* returns every column\./)).toBeInTheDocument();
});

test('uses the singular title for a single finding', () => {
  const { getByText } = setup({
    status: 'done',
    result: makeResult([selectStar]),
  });

  expect(getByText('Query analysis: 1 finding')).toBeInTheDocument();
});

test('shows the statement number only for scripts with several statements', () => {
  const single = setup({
    status: 'done',
    result: makeResult([selectStar]),
  });
  expect(single.queryByText(/Statement 1:/)).not.toBeInTheDocument();
  single.unmount();

  const multiple = setup({
    status: 'done',
    result: makeResult([selectStar, { ...cartesianJoin, statement_index: 2 }], {
      statement_count: 3,
    }),
  });
  expect(multiple.getByText(/Statement 1:/)).toBeInTheDocument();
  expect(multiple.getByText(/Statement 3:/)).toBeInTheDocument();
});

test('collapses and expands the list of findings', () => {
  const { getByRole, getByTestId, queryByTestId } = setup({
    status: 'done',
    result: makeResult([cartesianJoin]),
  });

  expect(getByTestId('query-analysis-findings')).toBeInTheDocument();

  fireEvent.click(getByRole('button', { name: 'Hide details' }));

  expect(queryByTestId('query-analysis-findings')).not.toBeInTheDocument();
  expect(getByTestId('query-analysis-panel')).toBeInTheDocument();

  fireEvent.click(getByRole('button', { name: 'Show details' }));

  expect(getByTestId('query-analysis-findings')).toBeInTheDocument();
});

test('keeps showing the previous result while a new analysis is running', () => {
  const { getByText } = setup({
    status: 'running',
    result: makeResult([cartesianJoin]),
  });

  expect(getByText('Query analysis: 1 finding')).toBeInTheDocument();
});

test('explains that the query was not analyzed when parsing failed', () => {
  const { getByTestId, getByText } = setup({
    status: 'done',
    result: makeResult(
      [
        {
          rule_id: 'PARSE',
          level: 'info',
          statement_index: 0,
          message: 'The query could not be parsed, so it was not analyzed.',
          detail: { error: "Error parsing near 'WHERE' at line 1:17" },
        },
      ],
      { statement_count: 0 },
    ),
  });

  expect(getByTestId('query-analysis-panel')).toHaveClass('ant-alert-info');
  expect(getByText('Analysis unavailable')).toBeInTheDocument();
  expect(
    getByText(/The query could not be parsed, so it was not analyzed\./),
  ).toBeInTheDocument();
});

test('reports a failed analysis without findings', () => {
  const { getByTestId, getByText, queryByTestId } = setup({
    status: 'failed',
    error: 'Internal server error',
  });

  expect(getByTestId('query-analysis-panel')).toHaveClass('ant-alert-info');
  expect(
    getByText('The query could not be analyzed: Internal server error'),
  ).toBeInTheDocument();
  expect(queryByTestId('query-analysis-findings')).not.toBeInTheDocument();
});

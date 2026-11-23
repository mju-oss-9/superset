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
import { FocusEventHandler } from 'react';
import { isFeatureEnabled, FeatureFlag } from '@superset-ui/core';
import {
  act,
  cleanup,
  fireEvent,
  render,
  waitFor,
} from 'spec/helpers/testing-library';
import fetchMock from 'fetch-mock';
import reducers from 'spec/helpers/reducerIndex';
import { setupStore } from 'src/views/store';
import { initialState, table, defaultQueryEditor } from 'src/SqlLab/fixtures';
import ResultSet from 'src/SqlLab/components/ResultSet';
import { api } from 'src/hooks/apiResources/queryApi';
import { DEFAULT_QUERY_ANALYSIS_SETTINGS } from 'src/SqlLab/utils/queryAnalysisSettings';
import type {
  QueryAnalysisFinding,
  QueryAnalysisSettings,
} from 'src/SqlLab/types';
import type { Store } from 'redux';
import SqlEditor, { Props } from '.';

jest.mock(
  'react-virtualized-auto-sizer',
  () =>
    ({
      children,
    }: {
      children: (params: { height: number }) => React.ReactChild;
    }) =>
      children({ height: 500 }),
);
jest.mock('@superset-ui/core/components/AsyncAceEditor', () => ({
  ...jest.requireActual('@superset-ui/core/components/AsyncAceEditor'),
  FullSQLEditor: ({
    onChange,
    onBlur,
    value,
  }: {
    onChange: (value: string) => void;
    onBlur: FocusEventHandler<HTMLTextAreaElement>;
    value: string;
  }) => (
    <textarea
      data-test="react-ace"
      onChange={evt => onChange(evt.target.value)}
      onBlur={onBlur}
      value={value}
    />
  ),
}));
jest.mock('src/SqlLab/components/ResultSet', () => jest.fn());
jest.mock('src/components/DatabaseSelector', () => ({
  __esModule: true,
  DatabaseSelector: () => <div data-test="mock-database-selector" />,
}));
jest.mock('@superset-ui/core', () => ({
  ...jest.requireActual('@superset-ui/core'),
  isFeatureEnabled: jest.fn(),
}));
const mockIsFeatureEnabled = isFeatureEnabled as jest.Mock;

const ANALYZE_ENDPOINT = 'glob:*/api/v1/sqllab/analyze/';
const EXECUTE_ENDPOINT = 'glob:*/api/v1/sqllab/execute/*';
const DB_ID = 2024;
const EDITOR_SQL = 'SELECT * FROM orders, customers';

const cartesianJoin: QueryAnalysisFinding = {
  rule_id: 'R1',
  level: 'danger',
  statement_index: 0,
  message: '"customers" is joined without a join condition.',
  detail: { tables: ['orders', 'customers'] },
};
const selectStar: QueryAnalysisFinding = {
  rule_id: 'R3',
  level: 'info',
  statement_index: 0,
  message: 'SELECT * returns every column.',
  detail: {},
};

const makeResult = (findings: QueryAnalysisFinding[]) => {
  const levels = ['info', 'warning', 'danger'] as const;
  const highest = Math.max(
    -1,
    ...findings.map(finding => levels.indexOf(finding.level)),
  );
  return {
    result: {
      level: highest >= 0 ? levels[highest] : null,
      statement_count: 1,
      findings,
      explain: null,
    },
  };
};

const mockedProps = {
  queryEditor: initialState.sqlLab.queryEditors[0],
  tables: [table],
  getHeight: () => '100px',
  editorQueries: [],
  dataPreviewQueries: [],
  defaultQueryLimit: 1000,
  maxRow: 100000,
  displayLimit: 100,
  saveQueryWarning: '',
  scheduleQueryWarning: '',
} as unknown as Props;

const createStore = (
  settings: QueryAnalysisSettings = DEFAULT_QUERY_ANALYSIS_SETTINGS,
  unsavedQueryEditor: object = {},
) =>
  setupStore({
    disableDebugger: true,
    initialState: {
      ...initialState,
      sqlLab: {
        ...initialState.sqlLab,
        queryAnalyses: {},
        queryAnalysisSettings: settings,
        databases: {
          [DB_ID]: {
            allow_ctas: false,
            allow_cvas: false,
            allow_dml: false,
            allow_file_upload: false,
            allow_run_async: false,
            backend: 'postgresql',
            database_name: 'examples',
            expose_in_sqllab: true,
            force_ctas_schema: null,
            id: DB_ID,
          },
        },
        unsavedQueryEditor: {
          id: defaultQueryEditor.id,
          dbId: DB_ID,
          sql: EDITOR_SQL,
          ...unsavedQueryEditor,
        },
      },
    },
    rootReducers: reducers,
    middleware: getDefaultMiddleware =>
      getDefaultMiddleware().concat(api.middleware),
  });

const setup = (store: Store) =>
  render(<SqlEditor {...mockedProps} />, { useRedux: true, store });

const mockAnalysis = (response: object | number) => {
  fetchMock.removeRoute(ANALYZE_ENDPOINT);
  fetchMock.post(ANALYZE_ENDPOINT, response, { name: ANALYZE_ENDPOINT });
};

const analyzeCalls = () => fetchMock.callHistory.calls(ANALYZE_ENDPOINT);
const analyzePayload = (index = 0) =>
  JSON.parse(analyzeCalls()[index].options.body as string);

const enableQueryAnalysis = (enabled = true) => {
  mockIsFeatureEnabled.mockImplementation(
    featureFlag => enabled && featureFlag === FeatureFlag.SqllabQueryAnalysis,
  );
};

beforeAll(() => {
  fetchMock.get('glob:*/api/v1/database/*/function_names/', {
    function_names: [],
  });
  fetchMock.get('glob:*/api/v1/database/*', { result: [] });
  fetchMock.get('glob:*/api/v1/database/*/tables/*', { options: [] });
  fetchMock.get('glob:*/tabstateview/*', defaultQueryEditor);
  fetchMock.post(
    EXECUTE_ENDPOINT,
    { data: [], columns: [], query: { sqlEditorId: defaultQueryEditor.id } },
    { name: EXECUTE_ENDPOINT },
  );
});

beforeEach(() => {
  fetchMock.clearHistory();
  enableQueryAnalysis();
  mockAnalysis(makeResult([]));
  (ResultSet as unknown as jest.Mock).mockImplementation(() => (
    <div data-test="mock-result-set" />
  ));
});

afterEach(async () => {
  cleanup();
  mockIsFeatureEnabled.mockReset();
  await act(async () => {
    await new Promise(resolve => setTimeout(resolve, 0));
  });
});

test('shows the analyze button when the feature flag is on', async () => {
  const { findByLabelText } = setup(createStore());

  expect(await findByLabelText('Analyze query')).toBeInTheDocument();
});

test('hides the analysis UI when the feature flag is off', async () => {
  enableQueryAnalysis(false);
  const store = createStore();
  store.dispatch({
    type: 'QUERY_ANALYSIS_RETURNED',
    query: defaultQueryEditor,
    json: makeResult([cartesianJoin]),
  });
  const { findByTestId, queryByLabelText, queryByTestId } = setup(store);

  expect(await findByTestId('run-query-action')).toBeInTheDocument();
  expect(queryByLabelText('Analyze query')).not.toBeInTheDocument();
  expect(queryByTestId('query-analysis-panel')).not.toBeInTheDocument();
});

test('hides the analyze button and the banner when analysis is turned off in the settings', async () => {
  const store = createStore({
    ...DEFAULT_QUERY_ANALYSIS_SETTINGS,
    enabled: false,
  });
  store.dispatch({
    type: 'QUERY_ANALYSIS_RETURNED',
    query: defaultQueryEditor,
    json: makeResult([cartesianJoin]),
  });
  const { findByTestId, queryByLabelText, queryByTestId } = setup(store);

  expect(await findByTestId('run-query-action')).toBeInTheDocument();
  expect(queryByLabelText('Analyze query')).not.toBeInTheDocument();
  expect(queryByTestId('query-analysis-panel')).not.toBeInTheDocument();
});

test('analyzes the query on demand and shows the findings below the editor', async () => {
  mockAnalysis(makeResult([cartesianJoin, selectStar]));
  const { findByLabelText, findByTestId, getByText } = setup(createStore());

  fireEvent.click(await findByLabelText('Analyze query'));

  const panel = await findByTestId('query-analysis-panel');
  expect(panel).toHaveClass('ant-alert-error');
  expect(getByText('Query analysis: 2 findings')).toBeInTheDocument();
  expect(
    getByText(/"customers" is joined without a join condition\./),
  ).toBeInTheDocument();
  expect(analyzeCalls()).toHaveLength(1);
  expect(analyzePayload()).toEqual({
    database_id: DB_ID,
    catalog: null,
    schema: 'main',
    sql: EDITOR_SQL,
    template_params: {},
    rules: DEFAULT_QUERY_ANALYSIS_SETTINGS.rules,
  });
  // analyzing on demand never runs the query
  expect(fetchMock.callHistory.calls(EXECUTE_ENDPOINT)).toHaveLength(0);
});

test('shows no banner when the manual analysis finds nothing', async () => {
  const { findByLabelText, queryByTestId } = setup(createStore());

  fireEvent.click(await findByLabelText('Analyze query'));

  await waitFor(() => expect(analyzeCalls()).toHaveLength(1));
  await waitFor(() =>
    expect(queryByTestId('query-analysis-panel')).not.toBeInTheDocument(),
  );
});

test('reports a failed manual analysis in the banner', async () => {
  mockAnalysis(500);
  const { findByLabelText, findByTestId } = setup(createStore());

  fireEvent.click(await findByLabelText('Analyze query'));

  expect(await findByTestId('query-analysis-panel')).toHaveTextContent(
    'The query could not be analyzed',
  );
});

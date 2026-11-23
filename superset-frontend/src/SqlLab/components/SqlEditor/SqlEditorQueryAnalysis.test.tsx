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
import Mousetrap from 'mousetrap';
import { isFeatureEnabled, FeatureFlag } from '@superset-ui/core';
import {
  act,
  cleanup,
  fireEvent,
  render,
  waitFor,
  within,
} from 'spec/helpers/testing-library';
import fetchMock from 'fetch-mock';
import reducers from 'spec/helpers/reducerIndex';
import { setupStore } from 'src/views/store';
import { initialState, table, defaultQueryEditor } from 'src/SqlLab/fixtures';
import { api } from 'src/hooks/apiResources/queryApi';
import {
  DEFAULT_QUERY_ANALYSIS_SETTINGS,
  QUERY_ANALYSIS_SETTINGS_KEY,
} from 'src/SqlLab/utils/queryAnalysisSettings';
import { queryEditorSetSelectedText } from 'src/SqlLab/actions/sqlLab';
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
type EditorPosition = { line: number; column: number };
type EditorSelection = { start: EditorPosition; end: EditorPosition };
type FakeEditor = {
  getValue: () => string;
  getCursorPosition: () => EditorPosition;
  setSelection: (selection: EditorSelection) => void;
  moveCursorToPosition: (position: EditorPosition) => void;
  scrollToLine: (line: number) => void;
};
type EditorHotkey = { name: string; func: (editor: FakeEditor) => void };

// the hotkeys that SqlEditor hands to the editor, captured on every render
let editorHotkeys: EditorHotkey[] = [];
jest.mock('src/SqlLab/components/EditorWrapper', () => ({
  __esModule: true,
  default: ({ hotkeys }: { hotkeys: EditorHotkey[] }) => {
    editorHotkeys = hotkeys;
    return <div data-test="mock-editor-wrapper" />;
  },
}));
// the results pane isn't part of these tests and is slow to render
jest.mock('src/SqlLab/components/SouthPane', () => ({
  __esModule: true,
  default: () => <div data-test="mock-south-pane" />,
}));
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

// the store of the running test, so that its API state can be reset afterwards
let currentStore: Store | undefined;

const createStore = (
  settings: QueryAnalysisSettings = DEFAULT_QUERY_ANALYSIS_SETTINGS,
  unsavedQueryEditor: object = {},
) => {
  currentStore = setupStore({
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
  return currentStore;
};

const setup = (store: Store) =>
  render(<SqlEditor {...mockedProps} />, { useRedux: true, store });

const mockAnalysis = (response: object | number) => {
  fetchMock.removeRoute(ANALYZE_ENDPOINT);
  fetchMock.post(ANALYZE_ENDPOINT, response, { name: ANALYZE_ENDPOINT });
};

const analyzeCalls = () => fetchMock.callHistory.calls(ANALYZE_ENDPOINT);
const analyzePayload = (index = 0) =>
  JSON.parse(analyzeCalls()[index].options.body as string);
const executeCalls = () => fetchMock.callHistory.calls(EXECUTE_ENDPOINT);
const executePayload = (index = 0) =>
  JSON.parse(executeCalls()[index].options.body as string);

// the run button turns into a stop button while the query is running
const waitForQueryToFinish = async (runButton: HTMLElement) => {
  await waitFor(() => expect(executeCalls().length).toBeGreaterThan(0));
  await waitFor(() => expect(runButton).toHaveTextContent('Run'));
};

// gives pending promises and timers a chance to run something unexpected
const flushAsyncWork = () =>
  act(async () => {
    await new Promise(resolve => setTimeout(resolve, 50));
  });

const enableQueryAnalysis = (enabled = true) => {
  mockIsFeatureEnabled.mockImplementation(
    featureFlag => enabled && featureFlag === FeatureFlag.SqllabQueryAnalysis,
  );
};

// rendering the whole editor is slow on a busy machine
jest.setTimeout(30000);

beforeAll(() => {
  fetchMock.get('glob:*/api/v1/database/*/function_names/', {
    function_names: [],
  });
  fetchMock.get('glob:*/api/v1/database/*', { result: [] });
  fetchMock.get('glob:*/api/v1/database/*/tables/*', { options: [] });
  fetchMock.get('glob:*/tabstateview/*', defaultQueryEditor);
  fetchMock.post(
    EXECUTE_ENDPOINT,
    {
      status: 'success',
      data: [],
      columns: [],
      query: { sqlEditorId: defaultQueryEditor.id },
    },
    { name: EXECUTE_ENDPOINT },
  );
});

beforeEach(() => {
  fetchMock.clearHistory();
  editorHotkeys = [];
  enableQueryAnalysis();
  mockAnalysis(makeResult([]));
});

afterEach(async () => {
  cleanup();
  Mousetrap.reset();
  mockIsFeatureEnabled.mockReset();
  act(() => {
    currentStore?.dispatch(api.util.resetApiState());
  });
  currentStore = undefined;
  localStorage.removeItem(QUERY_ANALYSIS_SETTINGS_KEY);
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

test('runs a query without findings right away', async () => {
  const { findByTestId, queryByTestId, queryByText } = setup(createStore());

  fireEvent.click(await findByTestId('run-query-action'));

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  expect(analyzeCalls()).toHaveLength(1);
  expect(analyzePayload().sql).toBe(EDITOR_SQL);
  expect(executePayload().sql).toBe(EDITOR_SQL);
  expect(queryByText('Run this query anyway?')).not.toBeInTheDocument();
  expect(queryByTestId('query-analysis-panel')).not.toBeInTheDocument();
});

test('runs a query with informational findings and shows the banner', async () => {
  mockAnalysis(makeResult([selectStar]));
  const { findByTestId, queryByText } = setup(createStore());

  fireEvent.click(await findByTestId('run-query-action'));

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  expect(await findByTestId('query-analysis-panel')).toHaveClass(
    'ant-alert-info',
  );
  expect(queryByText('Run this query anyway?')).not.toBeInTheDocument();
});

test('asks for confirmation instead of running a dangerous query', async () => {
  mockAnalysis(makeResult([cartesianJoin, selectStar]));
  const { findByTestId, findByText, findByRole } = setup(createStore());

  fireEvent.click(await findByTestId('run-query-action'));

  expect(await findByText('Run this query anyway?')).toBeInTheDocument();
  const dialog = await findByRole('dialog');
  // only the findings that need confirmation are listed in the modal
  expect(dialog).toHaveTextContent(
    '"customers" is joined without a join condition.',
  );
  expect(dialog).not.toHaveTextContent('SELECT * returns every column.');
  expect(await findByTestId('query-analysis-panel')).toHaveClass(
    'ant-alert-error',
  );
  await flushAsyncWork();
  expect(executeCalls()).toHaveLength(0);
});

test('runs the dangerous query after "Run anyway"', async () => {
  mockAnalysis(makeResult([cartesianJoin]));
  const { findByTestId, findByRole } = setup(createStore());

  fireEvent.click(await findByTestId('run-query-action'));
  fireEvent.click(await findByRole('button', { name: 'Run anyway' }));

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  expect(executePayload().sql).toBe(EDITOR_SQL);
  // the query was analyzed once, not again on confirmation
  expect(analyzeCalls()).toHaveLength(1);
});

test('does not run the dangerous query after "Cancel"', async () => {
  mockAnalysis(makeResult([cartesianJoin]));
  const { findByTestId, findByRole } = setup(createStore());

  fireEvent.click(await findByTestId('run-query-action'));
  const dialog = await findByRole('dialog');
  fireEvent.click(await findByRole('button', { name: 'Cancel' }));

  await waitFor(() => expect(dialog).not.toBeVisible());
  await flushAsyncWork();
  expect(executeCalls()).toHaveLength(0);
});

test.each([
  ['a server error', 500],
  ['a missing endpoint', 404],
  ['a network error', { throws: new TypeError('Failed to fetch') }],
  ['a malformed response', { result: { level: 'danger' } }],
])('runs the query when the analysis fails with %s', async (_, response) => {
  mockAnalysis(response);
  const { findByTestId, queryByText } = setup(createStore());

  fireEvent.click(await findByTestId('run-query-action'));

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  expect(analyzeCalls()).toHaveLength(1);
  expect(executePayload().sql).toBe(EDITOR_SQL);
  expect(queryByText('Run this query anyway?')).not.toBeInTheDocument();
});

test('runs the query without analyzing it when the feature flag is off', async () => {
  enableQueryAnalysis(false);
  mockAnalysis(makeResult([cartesianJoin]));
  const { findByTestId, queryByText } = setup(createStore());

  fireEvent.click(await findByTestId('run-query-action'));

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  await flushAsyncWork();
  expect(analyzeCalls()).toHaveLength(0);
  expect(executePayload().sql).toBe(EDITOR_SQL);
  expect(queryByText('Run this query anyway?')).not.toBeInTheDocument();
});

test.each([
  ['the analysis is turned off', { enabled: false }],
  ['automatic analysis is turned off', { autoRun: false }],
])('runs the query without analyzing it when %s', async (_, overrides) => {
  mockAnalysis(makeResult([cartesianJoin]));
  const { findByTestId } = setup(
    createStore({ ...DEFAULT_QUERY_ANALYSIS_SETTINGS, ...overrides }),
  );

  fireEvent.click(await findByTestId('run-query-action'));

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  await flushAsyncWork();
  expect(analyzeCalls()).toHaveLength(0);
});

test('a second Run while the analysis is pending does not run the query twice', async () => {
  fetchMock.removeRoute(ANALYZE_ENDPOINT);
  fetchMock.post(ANALYZE_ENDPOINT, makeResult([selectStar]), {
    name: ANALYZE_ENDPOINT,
    delay: 300,
  });
  const { findByTestId } = setup(createStore());
  const runButton = await findByTestId('run-query-action');

  fireEvent.click(runButton);
  fireEvent.click(runButton);
  act(() => {
    Mousetrap.trigger('ctrl+enter');
  });

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  await flushAsyncWork();
  expect(analyzeCalls()).toHaveLength(1);
  expect(executeCalls()).toHaveLength(1);
});

test('Run works again after a pending analysis has finished', async () => {
  mockAnalysis(makeResult([selectStar]));
  const { findByTestId } = setup(createStore());
  const runButton = await findByTestId('run-query-action');

  fireEvent.click(runButton);
  await waitForQueryToFinish(runButton);
  fireEvent.click(runButton);

  await waitFor(() => expect(executeCalls()).toHaveLength(2));
  expect(analyzeCalls()).toHaveLength(2);
});

test('asks for confirmation at the warning level when configured', async () => {
  mockAnalysis(makeResult([{ ...selectStar, level: 'warning' }]));
  const { findByTestId, findByText } = setup(
    createStore({ ...DEFAULT_QUERY_ANALYSIS_SETTINGS, blockLevel: 'warning' }),
  );

  fireEvent.click(await findByTestId('run-query-action'));

  expect(await findByText('Run this query anyway?')).toBeInTheDocument();
  await flushAsyncWork();
  expect(executeCalls()).toHaveLength(0);
});

test('runs a warning-level query right away with the default settings', async () => {
  mockAnalysis(makeResult([{ ...selectStar, level: 'warning' }]));
  const { findByTestId } = setup(createStore());

  fireEvent.click(await findByTestId('run-query-action'));

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  expect(await findByTestId('query-analysis-panel')).toHaveClass(
    'ant-alert-warning',
  );
});

test('never asks for confirmation when the confirmation level is "none"', async () => {
  mockAnalysis(makeResult([cartesianJoin]));
  const { findByTestId, queryByText } = setup(
    createStore({ ...DEFAULT_QUERY_ANALYSIS_SETTINGS, blockLevel: 'none' }),
  );

  fireEvent.click(await findByTestId('run-query-action'));

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  expect(await findByTestId('query-analysis-panel')).toHaveClass(
    'ant-alert-error',
  );
  expect(queryByText('Run this query anyway?')).not.toBeInTheDocument();
});

test('stops asking in the tab after "Don\'t ask again in this tab"', async () => {
  mockAnalysis(makeResult([cartesianJoin]));
  const { findByTestId, findByRole, findByLabelText, queryByRole } =
    setup(createStore());
  const runButton = await findByTestId('run-query-action');

  fireEvent.click(runButton);
  const dialog = await findByRole('dialog');
  fireEvent.click(await findByLabelText("Don't ask again in this tab"));
  fireEvent.click(await findByRole('button', { name: 'Run anyway' }));
  await waitFor(() => expect(dialog).not.toBeVisible());
  await waitForQueryToFinish(runButton);

  fireEvent.click(runButton);

  // the second run is still analyzed, but it is not held back
  await waitFor(() => expect(executeCalls()).toHaveLength(2));
  expect(analyzeCalls()).toHaveLength(2);
  expect(queryByRole('dialog')).not.toBeInTheDocument();
});

test('keeps asking when the query is confirmed without the checkbox', async () => {
  mockAnalysis(makeResult([cartesianJoin]));
  const { findByTestId, findByRole } = setup(createStore());
  const runButton = await findByTestId('run-query-action');

  fireEvent.click(runButton);
  const dialog = await findByRole('dialog');
  fireEvent.click(await findByRole('button', { name: 'Run anyway' }));
  await waitFor(() => expect(dialog).not.toBeVisible());
  await waitForQueryToFinish(runButton);

  fireEvent.click(runButton);

  // found again once the modal is open: only visible elements have a role
  expect(
    await findByRole('button', { name: 'Run anyway' }),
  ).toBeInTheDocument();
  await flushAsyncWork();
  expect(executeCalls()).toHaveLength(1);
  expect(analyzeCalls()).toHaveLength(2);
});

test('analyzes and runs the selected text', async () => {
  mockAnalysis(makeResult([selectStar]));
  const { findByTestId } = setup(
    createStore(DEFAULT_QUERY_ANALYSIS_SETTINGS, {
      sql: 'SELECT 1; SELECT * FROM t WHERE a = 1',
      selectedText: 'SELECT * FROM t WHERE a = 1',
    }),
  );

  fireEvent.click(await findByTestId('run-query-action'));

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  expect(analyzePayload().sql).toBe('SELECT * FROM t WHERE a = 1');
  expect(executePayload().sql).toBe('SELECT * FROM t WHERE a = 1');
});

test.each(['ctrl+r', 'ctrl+enter'])(
  'the %s hotkey goes through the analysis',
  async hotkey => {
    mockAnalysis(makeResult([cartesianJoin]));
    const { findByTestId, findByText } = setup(createStore());
    await findByTestId('run-query-action');

    act(() => {
      Mousetrap.trigger(hotkey);
    });

    expect(await findByText('Run this query anyway?')).toBeInTheDocument();
    expect(analyzeCalls()).toHaveLength(1);
    await flushAsyncWork();
    expect(executeCalls()).toHaveLength(0);
  },
);

test.each(['ctrl+r', 'ctrl+enter'])(
  'the %s hotkey runs the query directly when the feature flag is off',
  async hotkey => {
    enableQueryAnalysis(false);
    const { findByTestId } = setup(createStore());
    await findByTestId('run-query-action');

    act(() => {
      Mousetrap.trigger(hotkey);
    });

    await waitFor(() => expect(executeCalls()).toHaveLength(1));
    expect(analyzeCalls()).toHaveLength(0);
  },
);

const STATEMENTS = 'SELECT 1;\nSELECT * FROM orders, customers';
const CURRENT_STATEMENT = 'SELECT * FROM orders, customers';

/**
 * Presses "run current statement" (ctrl+shift+enter) with the cursor on the
 * second statement. Like the real editor, selecting text updates the selected
 * text of the tab, and the hotkey clears the selection right after it runs.
 */
const runCurrentStatement = (store: Store) => {
  const cursor = { line: 1, column: 3 };
  const editor: FakeEditor = {
    getValue: () => STATEMENTS,
    getCursorPosition: () => cursor,
    setSelection: ({ start, end }) => {
      const isEmpty = start.line === end.line && start.column === end.column;
      store.dispatch(
        queryEditorSetSelectedText(
          defaultQueryEditor,
          isEmpty ? null : CURRENT_STATEMENT,
        ),
      );
    },
    moveCursorToPosition: jest.fn(),
    scrollToLine: jest.fn(),
  };
  const hotkey = editorHotkeys.find(({ name }) => name === 'runQuery3');
  act(() => {
    hotkey?.func(editor);
  });
};

test('the run current statement hotkey runs only that statement after confirmation', async () => {
  mockAnalysis(makeResult([cartesianJoin]));
  const store = createStore(DEFAULT_QUERY_ANALYSIS_SETTINGS, {
    sql: STATEMENTS,
  });
  const { findByTestId, findByRole } = setup(store);
  await findByTestId('mock-editor-wrapper');

  runCurrentStatement(store);

  fireEvent.click(await findByRole('button', { name: 'Run anyway' }));
  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  expect(analyzePayload().sql).toBe(CURRENT_STATEMENT);
  // the selection has been cleared, but the statement that was analyzed runs
  expect(store.getState().sqlLab.unsavedQueryEditor.selectedText).toBeFalsy();
  expect(executePayload().sql).toBe(CURRENT_STATEMENT);
});

test('the run current statement hotkey runs that statement when nothing is found', async () => {
  const store = createStore(DEFAULT_QUERY_ANALYSIS_SETTINGS, {
    sql: STATEMENTS,
  });
  const { findByTestId } = setup(store);
  await findByTestId('mock-editor-wrapper');

  runCurrentStatement(store);

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  expect(analyzePayload().sql).toBe(CURRENT_STATEMENT);
  expect(executePayload().sql).toBe(CURRENT_STATEMENT);
});

test('the run current statement hotkey runs that statement when the feature flag is off', async () => {
  enableQueryAnalysis(false);
  const store = createStore(DEFAULT_QUERY_ANALYSIS_SETTINGS, {
    sql: STATEMENTS,
  });
  const { findByTestId } = setup(store);
  await findByTestId('mock-editor-wrapper');

  runCurrentStatement(store);

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  expect(analyzeCalls()).toHaveLength(0);
  expect(executePayload().sql).toBe(CURRENT_STATEMENT);
});

test('keeps the settings button when the analysis is turned off in the settings', async () => {
  const { findByLabelText, queryByLabelText } = setup(
    createStore({ ...DEFAULT_QUERY_ANALYSIS_SETTINGS, enabled: false }),
  );

  expect(await findByLabelText('Query analysis settings')).toBeInTheDocument();
  expect(queryByLabelText('Analyze query')).not.toBeInTheDocument();
});

test('hides the settings button when the feature flag is off', async () => {
  enableQueryAnalysis(false);
  const { findByTestId, queryByLabelText } = setup(createStore());

  expect(await findByTestId('run-query-action')).toBeInTheDocument();
  expect(queryByLabelText('Query analysis settings')).not.toBeInTheDocument();
});

test('a rule turned off in the settings is sent with the next analysis and the query runs', async () => {
  mockAnalysis(makeResult([cartesianJoin]));
  const { findByLabelText, findByRole, findByTestId } = setup(createStore());
  const runButton = await findByTestId('run-query-action');

  // with the default settings the dangerous query is held back
  fireEvent.click(runButton);
  fireEvent.click(await findByRole('button', { name: 'Cancel' }));
  expect(analyzePayload(0).rules.R1).toEqual({
    enabled: true,
    level: 'danger',
  });

  // turn R1 off, as the server would then stop reporting the Cartesian join
  mockAnalysis(makeResult([]));
  fireEvent.click(await findByLabelText('Query analysis settings'));
  const r1 = within(await findByTestId('query-analysis-rule-R1'));
  fireEvent.click(
    r1.getByRole('switch', { name: 'Join without a join condition' }),
  );
  fireEvent.click(await findByRole('button', { name: 'Save' }));

  await waitFor(() =>
    expect(
      JSON.parse(localStorage.getItem(QUERY_ANALYSIS_SETTINGS_KEY) as string)
        .rules.R1,
    ).toEqual({ enabled: false, level: 'danger' }),
  );

  fireEvent.click(runButton);

  await waitFor(() => expect(executeCalls()).toHaveLength(1));
  expect(analyzeCalls()).toHaveLength(2);
  expect(analyzePayload(1).rules).toEqual({
    ...DEFAULT_QUERY_ANALYSIS_SETTINGS.rules,
    R1: { enabled: false, level: 'danger' },
  });
});

test('saving the settings clears the findings that were computed with the old ones', async () => {
  mockAnalysis(makeResult([selectStar]));
  const { findByLabelText, findByRole, findByTestId, queryByTestId } =
    setup(createStore());

  fireEvent.click(await findByLabelText('Analyze query'));
  expect(await findByTestId('query-analysis-panel')).toBeInTheDocument();

  fireEvent.click(await findByLabelText('Query analysis settings'));
  fireEvent.click(await findByRole('button', { name: 'Save' }));

  await waitFor(() =>
    expect(queryByTestId('query-analysis-panel')).not.toBeInTheDocument(),
  );
});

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
import { createStore } from 'redux';
import type { AnyAction } from 'redux';
import { isFeatureEnabled } from '@superset-ui/core';
import { initialState, defaultQueryEditor } from 'src/SqlLab/fixtures';
import { DEFAULT_QUERY_ANALYSIS_SETTINGS } from 'src/SqlLab/utils/queryAnalysisSettings';
import { persistSqlLabStateEnhancer } from './persistSqlLabStateEnhancer';

jest.mock('@superset-ui/core', () => ({
  ...jest.requireActual('@superset-ui/core'),
  isFeatureEnabled: jest.fn(),
}));
const mockIsFeatureEnabled = isFeatureEnabled as jest.Mock;

const REDUX_STORAGE_KEY = 'redux';

const analysisState = {
  queryAnalyses: {
    [defaultQueryEditor.id]: {
      status: 'done',
      result: {
        level: 'danger',
        statement_count: 1,
        findings: [
          {
            rule_id: 'R1',
            level: 'danger',
            statement_index: 0,
            message: 'Cartesian product',
            detail: {},
          },
        ],
        explain: null,
      },
    },
  },
  queryAnalysisSettings: DEFAULT_QUERY_ANALYSIS_SETTINGS,
};

const reducer = (state: object = initialState, action: AnyAction) =>
  action.type === 'SET_SQLLAB'
    ? { ...state, sqlLab: { ...initialState.sqlLab, ...action.sqlLab } }
    : state;

const persistAndRead = () => {
  const store = createStore(reducer, initialState, persistSqlLabStateEnhancer);
  store.dispatch({ type: 'SET_SQLLAB', sqlLab: analysisState });
  return JSON.parse(localStorage.getItem(REDUX_STORAGE_KEY) as string);
};

afterEach(() => {
  localStorage.removeItem(REDUX_STORAGE_KEY);
  mockIsFeatureEnabled.mockReset();
});

test('does not write query analysis state to the browser storage', () => {
  mockIsFeatureEnabled.mockReturnValue(false);

  const persisted = persistAndRead();

  expect(persisted.sqlLab).not.toHaveProperty('queryAnalyses');
  expect(persisted.sqlLab).not.toHaveProperty('queryAnalysisSettings');
  // the rest of the SQL Lab state is still persisted
  expect(
    persisted.sqlLab.queryEditors.map(({ id }: { id: string }) => id),
  ).toEqual(initialState.sqlLab.queryEditors.map(({ id }) => id));
  expect(persisted.sqlLab.tabHistory).toEqual(initialState.sqlLab.tabHistory);
});

test('does not write query analysis state with backend persistence on', () => {
  mockIsFeatureEnabled.mockReturnValue(true);

  const persisted = persistAndRead();

  expect(JSON.stringify(persisted)).not.toContain('queryAnalyses');
  expect(JSON.stringify(persisted)).not.toContain('queryAnalysisSettings');
});

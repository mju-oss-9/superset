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
import { fireEvent, render, within } from 'spec/helpers/testing-library';
import { initialState } from 'src/SqlLab/fixtures';
import { SET_QUERY_ANALYSIS_SETTINGS } from 'src/SqlLab/actions/sqlLab';
import type { QueryAnalysisSettings } from 'src/SqlLab/types';
import {
  DEFAULT_QUERY_ANALYSIS_SETTINGS,
  QUERY_ANALYSIS_SETTINGS_KEY,
} from 'src/SqlLab/utils/queryAnalysisSettings';
import QueryAnalysisSettingsModal from 'src/SqlLab/components/QueryAnalysisSettingsModal';

const mockStore = configureStore([thunk]);

const customSettings: QueryAnalysisSettings = {
  enabled: true,
  autoRun: false,
  blockLevel: 'warning',
  rules: {
    R1: { enabled: false, level: 'danger' },
    R2: { enabled: true, level: 'warning' },
    R3: { enabled: true, level: 'info' },
    R4: { enabled: true, level: 'info' },
    R5: { enabled: true, level: 'danger' },
  },
};

const createMockStore = (settings?: QueryAnalysisSettings) =>
  mockStore({
    ...initialState,
    sqlLab: {
      ...initialState.sqlLab,
      ...(settings && { queryAnalysisSettings: settings }),
    },
  });

const setup = (settings?: QueryAnalysisSettings, show = true) => {
  const store = createMockStore(settings);
  const onHide = jest.fn();
  const utils = render(
    <QueryAnalysisSettingsModal show={show} onHide={onHide} />,
    { useRedux: true, store },
  );
  const rule = (ruleId: string) =>
    within(utils.getByTestId(`query-analysis-rule-${ruleId}`));
  const savedSettings = () =>
    store
      .getActions()
      .find(action => action.type === SET_QUERY_ANALYSIS_SETTINGS)
      ?.queryAnalysisSettings;
  return { ...utils, store, onHide, rule, savedSettings };
};

afterEach(() => {
  localStorage.removeItem(QUERY_ANALYSIS_SETTINGS_KEY);
});

test('renders nothing while hidden', () => {
  const { queryByText } = setup(undefined, false);

  expect(queryByText('Query analysis settings')).not.toBeInTheDocument();
});

test('shows the default settings', () => {
  const { getByLabelText, rule } = setup();

  expect(getByLabelText('Analyze queries')).toBeChecked();
  expect(
    getByLabelText('Analyze automatically when a query is run'),
  ).toBeChecked();
  expect(getByLabelText('Danger findings')).toBeChecked();
  expect(getByLabelText('Warning findings or higher')).not.toBeChecked();
  expect(getByLabelText('Never')).not.toBeChecked();

  const expected = {
    R1: ['Join without a join condition', true, 'Danger'],
    R2: ['SELECT without WHERE', true, 'Info'],
    R3: ['SELECT *', true, 'Info'],
    R4: ['SELECT without LIMIT', false, 'Info'],
    R5: ['UPDATE or DELETE without WHERE', true, 'Danger'],
  } as const;
  Object.entries(expected).forEach(([ruleId, [label, enabled, level]]) => {
    const toggle = rule(ruleId).getByLabelText(label);
    expect(toggle.getAttribute('aria-checked')).toBe(String(enabled));
    expect(rule(ruleId).getByLabelText(level)).toBeChecked();
  });
});

test('shows the saved settings', () => {
  const { getByLabelText, rule } = setup(customSettings);

  expect(
    getByLabelText('Analyze automatically when a query is run'),
  ).not.toBeChecked();
  expect(getByLabelText('Warning findings or higher')).toBeChecked();
  expect(
    rule('R1').getByLabelText('Join without a join condition'),
  ).not.toBeChecked();
  expect(rule('R2').getByLabelText('Warning')).toBeChecked();
  expect(rule('R4').getByLabelText('SELECT without LIMIT')).toBeChecked();
});

test('saves the changed settings to the store and the browser', () => {
  const { getByText, getByLabelText, rule, onHide, savedSettings } = setup();

  fireEvent.click(rule('R1').getByLabelText('Join without a join condition'));
  fireEvent.click(rule('R3').getByLabelText('Warning'));
  fireEvent.click(rule('R4').getByLabelText('SELECT without LIMIT'));
  fireEvent.click(getByLabelText('Warning findings or higher'));
  fireEvent.click(getByLabelText('Analyze automatically when a query is run'));
  fireEvent.click(getByText('Save'));

  const expected: QueryAnalysisSettings = {
    enabled: true,
    autoRun: false,
    blockLevel: 'warning',
    rules: {
      R1: { enabled: false, level: 'danger' },
      R2: { enabled: true, level: 'info' },
      R3: { enabled: true, level: 'warning' },
      R4: { enabled: true, level: 'info' },
      R5: { enabled: true, level: 'danger' },
    },
  };
  expect(savedSettings()).toEqual(expected);
  expect(
    JSON.parse(localStorage.getItem(QUERY_ANALYSIS_SETTINGS_KEY) as string),
  ).toEqual(expected);
  expect(onHide).toHaveBeenCalledTimes(1);
});

test('can stop asking for confirmation', () => {
  const { getByText, getByLabelText, savedSettings } = setup();

  fireEvent.click(getByLabelText('Never'));
  fireEvent.click(getByText('Save'));

  expect(savedSettings().blockLevel).toBe('none');
});

test('discards the changes on cancel', () => {
  const { getByText, rule, onHide, store } = setup();

  fireEvent.click(rule('R1').getByLabelText('Join without a join condition'));
  fireEvent.click(getByText('Cancel'));

  expect(store.getActions()).toEqual([]);
  expect(localStorage.getItem(QUERY_ANALYSIS_SETTINGS_KEY)).toBeNull();
  expect(onHide).toHaveBeenCalledTimes(1);
});

test('drops unsaved changes when the modal is opened again', () => {
  const store = createMockStore();
  const { getByTestId, rerender } = render(
    <QueryAnalysisSettingsModal show onHide={jest.fn()} />,
    { useRedux: true, store },
  );
  const r1Switch = () =>
    within(getByTestId('query-analysis-rule-R1')).getByLabelText(
      'Join without a join condition',
    );

  fireEvent.click(r1Switch());
  expect(r1Switch()).not.toBeChecked();

  rerender(<QueryAnalysisSettingsModal show={false} onHide={jest.fn()} />);
  rerender(<QueryAnalysisSettingsModal show onHide={jest.fn()} />);

  expect(r1Switch()).toBeChecked();
});

test('restores the defaults only after saving', () => {
  const { getByText, getByLabelText, rule, store, savedSettings } =
    setup(customSettings);

  fireEvent.click(getByText('Restore defaults'));

  expect(
    rule('R1').getByLabelText('Join without a join condition'),
  ).toBeChecked();
  expect(getByLabelText('Danger findings')).toBeChecked();
  expect(store.getActions()).toEqual([]);

  fireEvent.click(getByText('Save'));

  expect(savedSettings()).toEqual(DEFAULT_QUERY_ANALYSIS_SETTINGS);
});

test('disables the level of a rule that is turned off', () => {
  const { rule } = setup();

  expect(rule('R4').getByLabelText('Info')).toBeDisabled();
  expect(rule('R1').getByLabelText('Danger')).toBeEnabled();

  fireEvent.click(rule('R1').getByLabelText('Join without a join condition'));

  expect(rule('R1').getByLabelText('Danger')).toBeDisabled();
});

test('disables every other setting when the analysis is turned off', () => {
  const { getByText, getByLabelText, rule, savedSettings } = setup();

  fireEvent.click(getByLabelText('Analyze queries'));

  expect(
    getByLabelText('Analyze automatically when a query is run'),
  ).toBeDisabled();
  expect(getByLabelText('Danger findings')).toBeDisabled();
  expect(
    rule('R1').getByLabelText('Join without a join condition'),
  ).toBeDisabled();
  expect(rule('R1').getByLabelText('Danger')).toBeDisabled();

  fireEvent.click(getByText('Save'));

  // the other settings are kept for when the analysis is turned on again
  expect(savedSettings()).toEqual({
    ...DEFAULT_QUERY_ANALYSIS_SETTINGS,
    enabled: false,
  });
});

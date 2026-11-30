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
import type { QueryAnalysisSettings } from 'src/SqlLab/types';
import {
  DEFAULT_QUERY_ANALYSIS_SETTINGS,
  QUERY_ANALYSIS_RULE_IDS,
  QUERY_ANALYSIS_SETTINGS_KEY,
  getAnalysisLevelLabel,
  getQueryAnalysisRuleLabel,
  isLevelAtLeast,
  loadQueryAnalysisSettings,
  sanitizeQueryAnalysisSettings,
  saveQueryAnalysisSettings,
} from './queryAnalysisSettings';

afterEach(() => {
  localStorage.removeItem(QUERY_ANALYSIS_SETTINGS_KEY);
  jest.restoreAllMocks();
});

test('default settings match the designed defaults', () => {
  expect(DEFAULT_QUERY_ANALYSIS_SETTINGS).toEqual({
    enabled: true,
    autoRun: true,
    blockLevel: 'danger',
    rules: {
      R1: { enabled: true, level: 'danger' },
      R2: { enabled: true, level: 'info' },
      R3: { enabled: true, level: 'info' },
      R4: { enabled: false, level: 'info' },
      R5: { enabled: true, level: 'danger' },
    },
  });
  expect(Object.keys(DEFAULT_QUERY_ANALYSIS_SETTINGS.rules)).toEqual(
    QUERY_ANALYSIS_RULE_IDS,
  );
});

test('loads the defaults when nothing is stored', () => {
  expect(loadQueryAnalysisSettings()).toEqual(DEFAULT_QUERY_ANALYSIS_SETTINGS);
});

test('loaded defaults are a copy that can be changed safely', () => {
  const settings = loadQueryAnalysisSettings();
  settings.rules.R1.enabled = false;

  expect(DEFAULT_QUERY_ANALYSIS_SETTINGS.rules.R1.enabled).toBe(true);
  expect(loadQueryAnalysisSettings().rules.R1.enabled).toBe(true);
});

test('reads back the settings that were saved', () => {
  const settings: QueryAnalysisSettings = {
    enabled: false,
    autoRun: false,
    blockLevel: 'none',
    rules: {
      R1: { enabled: false, level: 'warning' },
      R2: { enabled: true, level: 'danger' },
      R3: { enabled: false, level: 'info' },
      R4: { enabled: true, level: 'warning' },
      R5: { enabled: true, level: 'info' },
    },
  };

  saveQueryAnalysisSettings(settings);

  expect(
    JSON.parse(localStorage.getItem(QUERY_ANALYSIS_SETTINGS_KEY) as string),
  ).toEqual(settings);
  expect(loadQueryAnalysisSettings()).toEqual(settings);
});

test.each([
  ['invalid JSON', '{not json'],
  ['a string', '"danger"'],
  ['an array', '[1, 2, 3]'],
  ['null', 'null'],
  ['an empty string', ''],
])('falls back to the defaults when the stored value is %s', (_, stored) => {
  localStorage.setItem(QUERY_ANALYSIS_SETTINGS_KEY, stored);

  expect(loadQueryAnalysisSettings()).toEqual(DEFAULT_QUERY_ANALYSIS_SETTINGS);
});

test('repairs partially corrupted settings field by field', () => {
  localStorage.setItem(
    QUERY_ANALYSIS_SETTINGS_KEY,
    JSON.stringify({
      enabled: 'yes',
      autoRun: false,
      blockLevel: 'fatal',
      rules: {
        R1: { enabled: false, level: 'catastrophic' },
        R2: 'on',
        R3: { level: 'warning' },
        R99: { enabled: true, level: 'danger' },
      },
    }),
  );

  expect(loadQueryAnalysisSettings()).toEqual({
    enabled: true,
    autoRun: false,
    blockLevel: 'danger',
    rules: {
      R1: { enabled: false, level: 'danger' },
      R2: { enabled: true, level: 'info' },
      R3: { enabled: true, level: 'warning' },
      R4: { enabled: false, level: 'info' },
      R5: { enabled: true, level: 'danger' },
    },
  });
});

test('sanitizes values that are not objects', () => {
  expect(sanitizeQueryAnalysisSettings(undefined)).toEqual(
    DEFAULT_QUERY_ANALYSIS_SETTINGS,
  );
  expect(sanitizeQueryAnalysisSettings(42)).toEqual(
    DEFAULT_QUERY_ANALYSIS_SETTINGS,
  );
  expect(sanitizeQueryAnalysisSettings({ rules: [] })).toEqual(
    DEFAULT_QUERY_ANALYSIS_SETTINGS,
  );
});

test('does not throw when the browser storage is unavailable', () => {
  jest.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
    throw new Error('storage disabled');
  });
  jest.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
    throw new Error('quota exceeded');
  });

  expect(loadQueryAnalysisSettings()).toEqual(DEFAULT_QUERY_ANALYSIS_SETTINGS);
  expect(() =>
    saveQueryAnalysisSettings(DEFAULT_QUERY_ANALYSIS_SETTINGS),
  ).not.toThrow();
});

test.each([
  ['danger', 'danger', true],
  ['warning', 'danger', false],
  ['info', 'danger', false],
  ['danger', 'warning', true],
  ['warning', 'warning', true],
  ['info', 'warning', false],
  ['info', 'info', true],
  ['danger', 'none', false],
  [null, 'info', false],
  [undefined, 'info', false],
] as const)(
  'level %s against the confirmation level %s is %s',
  (level, threshold, expected) => {
    expect(isLevelAtLeast(level, threshold)).toBe(expected);
  },
);

test('labels levels and rules', () => {
  expect(getAnalysisLevelLabel('info')).toBe('Info');
  expect(getAnalysisLevelLabel('warning')).toBe('Warning');
  expect(getAnalysisLevelLabel('danger')).toBe('Danger');
  QUERY_ANALYSIS_RULE_IDS.forEach(ruleId => {
    expect(getQueryAnalysisRuleLabel(ruleId)).not.toBe(ruleId);
  });
  expect(getQueryAnalysisRuleLabel('PARSE')).toBe('Analysis unavailable');
  expect(getQueryAnalysisRuleLabel('R99')).toBe('R99');
});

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
import { t } from '@apache-superset/core/translation';
import type {
  AnalysisLevel,
  QueryAnalysisRuleSetting,
  QueryAnalysisSettings,
} from 'src/SqlLab/types';

export const QUERY_ANALYSIS_SETTINGS_KEY = 'sqlLab.queryAnalysisSettings';

export const ANALYSIS_LEVELS: AnalysisLevel[] = ['info', 'warning', 'danger'];

export const QUERY_ANALYSIS_RULE_IDS = ['R1', 'R2', 'R3', 'R4', 'R5'];

export const DEFAULT_QUERY_ANALYSIS_SETTINGS: QueryAnalysisSettings = {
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
};

/**
 * Display name of an analysis level.
 */
export function getAnalysisLevelLabel(level: AnalysisLevel): string {
  switch (level) {
    case 'danger':
      return t('Danger');
    case 'warning':
      return t('Warning');
    default:
      return t('Info');
  }
}

/**
 * Display name of an analysis rule, or the rule ID for unknown rules.
 */
export function getQueryAnalysisRuleLabel(ruleId: string): string {
  switch (ruleId) {
    case 'R1':
      return t('Join without a join condition');
    case 'R2':
      return t('SELECT without WHERE');
    case 'R3':
      return t('SELECT *');
    case 'R4':
      return t('SELECT without LIMIT');
    case 'R5':
      return t('UPDATE or DELETE without WHERE');
    case 'PARSE':
      return t('Analysis unavailable');
    default:
      return ruleId;
  }
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

const isAnalysisLevel = (value: unknown): value is AnalysisLevel =>
  ANALYSIS_LEVELS.includes(value as AnalysisLevel);

/**
 * Whether a level reaches the level that asks for confirmation.
 */
export function isLevelAtLeast(
  level: AnalysisLevel | null | undefined,
  threshold: AnalysisLevel | 'none',
): boolean {
  if (!level || threshold === 'none') {
    return false;
  }
  return ANALYSIS_LEVELS.indexOf(level) >= ANALYSIS_LEVELS.indexOf(threshold);
}

/**
 * Builds valid settings out of a stored value, falling back to the default
 * for every field that is missing or malformed.
 */
export function sanitizeQueryAnalysisSettings(
  value: unknown,
): QueryAnalysisSettings {
  const defaults = DEFAULT_QUERY_ANALYSIS_SETTINGS;
  const stored = isRecord(value) ? value : {};
  const storedRules = isRecord(stored.rules) ? stored.rules : {};

  const rules = Object.fromEntries(
    Object.entries(defaults.rules).map(([ruleId, defaultRule]) => {
      const storedRule = storedRules[ruleId];
      const rule = isRecord(storedRule) ? storedRule : {};
      const setting: QueryAnalysisRuleSetting = {
        enabled:
          typeof rule.enabled === 'boolean'
            ? rule.enabled
            : defaultRule.enabled,
        level: isAnalysisLevel(rule.level) ? rule.level : defaultRule.level,
      };
      return [ruleId, setting];
    }),
  );

  return {
    enabled:
      typeof stored.enabled === 'boolean' ? stored.enabled : defaults.enabled,
    autoRun:
      typeof stored.autoRun === 'boolean' ? stored.autoRun : defaults.autoRun,
    blockLevel:
      stored.blockLevel === 'none' || isAnalysisLevel(stored.blockLevel)
        ? stored.blockLevel
        : defaults.blockLevel,
    rules,
  };
}

/**
 * Reads the settings from the browser. A missing or corrupted value gives the
 * defaults.
 */
export function loadQueryAnalysisSettings(): QueryAnalysisSettings {
  try {
    const stored = window.localStorage.getItem(QUERY_ANALYSIS_SETTINGS_KEY);
    return sanitizeQueryAnalysisSettings(stored ? JSON.parse(stored) : null);
  } catch {
    return sanitizeQueryAnalysisSettings(null);
  }
}

/**
 * Stores the settings in the browser. Failures (storage disabled or full) are
 * ignored: the settings still apply until the page is reloaded.
 */
export function saveQueryAnalysisSettings(
  settings: QueryAnalysisSettings,
): void {
  try {
    window.localStorage.setItem(
      QUERY_ANALYSIS_SETTINGS_KEY,
      JSON.stringify(settings),
    );
  } catch {
    // nothing to do
  }
}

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
import { useEffect, useState } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { t } from '@apache-superset/core/translation';
import {
  Button,
  Divider,
  Flex,
  Modal,
  Radio,
  Switch,
  Typography,
} from '@superset-ui/core/components';
import { setQueryAnalysisSettings } from 'src/SqlLab/actions/sqlLab';
import type {
  AnalysisLevel,
  QueryAnalysisRuleSetting,
  QueryAnalysisSettings,
  SqlLabRootState,
} from 'src/SqlLab/types';
import {
  ANALYSIS_LEVELS,
  DEFAULT_QUERY_ANALYSIS_SETTINGS,
  QUERY_ANALYSIS_RULE_IDS,
  getAnalysisLevelLabel,
  getQueryAnalysisRuleLabel,
  sanitizeQueryAnalysisSettings,
} from 'src/SqlLab/utils/queryAnalysisSettings';

export interface QueryAnalysisSettingsModalProps {
  show: boolean;
  onHide: () => void;
}

/**
 * Lets the user choose when queries are analyzed, when a confirmation is
 * asked and which rules apply. The settings are kept in the browser.
 */
const QueryAnalysisSettingsModal = ({
  show,
  onHide,
}: QueryAnalysisSettingsModalProps) => {
  const dispatch = useDispatch();
  const settings = useSelector<SqlLabRootState, QueryAnalysisSettings>(
    ({ sqlLab }) =>
      sqlLab.queryAnalysisSettings ?? DEFAULT_QUERY_ANALYSIS_SETTINGS,
  );
  const [draft, setDraft] = useState(settings);

  useEffect(() => {
    // changes that were not saved are dropped when the modal is opened again
    if (show) {
      setDraft(settings);
    }
  }, [show, settings]);

  const updateRule = (
    ruleId: string,
    changes: Partial<QueryAnalysisRuleSetting>,
  ) =>
    setDraft({
      ...draft,
      rules: {
        ...draft.rules,
        [ruleId]: { ...draft.rules[ruleId], ...changes },
      },
    });

  const save = () => {
    dispatch(setQueryAnalysisSettings(draft));
    onHide();
  };

  const levelOptions = ANALYSIS_LEVELS.map(level => ({
    value: level,
    label: getAnalysisLevelLabel(level),
  }));

  return (
    <Modal
      show={show}
      name={t('Query analysis settings')}
      title={t('Query analysis settings')}
      onHide={onHide}
      footer={
        <>
          <Button
            buttonStyle="link"
            onClick={() => setDraft(sanitizeQueryAnalysisSettings(null))}
          >
            {t('Restore defaults')}
          </Button>
          <Button onClick={onHide}>{t('Cancel')}</Button>
          <Button buttonStyle="primary" onClick={save}>
            {t('Save')}
          </Button>
        </>
      }
    >
      <Flex vertical gap="middle">
        <Flex justify="space-between" align="center">
          <span id="query-analysis-enabled">{t('Analyze queries')}</span>
          <Switch
            aria-labelledby="query-analysis-enabled"
            checked={draft.enabled}
            onChange={enabled => setDraft({ ...draft, enabled })}
          />
        </Flex>
        <Flex justify="space-between" align="center">
          <span id="query-analysis-auto-run">
            {t('Analyze automatically when a query is run')}
          </span>
          <Switch
            aria-labelledby="query-analysis-auto-run"
            checked={draft.autoRun}
            disabled={!draft.enabled}
            onChange={autoRun => setDraft({ ...draft, autoRun })}
          />
        </Flex>
        <Flex vertical gap="small">
          <span id="query-analysis-block-level">
            {t('Ask for confirmation before running')}
          </span>
          <Radio.Group
            aria-labelledby="query-analysis-block-level"
            data-test="query-analysis-block-level"
            name="query-analysis-block-level"
            value={draft.blockLevel}
            disabled={!draft.enabled}
            onChange={event =>
              setDraft({ ...draft, blockLevel: event.target.value })
            }
            options={[
              { value: 'danger', label: t('Danger findings') },
              { value: 'warning', label: t('Warning findings or higher') },
              { value: 'none', label: t('Never') },
            ]}
          />
        </Flex>
        <Divider />
        <Typography.Text strong>{t('Rules')}</Typography.Text>
        {QUERY_ANALYSIS_RULE_IDS.map(ruleId => {
          const rule = draft.rules[ruleId];
          const label = getQueryAnalysisRuleLabel(ruleId);
          return (
            <Flex
              key={ruleId}
              justify="space-between"
              align="center"
              gap="small"
              data-test={`query-analysis-rule-${ruleId}`}
            >
              <Flex align="center" gap="small">
                <Switch
                  aria-label={label}
                  checked={rule.enabled}
                  disabled={!draft.enabled}
                  onChange={enabled => updateRule(ruleId, { enabled })}
                />
                <span>{label}</span>
              </Flex>
              <Radio.Group
                aria-label={t('Level of %s', label)}
                name={`query-analysis-level-${ruleId}`}
                optionType="button"
                value={rule.level}
                disabled={!draft.enabled || !rule.enabled}
                onChange={event =>
                  updateRule(ruleId, {
                    level: event.target.value as AnalysisLevel,
                  })
                }
                options={levelOptions}
              />
            </Flex>
          );
        })}
      </Flex>
    </Modal>
  );
};

export default QueryAnalysisSettingsModal;

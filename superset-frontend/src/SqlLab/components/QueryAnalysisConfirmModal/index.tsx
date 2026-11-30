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
import { t } from '@apache-superset/core/translation';
import { css, useTheme } from '@apache-superset/core/theme';
import { Button, Checkbox, Modal } from '@superset-ui/core/components';
import type { QueryAnalysisFinding } from 'src/SqlLab/types';
import { QueryAnalysisFindingList } from '../QueryAnalysisPanel';

export interface QueryAnalysisConfirmModalProps {
  show: boolean;
  // the findings that require confirmation
  findings: QueryAnalysisFinding[];
  showStatement?: boolean;
  onConfirm: (dontAskAgain: boolean) => void;
  onCancel: () => void;
}

/**
 * Asks for confirmation before running a query with risky findings.
 */
const QueryAnalysisConfirmModal = ({
  show,
  findings,
  showStatement = false,
  onConfirm,
  onCancel,
}: QueryAnalysisConfirmModalProps) => {
  const theme = useTheme();
  const [dontAskAgain, setDontAskAgain] = useState(false);

  useEffect(() => {
    // every confirmation starts with the checkbox cleared
    if (show) {
      setDontAskAgain(false);
    }
  }, [show]);

  return (
    <Modal
      show={show}
      name={t('Confirm query run')}
      title={t('Run this query anyway?')}
      onHide={onCancel}
      footer={
        <>
          <Button onClick={onCancel}>{t('Cancel')}</Button>
          <Button buttonStyle="danger" onClick={() => onConfirm(dontAskAgain)}>
            {t('Run anyway')}
          </Button>
        </>
      }
    >
      <p>
        {t(
          'The query analysis found risky patterns. Review them before running the query.',
        )}
      </p>
      <QueryAnalysisFindingList
        findings={findings}
        showStatement={showStatement}
      />
      <div
        css={css`
          margin-top: ${theme.sizeUnit * 4}px;
        `}
      >
        <Checkbox
          checked={dontAskAgain}
          onChange={event => setDontAskAgain(event.target.checked)}
        >
          {t("Don't ask again in this tab")}
        </Checkbox>
      </div>
    </Modal>
  );
};

export default QueryAnalysisConfirmModal;

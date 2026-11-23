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
import { useSelector } from 'react-redux';
import { t } from '@apache-superset/core/translation';
import { Button, Icons } from '@superset-ui/core/components';
import useQueryEditor from 'src/SqlLab/hooks/useQueryEditor';
import type { QueryAnalysisState, SqlLabRootState } from 'src/SqlLab/types';

export interface AnalyzeQueryButtonProps {
  queryEditorId: string;
  onAnalyze: () => void;
  tooltip?: string;
  disabled?: boolean;
}

/**
 * Toolbar button that analyzes the query of an editor tab on demand.
 */
const AnalyzeQueryButton = ({
  queryEditorId,
  onAnalyze,
  tooltip = '',
  disabled = false,
}: AnalyzeQueryButtonProps) => {
  const status = useSelector<
    SqlLabRootState,
    QueryAnalysisState['status'] | undefined
  >(state => state.sqlLab.queryAnalyses?.[queryEditorId]?.status);
  const { selectedText } = useQueryEditor(queryEditorId, ['selectedText']);

  const btnText = selectedText
    ? t('Analyze selected query')
    : t('Analyze query');

  return (
    <span className="AnalyzeQueryButton">
      <Button
        color="primary"
        variant="text"
        onClick={() => onAnalyze()}
        tooltip={tooltip}
        disabled={disabled}
        loading={status === 'running'}
        icon={<Icons.BugOutlined iconSize="m" />}
        aria-label={btnText}
      />
    </span>
  );
};

export default AnalyzeQueryButton;

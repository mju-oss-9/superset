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
import {
  initialState,
  defaultQueryEditor,
  extraQueryEditor1,
} from 'src/SqlLab/fixtures';
import AnalyzeQueryButton, {
  AnalyzeQueryButtonProps,
} from 'src/SqlLab/components/AnalyzeQueryButton';

const mockStore = configureStore([thunk]);

const setup = (
  props: Partial<AnalyzeQueryButtonProps> = {},
  state: object = initialState,
) =>
  render(
    <AnalyzeQueryButton
      queryEditorId={defaultQueryEditor.id}
      onAnalyze={jest.fn()}
      {...props}
    />,
    { useRedux: true, store: mockStore(state) },
  );

test('renders the analyze button', () => {
  const { getByLabelText } = setup();

  expect(getByLabelText('Analyze query')).toBeInTheDocument();
});

test('renders the label for a selected query', () => {
  const { getByLabelText } = setup({ queryEditorId: extraQueryEditor1.id });

  expect(getByLabelText('Analyze selected query')).toBeInTheDocument();
});

test('renders the label for a selection in the unsaved editor state', () => {
  const { getByLabelText } = setup(
    {},
    {
      ...initialState,
      sqlLab: {
        ...initialState.sqlLab,
        unsavedQueryEditor: {
          id: defaultQueryEditor.id,
          selectedText: 'SELECT',
        },
      },
    },
  );

  expect(getByLabelText('Analyze selected query')).toBeInTheDocument();
});

test('calls onAnalyze when clicked', () => {
  const onAnalyze = jest.fn();
  const { getByLabelText } = setup({ onAnalyze });

  fireEvent.click(getByLabelText('Analyze query'));

  expect(onAnalyze).toHaveBeenCalledTimes(1);
});

test('does not call onAnalyze when disabled', () => {
  const onAnalyze = jest.fn();
  const { getByLabelText } = setup({ onAnalyze, disabled: true });

  expect(getByLabelText('Analyze query')).toBeDisabled();
  fireEvent.click(getByLabelText('Analyze query'));

  expect(onAnalyze).not.toHaveBeenCalled();
});

test('shows a loading state while the analysis is running', () => {
  const { getByLabelText } = setup(
    {},
    {
      ...initialState,
      sqlLab: {
        ...initialState.sqlLab,
        queryAnalyses: { [defaultQueryEditor.id]: { status: 'running' } },
      },
    },
  );

  expect(getByLabelText('Analyze query')).toHaveClass('ant-btn-loading');
});

test('is not loading when another tab is being analyzed', () => {
  const { getByLabelText } = setup(
    {},
    {
      ...initialState,
      sqlLab: {
        ...initialState.sqlLab,
        queryAnalyses: { [extraQueryEditor1.id]: { status: 'running' } },
      },
    },
  );

  expect(getByLabelText('Analyze query')).not.toHaveClass('ant-btn-loading');
});

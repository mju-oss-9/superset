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
import { fireEvent, render } from 'spec/helpers/testing-library';
import type { QueryAnalysisFinding } from 'src/SqlLab/types';
import QueryAnalysisConfirmModal, {
  QueryAnalysisConfirmModalProps,
} from 'src/SqlLab/components/QueryAnalysisConfirmModal';

const findings: QueryAnalysisFinding[] = [
  {
    rule_id: 'R1',
    level: 'danger',
    statement_index: 0,
    message: '"customers" is joined without a join condition.',
    detail: { tables: ['orders', 'customers'] },
  },
  {
    rule_id: 'R5',
    level: 'danger',
    statement_index: 1,
    message: 'DELETE without a WHERE clause changes every row of the table.',
    detail: { operation: 'DELETE', tables: ['orders'] },
  },
];

const defaultProps: QueryAnalysisConfirmModalProps = {
  show: true,
  findings,
  onConfirm: jest.fn(),
  onCancel: jest.fn(),
};

const setup = (props: Partial<QueryAnalysisConfirmModalProps> = {}) =>
  render(<QueryAnalysisConfirmModal {...defaultProps} {...props} />);

beforeEach(() => {
  jest.clearAllMocks();
});

test('renders nothing while hidden', () => {
  const { queryByText } = setup({ show: false });

  expect(queryByText('Run this query anyway?')).not.toBeInTheDocument();
});

test('summarizes the findings that need confirmation', () => {
  const { getByRole, getByTestId, getByText } = setup();

  expect(getByText('Run this query anyway?')).toBeInTheDocument();
  expect(getByTestId('query-analysis-findings').children).toHaveLength(2);
  expect(getByText('Join without a join condition')).toBeInTheDocument();
  expect(
    getByText(/"customers" is joined without a join condition\./),
  ).toBeInTheDocument();
  expect(getByText('UPDATE or DELETE without WHERE')).toBeInTheDocument();
  expect(getByRole('button', { name: 'Run anyway' })).toBeInTheDocument();
  expect(getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
});

test('shows statement numbers when asked to', () => {
  const { getByText } = setup({ showStatement: true });

  expect(getByText(/Statement 1:/)).toBeInTheDocument();
  expect(getByText(/Statement 2:/)).toBeInTheDocument();
});

test('confirms without "don\'t ask again" by default', () => {
  const onConfirm = jest.fn();
  const onCancel = jest.fn();
  const { getByRole } = setup({ onConfirm, onCancel });

  fireEvent.click(getByRole('button', { name: 'Run anyway' }));

  expect(onConfirm).toHaveBeenCalledTimes(1);
  expect(onConfirm).toHaveBeenCalledWith(false);
  expect(onCancel).not.toHaveBeenCalled();
});

test('confirms with "don\'t ask again" when the checkbox is ticked', () => {
  const onConfirm = jest.fn();
  const { getByRole, getByLabelText } = setup({ onConfirm });

  fireEvent.click(getByLabelText("Don't ask again in this tab"));
  fireEvent.click(getByRole('button', { name: 'Run anyway' }));

  expect(onConfirm).toHaveBeenCalledWith(true);
});

test('cancels from the footer button', () => {
  const onConfirm = jest.fn();
  const onCancel = jest.fn();
  const { getByRole } = setup({ onConfirm, onCancel });

  fireEvent.click(getByRole('button', { name: 'Cancel' }));

  expect(onCancel).toHaveBeenCalledTimes(1);
  expect(onConfirm).not.toHaveBeenCalled();
});

test('cancels from the close icon', () => {
  const onConfirm = jest.fn();
  const onCancel = jest.fn();
  const { getByRole } = setup({ onConfirm, onCancel });

  fireEvent.click(getByRole('button', { name: 'Close' }));

  expect(onCancel).toHaveBeenCalledTimes(1);
  expect(onConfirm).not.toHaveBeenCalled();
});

test('clears the checkbox every time the modal is opened', () => {
  const { getByLabelText, rerender } = setup();

  fireEvent.click(getByLabelText("Don't ask again in this tab"));
  expect(getByLabelText("Don't ask again in this tab")).toBeChecked();

  rerender(<QueryAnalysisConfirmModal {...defaultProps} show={false} />);
  rerender(<QueryAnalysisConfirmModal {...defaultProps} show />);

  expect(getByLabelText("Don't ask again in this tab")).not.toBeChecked();
});

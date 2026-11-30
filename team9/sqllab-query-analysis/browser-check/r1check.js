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
// Browser check of the R1 (Cartesian product) judgement on the examples DB.
// Runs like check.js, inside the official Playwright image; see REPORT.md.
const { chromium } = require('playwright');

const BASE = process.env.BASE_URL || 'http://superset-node-light:9000';
const OUT = process.env.OUT_DIR || '/out';

const M = 'WITH m AS (SELECT max(num) AS mx FROM birth_names)';
const CASES = [
  {
    name: 'single row CTE written first',
    sql: `${M} SELECT name, num, m.mx FROM m CROSS JOIN birth_names WHERE state = 'CA' LIMIT 10`,
    r1: false,
  },
  {
    name: 'CTE that wraps a single row CTE',
    sql: `${M}, w AS (SELECT * FROM m) SELECT name, num, w.mx FROM birth_names CROSS JOIN w WHERE state = 'CA' LIMIT 10`,
    r1: false,
  },
  {
    name: 'LIMIT 1 subquery',
    sql: 'SELECT l.name, p.project FROM bart_lines l CROSS JOIN (SELECT project FROM project_management ORDER BY start_time DESC LIMIT 1) p WHERE l.name IS NOT NULL',
    r1: false,
  },
  {
    name: 'ON TRUE',
    sql: 'SELECT l.name, p.project FROM bart_lines l JOIN project_management p ON TRUE WHERE l.name IS NOT NULL',
    r1: true,
  },
  {
    name: 'two groups that nothing links',
    sql: 'SELECT * FROM birth_names b, bart_lines l, project_management p, hierarchical_dataset h WHERE b.name = l.name AND p.project = h.name',
    r1: true,
  },
];

const results = [];
const record = (name, ok, detail = '') => {
  results.push({ name, ok, detail });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  -- ${detail}` : ''}`);
};

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const executed = [];
  const analyses = [];
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().includes('/api/v1/sqllab/execute/')) {
      executed.push(JSON.parse(request.postData() || '{}'));
    }
  });
  page.on('response', async response => {
    if (response.request().method() === 'POST' && response.url().includes('/api/v1/sqllab/analyze/')) {
      analyses.push(await response.json().then(body => body.result).catch(() => null));
    }
  });

  const shot = name => page.screenshot({ path: `${OUT}/${name}.png` });
  const panel = page.locator('[data-test="query-analysis-panel"]');
  const runButton = page.locator('[data-test="run-query-action"]');
  const modalTitle = page.getByText('Run this query anyway?');
  const modalButton = name =>
    page.locator('.ant-modal-footer:visible').getByRole('button', { name, exact: true });
  const setSql = async sql => {
    await page.evaluate(value => {
      const element = document.querySelector('.ace_editor');
      element.env.editor.setValue(value, -1);
      element.env.editor.focus();
    }, sql);
    await page.waitForTimeout(600);
  };
  const waitFor = async (condition, timeout = 20000) => {
    const deadline = Date.now() + timeout;
    while (!condition() && Date.now() < deadline) {
      await page.waitForTimeout(100);
    }
    return condition();
  };
  const waitForRunIdle = async () => {
    await page.waitForFunction(
      () => {
        const button = document.querySelector('[data-test="run-query-action"]');
        return button && !/Stop/.test(button.textContent || '');
      },
      null,
      { timeout: 30000 },
    );
    await page.waitForTimeout(500);
  };

  try {
    await page.goto(`${BASE}/login/`, { waitUntil: 'domcontentloaded' });
    await page.locator('input[name="username"], [data-test="username-input"]').first().fill('admin');
    await page.locator('input[name="password"], [data-test="password-input"]').first().fill('admin');
    await page.locator('[data-test="login-button"], button[type="submit"], input[type="submit"]').first().click();
    await page.waitForURL(url => !url.pathname.startsWith('/login'), { timeout: 60000 });
    await page.goto(`${BASE}/sqllab/`, { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('.ace_editor', { timeout: 120000 });
    await runButton.waitFor({ timeout: 60000 });
    record('SQL Lab loads with the analyze button', (await page.locator('[aria-label="Analyze query"]').count()) > 0);

    // --------------------- the analyze button: what R1 says about each case
    for (const [index, item] of CASES.entries()) {
      const before = analyses.length;
      await setSql(item.sql);
      await page.locator('[aria-label="Analyze query"]').click();
      const answered = await waitFor(() => analyses.length > before);
      await page.waitForTimeout(800);
      const result = analyses[analyses.length - 1];
      const r1 = !!result && result.findings.some(finding => finding.rule_id === 'R1');
      record(
        `${item.name}: R1 ${item.r1 ? 'reported' : 'not reported'}`,
        answered && r1 === item.r1,
        result ? `level=${result.level} rules=${result.findings.map(f => f.rule_id).join(',') || '-'}` : 'no answer',
      );
      const banner = (await panel.count()) ? await panel.getAttribute('class') : '';
      record(
        `${item.name}: ${item.r1 ? 'danger banner' : 'no danger banner'}`,
        item.r1 ? /ant-alert-error/.test(banner || '') : !/ant-alert-error/.test(banner || ''),
        banner || 'no banner',
      );
      await shot(`r1-${String(index + 1).padStart(2, '0')}-analyze`);
    }

    // ------------------------------- a query that R1 no longer holds back
    await setSql(CASES[0].sql);
    const before = executed.length;
    await runButton.click();
    record('single row CTE written first: Run executes it', await waitFor(() => executed.length > before));
    await page.waitForTimeout(800);
    record('single row CTE written first: no confirmation', !(await modalTitle.isVisible()));
    await waitForRunIdle();
    record(
      'single row CTE written first: the result grid shows rows',
      (await page.getByText('Aaron').count()) > 0,
    );
    await shot('r1-06-cte-first-runs');

    // --------------------------------------- a newly reported query asks
    await setSql(CASES[3].sql);
    const beforeOnTrue = executed.length;
    await runButton.click();
    await modalTitle.waitFor({ timeout: 10000 });
    // let the opening animation finish before the screenshot
    await page.waitForTimeout(800);
    record('ON TRUE: Run asks for confirmation', await modalTitle.isVisible());
    await shot('r1-07-on-true-confirm');
    await modalButton('Cancel').click();
    await modalTitle.waitFor({ state: 'hidden', timeout: 10000 });
    await page.waitForTimeout(1000);
    record('ON TRUE: Cancel does not run it', executed.length === beforeOnTrue, `execute calls=${executed.length - beforeOnTrue}`);

    // leave the editor with a harmless query
    await setSql("SELECT name, num FROM birth_names WHERE state = 'CA' LIMIT 10");
  } catch (error) {
    record('script completed', false, String(error).slice(0, 400));
    await shot('r1-99-failure').catch(() => {});
  } finally {
    const failed = results.filter(result => !result.ok);
    console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
    await browser.close();
    process.exit(failed.length ? 1 : 0);
  }
})();

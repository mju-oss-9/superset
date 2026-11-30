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
// Browser check of the SQL Lab query analysis against the local dev stack.
// Runs inside the official Playwright image; see REPORT.md for the command.
const { chromium } = require('playwright');

const BASE = process.env.BASE_URL || 'http://superset-node-light:9000';
const OUT = process.env.OUT_DIR || '/out';

const CLEAN = "SELECT name, num FROM birth_names WHERE state = 'CA' LIMIT 10";
const STAR = "SELECT * FROM birth_names WHERE gender = 'boy' LIMIT 10";
const DANGER = 'SELECT * FROM bart_lines, project_management';

const results = [];
const record = (name, ok, detail = '') => {
  results.push({ name, ok, detail });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  -- ${detail}` : ''}`);
};

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();
  const calls = { analyze: [], execute: [] };
  page.on('request', request => {
    if (request.method() !== 'POST') return;
    const url = request.url();
    if (url.includes('/api/v1/sqllab/analyze/')) {
      calls.analyze.push(JSON.parse(request.postData() || '{}'));
    }
    if (url.includes('/api/v1/sqllab/execute/')) {
      calls.execute.push(JSON.parse(request.postData() || '{}'));
    }
  });
  const pageErrors = [];
  page.on('pageerror', error => pageErrors.push(String(error)));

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
    // the editor content reaches the store through a change handler
    await page.waitForTimeout(600);
  };
  const waitForExecute = async count => {
    const deadline = Date.now() + 20000;
    while (calls.execute.length < count && Date.now() < deadline) {
      await page.waitForTimeout(100);
    }
    return calls.execute.length >= count;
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
    // ---------------------------------------------------------------- login
    await page.goto(`${BASE}/login/`, { waitUntil: 'domcontentloaded' });
    await page.locator('input[name="username"], [data-test="username-input"]').first().fill('admin');
    await page.locator('input[name="password"], [data-test="password-input"]').first().fill('admin');
    await page.locator('[data-test="login-button"], button[type="submit"], input[type="submit"]').first().click();
    await page.waitForURL(url => !url.pathname.startsWith('/login'), { timeout: 60000 });

    await page.goto(`${BASE}/sqllab/`, { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('.ace_editor', { timeout: 120000 });
    await runButton.waitFor({ timeout: 60000 });
    record('SQL Lab loads', true);

    const flagOn = await page.locator('[aria-label="Query analysis settings"]').count();
    record('feature flag is on (settings button visible)', flagOn > 0);
    record(
      'analyze button visible',
      (await page.locator('[aria-label="Analyze query"]').count()) > 0,
    );
    await shot('00-toolbar');

    // -------------------------------------------------- 1. clean query runs
    await setSql(CLEAN);
    await runButton.click();
    record('clean query: executed', await waitForExecute(1));
    await waitForRunIdle();
    record('clean query: analyzed once', calls.analyze.length === 1, `analyze calls=${calls.analyze.length}`);
    record('clean query: no banner', (await panel.count()) === 0);
    record('clean query: no modal', !(await modalTitle.isVisible()));
    await shot('01-clean-query');

    // ------------------------------------------- 2. SELECT * -> info banner
    await setSql(STAR);
    await runButton.click();
    record('SELECT *: executed', await waitForExecute(2));
    await panel.waitFor({ timeout: 10000 });
    await waitForRunIdle();
    const infoClass = await panel.getAttribute('class');
    record('SELECT *: info banner', /ant-alert-info/.test(infoClass || ''), infoClass);
    record('SELECT *: no modal', !(await modalTitle.isVisible()));
    record('SELECT *: executed SQL is the editor SQL', calls.execute[1].sql === STAR);

    // layout: the banner sits right below the editor and the editor keeps its room
    const layout = await page.evaluate(() => {
      const box = selector => {
        const element = document.querySelector(selector);
        if (!element) return null;
        const { top, bottom, left, right, height, width } = element.getBoundingClientRect();
        return { top, bottom, left, right, height, width };
      };
      return {
        editor: box('.sql-container'),
        banner: box('[data-test="query-analysis-panel"]'),
        north: box('.north-pane'),
        south: box('.SouthPane') || box('.queryPane:last-child'),
        scrollX: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      };
    });
    console.log('layout', JSON.stringify(layout));
    record(
      'layout: banner is directly below the editor',
      !!layout.editor && !!layout.banner && layout.banner.top >= layout.editor.bottom - 1 && layout.banner.top - layout.editor.bottom < 40,
      layout.editor && layout.banner ? `editor.bottom=${layout.editor.bottom.toFixed(0)} banner.top=${layout.banner.top.toFixed(0)}` : 'missing element',
    );
    record(
      'layout: editor still has room with the banner shown',
      !!layout.editor && layout.editor.height >= 60,
      layout.editor ? `editor height=${layout.editor.height.toFixed(0)}px` : '',
    );
    record(
      'layout: banner stays inside the editor pane',
      !!layout.banner && !!layout.north && layout.banner.bottom <= layout.north.bottom + 1 && layout.banner.right <= layout.north.right + 1,
      layout.banner && layout.north ? `banner.bottom=${layout.banner.bottom.toFixed(0)} pane.bottom=${layout.north.bottom.toFixed(0)}` : '',
    );
    record('layout: no horizontal page scroll', !layout.scrollX);
    await shot('02-select-star-info-banner');

    // collapse / expand
    await page.getByRole('button', { name: 'Hide details' }).click();
    record('banner: details collapse', (await page.locator('[data-test="query-analysis-findings"]').count()) === 0);
    await shot('03-banner-collapsed');
    await page.getByRole('button', { name: 'Show details' }).click();
    record('banner: details expand', (await page.locator('[data-test="query-analysis-findings"]').count()) === 1);

    // ------------------------------ 3. comma join -> danger banner + modal
    await setSql(DANGER);
    await runButton.click();
    await modalTitle.waitFor({ timeout: 10000 });
    await page.waitForTimeout(800);
    record('comma join: confirmation modal opens', await modalTitle.isVisible());
    record('comma join: not executed before confirmation', calls.execute.length === 2, `execute calls=${calls.execute.length}`);
    const dangerClass = await panel.getAttribute('class');
    record('comma join: danger banner', /ant-alert-error/.test(dangerClass || ''), dangerClass);
    await shot('04-danger-confirm-modal');

    await modalButton('Cancel').click();
    await modalTitle.waitFor({ state: 'hidden', timeout: 10000 });
    await page.waitForTimeout(1500);
    record('comma join: Cancel does not run the query', calls.execute.length === 2, `execute calls=${calls.execute.length}`);
    await shot('05-danger-after-cancel');

    await runButton.click();
    await modalTitle.waitFor({ timeout: 10000 });
    await modalButton('Run anyway').click();
    record('comma join: "Run anyway" runs the query', await waitForExecute(3));
    record('comma join: executed SQL is the editor SQL', calls.execute[2] && calls.execute[2].sql === DANGER);
    await waitForRunIdle();
    await shot('06-danger-run-anyway');

    // -------------------------------------- 4. manual analysis, no execution
    const executeBefore = calls.execute.length;
    const analyzeBefore = calls.analyze.length;
    await page.locator('[aria-label="Analyze query"]').click();
    await page.waitForTimeout(1500);
    record('analyze button: analyzes', calls.analyze.length === analyzeBefore + 1);
    record('analyze button: does not run the query', calls.execute.length === executeBefore);
    record('analyze button: no modal', !(await modalTitle.isVisible()));

    // ------------------------------------------- 5. settings: turn R1 off
    await page.locator('[aria-label="Query analysis settings"]').click();
    const r1 = page.locator('[data-test="query-analysis-rule-R1"]');
    await r1.waitFor({ timeout: 10000 });
    await page.waitForTimeout(600);
    await shot('07-settings-modal');
    await r1.getByRole('switch').click();
    await modalButton('Save').click();
    await r1.waitFor({ state: 'hidden', timeout: 10000 });
    const stored = await page.evaluate(() => localStorage.getItem('sqlLab.queryAnalysisSettings'));
    record('settings: saved to localStorage', !!stored && JSON.parse(stored).rules.R1.enabled === false, stored || 'null');

    const executeBeforeR1 = calls.execute.length;
    await runButton.click();
    record('R1 off: comma join runs right away', await waitForExecute(executeBeforeR1 + 1));
    const lastAnalyze = calls.analyze[calls.analyze.length - 1];
    record('R1 off: request carries the setting', lastAnalyze.rules && lastAnalyze.rules.R1.enabled === false);
    await page.waitForTimeout(800);
    record('R1 off: no modal', !(await modalTitle.isVisible()));
    await waitForRunIdle();
    const r1OffClass = (await panel.count()) ? await panel.getAttribute('class') : '';
    record('R1 off: banner drops to info', /ant-alert-info/.test(r1OffClass || ''), r1OffClass);
    await shot('08-r1-off-runs-directly');

    // settings survive a reload
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForSelector('.ace_editor', { timeout: 120000 });
    await page.locator('[aria-label="Query analysis settings"]').click();
    await r1.waitFor({ timeout: 10000 });
    record('settings: R1 still off after reload', (await r1.getByRole('switch').getAttribute('aria-checked')) === 'false');
    await modalButton('Restore defaults').click();
    record('settings: restore defaults turns R1 on', (await r1.getByRole('switch').getAttribute('aria-checked')) === 'true');
    await modalButton('Save').click();
    await r1.waitFor({ state: 'hidden', timeout: 10000 });

    // ------------------------------- 6. "don't ask again in this tab"
    await setSql(DANGER);
    await runButton.click();
    await modalTitle.waitFor({ timeout: 10000 });
    await page.getByLabel("Don't ask again in this tab").check();
    await shot('09-dont-ask-again');
    const beforeSkip = calls.execute.length;
    await modalButton('Run anyway').click();
    await waitForExecute(beforeSkip + 1);
    await waitForRunIdle();
    await runButton.click();
    record("don't ask again: next run is not held back", await waitForExecute(beforeSkip + 2));
    await page.waitForTimeout(800);
    record("don't ask again: no modal", !(await modalTitle.isVisible()));
    await waitForRunIdle();

    // ------------------------ 6b. keyboard shortcuts in the real editor
    // reloading clears "don't ask again", which only lasts for the page load
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForSelector('.ace_editor', { timeout: 120000 });
    await runButton.waitFor({ timeout: 60000 });
    const TWO = `${CLEAN};\n${DANGER}`;
    const focusEditorAt = async (line, column) => {
      await page.evaluate(
        ([row, col]) => {
          const { editor } = document.querySelector('.ace_editor').env;
          editor.focus();
          editor.clearSelection();
          editor.moveCursorTo(row, col);
        },
        [line, column],
      );
      await page.waitForTimeout(300);
    };

    // Ctrl+Enter runs the whole editor content
    await setSql(TWO);
    await focusEditorAt(0, 3);
    let analyzeCount = calls.analyze.length;
    let executeCount = calls.execute.length;
    await page.keyboard.press('Control+Enter');
    await modalTitle.waitFor({ timeout: 10000 });
    record('Ctrl+Enter: analyzes the whole editor content', calls.analyze.length === analyzeCount + 1 && calls.analyze[calls.analyze.length - 1].sql === TWO);
    record('Ctrl+Enter: dangerous script is held back', calls.execute.length === executeCount);
    record('Ctrl+Enter: modal names the statement', await page.getByRole('dialog').getByText(/Statement 2:/).isVisible());
    // let the opening animation of the modal finish before the screenshot
    await page.waitForTimeout(800);
    await shot('10-hotkey-two-statements-modal');
    await modalButton('Cancel').click();
    await modalTitle.waitFor({ state: 'hidden', timeout: 10000 });

    // Ctrl+Shift+Enter runs only the statement under the cursor
    await focusEditorAt(0, 3);
    analyzeCount = calls.analyze.length;
    executeCount = calls.execute.length;
    await page.keyboard.press('Control+Shift+Enter');
    record('Ctrl+Shift+Enter on statement 1: runs it right away', await waitForExecute(executeCount + 1));
    record('Ctrl+Shift+Enter on statement 1: only that statement is analyzed', calls.analyze[calls.analyze.length - 1].sql.trim().replace(/;$/, '') === CLEAN, JSON.stringify(calls.analyze[calls.analyze.length - 1].sql));
    record('Ctrl+Shift+Enter on statement 1: only that statement runs', calls.execute[calls.execute.length - 1].sql === calls.analyze[calls.analyze.length - 1].sql, JSON.stringify(calls.execute[calls.execute.length - 1].sql));
    await page.waitForTimeout(800);
    record('Ctrl+Shift+Enter on statement 1: no modal', !(await modalTitle.isVisible()));
    await waitForRunIdle();

    await focusEditorAt(1, 3);
    analyzeCount = calls.analyze.length;
    executeCount = calls.execute.length;
    await page.keyboard.press('Control+Shift+Enter');
    await modalTitle.waitFor({ timeout: 10000 });
    record('Ctrl+Shift+Enter on statement 2: only that statement is analyzed', calls.analyze[calls.analyze.length - 1].sql.trim() === DANGER, JSON.stringify(calls.analyze[calls.analyze.length - 1].sql));
    record('Ctrl+Shift+Enter on statement 2: held back', calls.execute.length === executeCount);
    const selectionAfter = await page.evaluate(() => document.querySelector('.ace_editor').env.editor.getSelectedText());
    record('Ctrl+Shift+Enter on statement 2: the selection is already cleared', selectionAfter === '', JSON.stringify(selectionAfter));
    await modalButton('Run anyway').click();
    record('Ctrl+Shift+Enter on statement 2: "Run anyway" runs', await waitForExecute(executeCount + 1));
    record('Ctrl+Shift+Enter on statement 2: the analyzed statement runs, not the whole editor', calls.execute[calls.execute.length - 1].sql.trim() === DANGER, JSON.stringify(calls.execute[calls.execute.length - 1].sql));
    await waitForRunIdle();

    // leave a harmless query in the tab
    await setSql(CLEAN);
    record('no uncaught page errors', pageErrors.length === 0, pageErrors.slice(0, 3).join(' | '));

    // ---------------------- 7. feature flag off (in the browser only)
    // The backend flag stays on. The page is loaded with the flag forced off
    // in the frontend, which is the same code path as a server without it.
    const offContext = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      storageState: await context.storageState(),
    });
    await offContext.addInitScript(() => {
      let flags;
      Object.defineProperty(window, 'featureFlags', {
        configurable: true,
        get: () => flags,
        set: value => {
          flags = { ...value, SQLLAB_QUERY_ANALYSIS: false };
        },
      });
    });
    const offPage = await offContext.newPage();
    const offCalls = { analyze: 0, execute: [] };
    offPage.on('request', request => {
      if (request.method() !== 'POST') return;
      if (request.url().includes('/api/v1/sqllab/analyze/')) offCalls.analyze += 1;
      if (request.url().includes('/api/v1/sqllab/execute/')) {
        offCalls.execute.push(JSON.parse(request.postData() || '{}'));
      }
    });
    await offPage.goto(`${BASE}/sqllab/`, { waitUntil: 'domcontentloaded' });
    await offPage.waitForSelector('.ace_editor', { timeout: 120000 });
    const offRun = offPage.locator('[data-test="run-query-action"]');
    await offRun.waitFor({ timeout: 60000 });
    record('flag off: no settings button', (await offPage.locator('[aria-label="Query analysis settings"]').count()) === 0);
    record('flag off: no analyze button', (await offPage.locator('[aria-label="Analyze query"]').count()) === 0);
    await offPage.evaluate(value => {
      const element = document.querySelector('.ace_editor');
      element.env.editor.setValue(value, -1);
    }, DANGER);
    await offPage.waitForTimeout(600);
    await offRun.click();
    const offDeadline = Date.now() + 20000;
    while (offCalls.execute.length < 1 && Date.now() < offDeadline) {
      await offPage.waitForTimeout(100);
    }
    record('flag off: comma join runs right away', offCalls.execute.length === 1 && offCalls.execute[0].sql === DANGER);
    await offPage.waitForTimeout(1500);
    record('flag off: no analysis request', offCalls.analyze === 0, `analyze calls=${offCalls.analyze}`);
    record('flag off: no modal', !(await offPage.getByText('Run this query anyway?').isVisible()));
    record('flag off: no banner', (await offPage.locator('[data-test="query-analysis-panel"]').count()) === 0);
    await offPage.screenshot({ path: `${OUT}/11-flag-off.png` });
    await offPage.evaluate(value => {
      document.querySelector('.ace_editor').env.editor.setValue(value, -1);
    }, CLEAN);
    await offPage.waitForTimeout(800);
    await offContext.close();
  } catch (error) {
    record('script completed', false, String(error).slice(0, 400));
    await shot('99-failure').catch(() => {});
  } finally {
    const failed = results.filter(result => !result.ok);
    console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
    console.log(`analyze calls: ${calls.analyze.length}, execute calls: ${calls.execute.length}`);
    await browser.close();
    process.exit(failed.length ? 1 : 0);
  }
})();

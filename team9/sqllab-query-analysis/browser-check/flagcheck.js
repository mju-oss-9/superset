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
// Checks SQL Lab with the feature flag turned off on the server.
const { chromium } = require('playwright');

const BASE = process.env.BASE_URL || 'http://superset.local:9000';
const OUT = process.env.OUT_DIR || '/out';
const DANGER = 'SELECT * FROM bart_lines, project_management';
const CLEAN = "SELECT name, num FROM birth_names WHERE state = 'CA' LIMIT 10";

(async () => {
  const browser = await chromium.launch();
  const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
  const calls = { analyze: 0, execute: [] };
  page.on('request', request => {
    if (request.method() !== 'POST') return;
    if (request.url().includes('/api/v1/sqllab/analyze/')) calls.analyze += 1;
    if (request.url().includes('/api/v1/sqllab/execute/')) calls.execute.push(JSON.parse(request.postData() || '{}'));
  });
  let failed = 0;
  const record = (name, ok, detail = '') => {
    if (!ok) failed += 1;
    console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  -- ${detail}` : ''}`);
  };
  try {
    await page.goto(`${BASE}/login/`, { waitUntil: 'domcontentloaded' });
    await page.locator('input[name="username"], [data-test="username-input"]').first().fill('admin');
    await page.locator('input[name="password"], [data-test="password-input"]').first().fill('admin');
    await page.locator('[data-test="login-button"], button[type="submit"], input[type="submit"]').first().click();
    await page.waitForURL(url => !url.pathname.startsWith('/login'), { timeout: 60000 });
    await page.goto(`${BASE}/sqllab/`, { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('.ace_editor', { timeout: 120000 });
    const run = page.locator('[data-test="run-query-action"]');
    await run.waitFor({ timeout: 60000 });
    const serverFlag = await page.evaluate(() => window.featureFlags && window.featureFlags.SQLLAB_QUERY_ANALYSIS);
    record('server flag is off in the bootstrap data', !serverFlag, `SQLLAB_QUERY_ANALYSIS=${serverFlag}`);
    record('no settings button', (await page.locator('[aria-label="Query analysis settings"]').count()) === 0);
    record('no analyze button', (await page.locator('[aria-label="Analyze query"]').count()) === 0);
    await page.evaluate(value => document.querySelector('.ace_editor').env.editor.setValue(value, -1), DANGER);
    await page.waitForTimeout(600);
    await run.click();
    const deadline = Date.now() + 20000;
    while (calls.execute.length < 1 && Date.now() < deadline) await page.waitForTimeout(100);
    record('comma join runs right away', calls.execute.length === 1 && calls.execute[0].sql === DANGER);
    await page.waitForTimeout(1500);
    record('no analysis request', calls.analyze === 0);
    record('no modal', !(await page.getByText('Run this query anyway?').isVisible()));
    record('no banner', (await page.locator('[data-test="query-analysis-panel"]').count()) === 0);
    await page.screenshot({ path: `${OUT}/11-server-flag-off.png` });
    await page.evaluate(value => document.querySelector('.ace_editor').env.editor.setValue(value, -1), CLEAN);
    await page.waitForTimeout(800);
  } catch (error) {
    record('script completed', false, String(error).slice(0, 300));
  }
  await browser.close();
  process.exit(failed ? 1 : 0);
})();

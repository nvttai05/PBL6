/* Real weights, generated inputs, isolated Python dev web; never touches COM. */
const { chromium, expect } = require('../product/frontend/node_modules/@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
(async () => {
  const out = process.env.DEV_MODELS_OUTPUT, ids = JSON.parse(process.env.DEV_MODELS_IDS);
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const errors = [], results = [];
  try {
    const context = await browser.newContext({ baseURL: process.env.DEV_MODELS_URL, viewport: { width: 1440, height: 1000 } });
    const page = await context.newPage();page.on('pageerror', e => errors.push(e.message));
    await page.goto('/');
    await page.locator('[data-page="library"]').click();
    await expect(page.locator('#sample-library-body tr')).toHaveCount(3);
    await page.locator('#library-search').fill('duong');
    await expect(page.locator('#sample-library-body tr')).toHaveCount(1);
    await page.locator(`[data-select-trial="${ids[0]}"]`).check();
    await page.locator('#library-search').fill('tai');
    await expect(page.locator('#sample-library-body tr')).toHaveCount(1);
    await page.locator(`[data-select-trial="${ids[1]}"]`).check();
    await page.locator('#save-comparison-selection').click();
    expect(await page.evaluate(() => JSON.parse(localStorage.getItem('robonose.comparison-selection.v1')).length)).toBe(2);
    await page.locator('#clear-comparison-selection').click();
    expect(await page.evaluate(() => JSON.parse(localStorage.getItem('robonose.comparison-selection.v1')))).toEqual([]);
    await page.reload();await page.locator('[data-page="library"]').click();
    await expect(page.locator('#sample-library-body input:checked')).toHaveCount(0);
    for (const id of ids.slice(1)) await page.locator(`[data-select-trial="${id}"]`).check();
    await page.locator('#save-comparison-selection').click();
    await page.screenshot({ path:path.join(out,'library-desktop.png'),fullPage:true,animations:'disabled' });
    await page.locator('[data-page="comparison"]').click();
    await page.locator('#reference-id').fill(ids[0]);
    await expect(page.locator('#comparison-model option')).toHaveCount(14);
    await expect(page.locator('#comparison-model optgroup')).toHaveCount(3);
    const identity = (await (await page.request.get('/api/health')).json()).model;
    for (const key of ['legacy_rescnn64','v3','v4','features36','ensemble_vote','ensemble_rank','ensemble_score']) {
      await page.locator('#comparison-model').selectOption(key);
      const response = page.waitForResponse(r => r.url().endsWith('/api/inference/compare') && r.request().method()==='POST');
      await page.locator('#comparison-button').click();
      const r = await response;expect(r.status()).toBe(202);
      const job = await r.json();
      await expect.poll(async () => {
        const jobs=(await (await page.request.get('/api/inference/results')).json()).jobs;
        return jobs.find(j => j.job_id===job.job_id)?.state;
      },{ timeout:75000 }).toBe('SUCCEEDED');
      const jobs=(await (await page.request.get('/api/inference/results')).json()).jobs;
      const result=jobs.find(j => j.job_id===job.job_id).result;results.push(result);
      expect(result.model_key).toBe(key);expect(result.synthetic_prediction).toBe(false);
      await expect(page.locator('#comparison-result .rank-item')).toHaveCount(2);
      if(key==='features36') await expect(page.locator('.euclidean-score')).toHaveCount(2);
      if(key.startsWith('ensemble_')) {
        expect(result.profile.weights).toEqual({v3:1/3,v4:1/3,features36:1/3});
        expect(result.used_count).toBe(2);expect(result.trace_saved).toBe(true);
        await expect(page.locator('#comparison-result .rank-track')).toHaveCount(0);
        await expect(page.locator('.ensemble-summary')).toContainText('1/3');
        if(key==='ensemble_score') await expect(page.locator('.ensemble-warning')).toContainText('Min-Max');
        for (const [label,width,height] of [['desktop',1440,1000],['mobile',390,844]]) {
          await page.setViewportSize({width,height});
          await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth<=innerWidth)).toBe(true);
          expect(await page.locator('.ensemble-components').first().evaluate(e=>e.getBoundingClientRect().width)).toBeGreaterThan(250);
          expect(await page.locator('.ensemble-components > span').first().evaluate(e=>e.getBoundingClientRect().width)).toBeGreaterThan(110);
          await page.locator('.ensemble-score').first().scrollIntoViewIfNeeded();
          await expect(page.locator('.ensemble-score').first()).toBeInViewport();
          await page.evaluate(() => window.scrollTo(0,0));
          await page.screenshot({path:path.join(out,`${key}-${label}.png`),fullPage:true,animations:'disabled'});
        }
        await page.setViewportSize({width:1440,height:1000});
      }
    }
    expect((await (await page.request.get('/api/health')).json()).model).toEqual(identity);
    // UI-only state fixtures from a real result; no artificial score is submitted to backend.
    const stateFixture=structuredClone(results.find(r=>r.model_key==='ensemble_vote'));
    stateFixture.status='NO_CONSENSUS';stateFixture.winner_id=null;
    await page.evaluate(r=>renderComparison(r),stateFixture);
    await expect(page.locator('.ensemble-summary')).toContainText('Chưa đồng thuận');
    stateFixture.status='TIED';
    await page.evaluate(r=>renderComparison(r),stateFixture);
    await expect(page.locator('.ensemble-summary')).toContainText('Đồng hạng');
    await page.locator('#comparison-model').selectOption('v3');
    await expect(page.locator('.ensemble-summary')).toHaveCount(1);
    await page.evaluate(r=>renderComparison(r),results.find(r=>r.model_key==='features36'));
    await page.locator('#comparison-model').selectOption('features36');
    for (const [label,width,height] of [['desktop',1440,1000],['mobile',390,844]]) {
      await page.setViewportSize({width,height});await page.evaluate(() => window.scrollTo(0,0));
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth<=innerWidth)).toBe(true);
      expect(await page.locator('#comparison-result').evaluate(e => e.getBoundingClientRect().height)).toBeGreaterThanOrEqual(250);
      await page.locator('.euclidean-score').first().scrollIntoViewIfNeeded();
      await expect(page.locator('.euclidean-score').first()).toBeInViewport();
      await page.evaluate(() => window.scrollTo(0,0));
      await page.screenshot({path:path.join(out,`comparison-${label}.png`),fullPage:true,animations:'disabled'});
    }
    expect(errors).toEqual([]);
    fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({passed:true,errors,results},null,2));
    console.log('PASS: seven real model jobs, equal weights, trace, ensemble metrics, UI tie/no consensus, search, clear, identity unchanged, desktop/mobile.');
  } finally { await browser.close(); }
})().catch(e => { console.error(e);process.exitCode=1; });

const { chromium, expect }=require('../product/frontend/node_modules/@playwright/test');
const fs=require('node:fs'),path=require('node:path');
(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true});
  const ids=JSON.parse(process.env.MULTI_IDS),out=process.env.MULTI_OUTPUT,errors=[];
  try{
    const context=await browser.newContext({baseURL:process.env.MULTI_URL,viewport:{width:1920,height:1200}});
    const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
    await page.goto('/');await page.locator('[data-page="library"]').click();
    await expect(page.locator('#sample-library-body tr')).toHaveCount(4);
    for(const id of ids.slice(1))await page.locator(`[data-select-trial="${id}"]`).check();
    await page.locator('#save-comparison-selection').click();
    await page.locator('[data-page="comparison"]').click();
    await expect(page.locator('#comparison-model option')).toHaveCount(14);
    for(const key of ['handoff_dms','handoff_moe','handoff_rerank','handoff_multi_rerank']){
      await expect(page.locator(`#comparison-model option[value="${key}"]`)).toBeDisabled();
    }
    const blocked=await page.request.post('/api/inference/compare',{data:{reference_id:ids[0],candidate_ids:ids.slice(1),model_key:'handoff_dms'}});
    expect(blocked.status()).toBe(400);
    const originalIdentity=(await(await page.request.get('/api/health')).json()).model;
    await page.locator('#reference-id').fill(ids[0]);
    const run=async()=>{
      const submitted=page.waitForResponse(r=>r.url().endsWith('/api/inference/compare') && r.request().method()==='POST');
      await page.locator('#comparison-button').click();
      const response=await submitted;expect(response.status()).toBe(202);const job=await response.json();
      await expect.poll(async()=>{
        const jobs=(await(await page.request.get('/api/inference/results')).json()).jobs;
        const found=jobs.find(j=>j.job_id===job.job_id);
        if(found?.state==='FAILED')throw Error(found.error);
        return found?.state;
      },{timeout:180000}).toBe('SUCCEEDED');
      const jobs=(await(await page.request.get('/api/inference/results')).json()).jobs;
      return jobs.find(j=>j.job_id===job.job_id).result;
    };
    const individual=[];
    for(const key of ['handoff_gallery_z_bme','handoff_fixed_z_bme']){
      await page.locator('#comparison-model').selectOption(key);
      await expect(page.locator('#comparison-model-detail')).toContainText('Tái dựng');
      const result=await run();individual.push(result);
      expect(result.original_runtime_parity).toBe(false);
      await expect(page.locator('#comparison-result')).toContainText('THỬ NGHIỆM');
      await expect(page.locator('#comparison-result .rank-item')).toHaveCount(3);
      await page.screenshot({path:path.join(out,`${key}-desktop.png`),fullPage:true,animations:'disabled'});
    }
    await page.locator('#comparison-multi-mode').check();
    await page.locator('#multi-clear').click();await expect(page.locator('#comparison-button')).toBeDisabled();
    await page.locator('#multi-select-available').click();
    await expect(page.locator('[data-multi-pipeline]:checked')).toHaveCount(9);
    const result=await run();expect(result.rows.length).toBe(9);expect(result.used_count).toBe(3);
    await expect(page.locator('.multi-table tbody tr')).toHaveCount(9);
    await expect(page.locator('.multi-table thead')).toContainText('Top 3');
    for(const row of result.rows){
      expect(row.top3.length).toBe(3);
      if(row.model_key.startsWith('handoff_'))expect(row.result.original_runtime_parity).toBe(false);
    }
    await expect(page.locator('.multi-table')).toContainText('Euclid ↓');
    await expect(page.locator('.multi-table')).toContainText('Cosine ↑');
    await expect(page.locator('.multi-table')).toContainText('phiếu /3');
    await expect(page.locator('.multi-table')).toContainText('RRF ↑');
    expect(result.cache_stats.model_loads).toEqual({legacy_rescnn64:1,v3:1,v4:1,features36:1,v4_unfiltered:1});
    for(const size of [{width:1920,height:1200},{width:1440,height:1000}]){
      await page.setViewportSize(size);
      await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
      await page.screenshot({path:path.join(out,`multi-top3-${size.width}.png`),fullPage:true,animations:'disabled'});
    }
    await page.locator('[data-multi-details="8"]').click();
    await expect(page.locator('#multi-result-detail')).toContainText('USER_APPROVED_RECONSTRUCTION_NOT_ORIGINAL_PARITY');
    const one=page.locator('.multi-table tbody').innerText();expect((await one).includes('0.')).toBe(true);
    expect((await(await page.request.get('/api/health')).json()).model).toEqual(originalIdentity);
    expect(errors).toEqual([]);
    fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({passed:true,desktop_only:true,errors,result,individual},null,2));
    console.log('PASS: desktop, 9 active pipelines, common gallery Top3, metric labels, cache, 4 blocked learned heads, BME reconstruction provenance, identity unchanged.');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

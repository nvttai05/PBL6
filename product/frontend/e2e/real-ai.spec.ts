import { test, expect } from '@playwright/test'
import path from 'node:path'

test('@real-ai real models with Product gallery, synthetic signals, desktop and mobile', async ({ page }) => {
  test.skip(process.env.ROBONOSE_REAL_AI !== '1', 'Isolated real-model runner only')
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  const login = await page.request.post('/api/v1/auth/login', { data: { username: process.env.ROBONOSE_E2E_ADMIN, password: process.env.ROBONOSE_E2E_PASSWORD } })
  expect(login.status()).toBe(200)
  const csrf = (await login.json()).csrf_token
  const ref = process.env.ROBONOSE_AI_REFERENCE!, query = process.env.ROBONOSE_AI_QUERY!, person = process.env.ROBONOSE_AI_PERSON!
  async function infer(sample: string, task: string) {
    const r = await page.request.post(`/api/v1/samples/${sample}/inferences`, { headers: { 'X-CSRF-Token': csrf }, data: { task, target_person_id: ['REFERENCE', 'VERIFICATION'].includes(task) ? person : null, idempotency_key: crypto.randomUUID() } })
    expect(r.status()).toBe(202)
    const id = (await r.json()).id
    await expect.poll(async () => (await (await page.request.get('/api/v1/inferences/' + id)).json()).status).toBe('SUCCEEDED')
    return (await (await page.request.get('/api/v1/inferences/' + id)).json())
  }
  const status = await (await page.request.get('/api/v1/models/status')).json()
  expect(status.IDENTIFICATION.synthetic).toBe(false)
  expect(status.IDENTIFICATION.calibrated).toBe(false)
  await infer(ref, 'REFERENCE')
  expect((await infer(query, 'IDENTIFICATION')).payload.decision).toBe('RANKED_ONLY')
  expect(['DETECTED', 'NOT_DETECTED']).toContain((await infer(query, 'COFFEE')).payload.decision)
  await page.goto('/admin/samples?sample=' + query)
  await page.getByText('Lịch sử phân tích', { exact: true }).click()
  await page.getByRole('button', { name: 'Chi tiết kết quả', exact: true }).first().click()
  await expect(page.getByRole('table').first()).toContainText('Danh tính thử tổng hợp')
  await expect(page.getByText(/không phải xác suất xác nhận/).first()).toBeVisible()
  await expect(page.locator('.sample-detail .badge').filter({ hasText: 'SIMULATED' })).toBeVisible()
  for (const [name, width, height] of [['desktop', 1440, 960]] as const) {
    await page.setViewportSize({ width, height })
    if (width < 760) await expect.poll(() => page.locator('.sidebar').evaluate(e => e.getBoundingClientRect().right)).toBeLessThanOrEqual(1)
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: path.join(process.env.ROBONOSE_E2E_OUTPUT!, `real-ai-${name}.png`), fullPage: true, animations: 'disabled' })
  }
  await page.goto('/admin/device')
  await page.getByRole('button', { name: 'AI Engine', exact: true }).click()
  await expect(page.getByText('Model thật · Chưa hiệu chuẩn').first()).toBeVisible()
  await page.screenshot({ path: path.join(process.env.ROBONOSE_E2E_OUTPUT!, 'real-ai-status.png'), fullPage: true })
  expect(errors).toEqual([])
})

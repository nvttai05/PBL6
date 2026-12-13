import { test, expect } from '@playwright/test'
import path from 'node:path'

test('Saved query becomes selected person reference, then a different query verifies', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  const username = 'reference' + Date.now(), password = 'reference-test-password-123'
  expect((await page.request.post('/api/v1/auth/register', { data: { username, display_name: 'User đổi reference', password } })).status()).toBe(201)
  const token = (await (await page.request.post('/api/v1/auth/login', { data: { username, password } })).json()).csrf_token
  const post = (url: string, data: unknown) => page.request.post('/api/v1' + url, { headers: { 'X-CSRF-Token': token }, data })
  const get = async (url: string) => (await page.request.get('/api/v1' + url)).json()
  const person = await (await post('/persons', { display_name: 'Tai thử', consent: true })).json()
  async function collect(purpose: string, name: string) {
    const response = await post('/measurements', { purpose, name, person_id: purpose === 'ENROLLMENT' ? person.id : null, idempotency_key: crypto.randomUUID() })
    expect(response.status()).toBe(202)
    const id = (await response.json()).id
    await expect.poll(async () => (await get('/measurements/' + id)).status, { timeout: 15000 }).toBe('COMPLETED')
    return (await get('/measurements/' + id)).sample_id as string
  }
  const old = await collect('ENROLLMENT', 'Tai_dangky_cu')
  const chosen = await collect('IDENTIFICATION', 'Tai_xacminh_01')
  const query = await collect('IDENTIFICATION', 'Tai_xacminh_02')
  const before = await get('/samples/' + chosen)
  await page.goto('/app/persons')
  await page.getByRole('button', { name: 'Tai thử', exact: true }).click()
  const profile = page.getByRole('region', { name: 'Mẫu đăng ký của Tai thử' })
  await expect(profile.getByText('Tai_dangky_cu', { exact: true })).toBeVisible()
  await profile.getByLabel('Chọn mẫu làm mẫu đăng ký', { exact: true }).selectOption(chosen)
  await profile.getByRole('button', { name: 'Đặt làm mẫu đăng ký', exact: true }).click()
  await expect(profile.getByText(/Đã đặt Tai_xacminh_01 làm mẫu đăng ký/)).toBeVisible()
  await expect(profile.getByText('Đã chuẩn bị AI. Có thể dùng mẫu query khác để xác minh.')).toBeVisible()
  expect((await get('/samples/' + old)).reference_status).toBe('REVOKED')
  const after = await get('/samples/' + chosen)
  expect(after.reference_person_id).toBe(person.id)
  expect(after.raw_sha256).toBe(before.raw_sha256)
  expect(after.qc.ai_ready).toBe(true)
  for (const [name, width, height] of [['desktop', 1440, 960], ['mobile', 390, 844]] as const) {
    await page.setViewportSize({ width, height })
    await page.evaluate(() => { if (document.activeElement instanceof HTMLElement) document.activeElement.blur(); window.scrollTo(0, 0) })
    if (width < 760) await expect.poll(() => page.locator('.sidebar').evaluate(e => e.getBoundingClientRect().right)).toBeLessThanOrEqual(1)
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: path.join(process.env.ROBONOSE_E2E_OUTPUT!, `person-reference-${name}.png`), fullPage: true, animations: 'disabled' })
  }
  await page.goto('/app/history?sample=' + query)
  await page.getByLabel('Tác vụ AI', { exact: true }).selectOption('VERIFICATION')
  await page.getByLabel('Danh tính đối sánh', { exact: true }).selectOption(person.id)
  const request = page.waitForResponse(r => r.url().endsWith('/inferences') && r.request().method() === 'POST')
  await page.locator('.ai-actions').getByRole('button', { name: 'Xác minh danh tính', exact: true }).click()
  const job = (await (await request).json()).id
  await expect.poll(async () => (await get('/inferences/' + job)).status).toBe('SUCCEEDED')
  expect((await get('/inferences/' + job)).payload.reference_snapshot.map((r: { sample_id: string }) => r.sample_id)).toEqual([chosen])
  expect(errors).toEqual([])
})

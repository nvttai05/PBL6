import { test, expect } from '@playwright/test'
import path from 'node:path'

test('User session power controls, compact five-line chart and eight registration plots', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  const username = 'session' + Date.now(), password = 'session-test-password-123'
  expect((await page.request.post('/api/v1/auth/register', { data: { username, display_name: 'User giám sát', password } })).status()).toBe(201)
  const response = await page.request.post('/api/v1/auth/login', { data: { username, password } })
  const token = (await response.json()).csrf_token
  const person = await (await page.request.post('/api/v1/persons', { headers: { 'X-CSRF-Token': token }, data: { display_name: 'Người thử tín hiệu', consent: true } })).json()
  const get = async (url: string) => (await page.request.get('/api/v1' + url)).json()
  await page.goto('/app')
  await expect(page.getByRole('button', { name: 'Bật hệ thống thu mùi' })).toBeEnabled()
  await page.getByRole('button', { name: 'Bật hệ thống thu mùi' }).click()
  await expect.poll(async () => (await get('/device/status')).station_status).toBe('READY')
  const overview = page.getByRole('region', { name: 'Tổng quan tín hiệu năm cảm biến' })
  await expect(overview.getByRole('img')).toHaveCount(1)
  await expect(overview.locator('path[data-sensor]')).toHaveCount(5)
  await expect.poll(() => overview.locator('path[data-sensor]').evaluateAll(paths => paths.filter(p => p.getAttribute('d')?.includes('L')).length)).toBe(5)
  for (const [name, width, height] of [['desktop', 1440, 960], ['mobile', 390, 844]] as const) {
    await page.setViewportSize({ width, height })
    if (width < 760) await expect.poll(() => page.locator('.sidebar').evaluate(e => e.getBoundingClientRect().right)).toBeLessThanOrEqual(1)
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: path.join(process.env.ROBONOSE_E2E_OUTPUT!, `user-session-${name}.png`), fullPage: true, animations: 'disabled' })
  }
  await page.getByRole('button', { name: 'Tắt hệ thống thu mùi' }).click()
  await expect.poll(async () => (await get('/device/status')).station_status).toBe('OFFLINE')
  await page.getByRole('button', { name: 'Bật hệ thống thu mùi' }).click()
  await expect.poll(async () => (await get('/device/status')).station_status).toBe('READY')
  await expect.poll(async () => (await get('/device/status')).channels[0]?.values.length || 0).toBeGreaterThanOrEqual(3)
  await page.setViewportSize({ width: 1440, height: 960 })
  await page.goto('/app/identity?purpose=ENROLLMENT')
  const plots = page.getByRole('region', { name: 'Tám tín hiệu đăng ký mùi' })
  await expect(plots.getByRole('img')).toHaveCount(8)
  await page.getByLabel('Danh tính đăng ký', { exact: true }).selectOption(person.id)
  for (const [name, width, height] of [['desktop', 1440, 960], ['mobile', 390, 844]] as const) {
    await page.setViewportSize({ width, height })
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: path.join(process.env.ROBONOSE_E2E_OUTPUT!, `registration-signals-${name}.png`), fullPage: true, animations: 'disabled' })
  }
  await page.getByRole('button', { name: 'Bắt đầu thu mẫu' }).click()
  await expect(page).toHaveURL(/\/app\/measurements\//)
  await expect(page.getByRole('region', { name: 'Tám tín hiệu đăng ký mùi' }).getByRole('img')).toHaveCount(8)
  await page.getByRole('button', { name: 'Hủy lượt' }).click()
  await expect(page.getByTestId('measurement-status')).toHaveText('Đã hủy · raw được giữ')
  await page.goto('/app')
  await page.getByRole('button', { name: 'Tắt hệ thống thu mùi' }).click()
  await expect.poll(async () => (await get('/device/status')).station_status).toBe('OFFLINE')
  expect(errors).toEqual([])
})

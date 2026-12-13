import { test, expect } from '@playwright/test'
import path from 'node:path'
import fs from 'node:fs'

test('@visual all user/admin screens on desktop', async ({ page }) => {
  test.skip(!process.env.ROBONOSE_UI_PHASE, 'Run through product_ui_review.py')
  test.setTimeout(180000)
  const after = process.env.ROBONOSE_UI_PHASE === 'after'
  const output = process.env.ROBONOSE_E2E_OUTPUT!, issues: string[] = [], measurements: unknown[] = []
  page.on('pageerror', e => issues.push(e.message))
  let csrf = ''
  async function post(route: string, data: unknown) { const r = await page.request.post('/api/v1' + route, { data, headers: { 'X-CSRF-Token': csrf } }); expect(r.ok(), await r.text()).toBeTruthy(); return r.json() }
  async function login(admin = false) { const r = await post('/auth/login', { username: admin ? process.env.ROBONOSE_E2E_ADMIN : 'visualuser', password: admin ? process.env.ROBONOSE_E2E_PASSWORD : 'visual-password-123' }); csrf = r.csrf_token }
  async function capture(name: string, route: string) {
    for (const [size, width, height] of [['desktop', 1440, 1000]] as const) {
      await page.setViewportSize({ width, height }); await page.goto(route)
      await expect(page.locator('main, .auth-form').first()).toBeVisible()
      if (!route.startsWith('/login') && !route.startsWith('/register')) await expect(page.locator('.stage-banner')).toContainText('SIMULATED')
      await page.waitForTimeout(350) // allow the initial poll and fonts to settle for evidence
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), name + '/' + size).toBeTruthy()
      await page.evaluate(() => window.scrollTo(0, 0))
      await page.screenshot({ path: path.join(output, name + '-' + size + '.png'), fullPage: true })
    }
  }
  await capture('login', '/login'); await capture('register', '/register')
  await post('/auth/register', { username: 'visualuser', display_name: 'Nguyễn Minh Anh', password: 'visual-password-123' }); await login()
  const person = await post('/persons', { display_name: 'Nguyễn Minh Anh', code: 'RN-DEMO-01', consent: true })
  async function collect(purpose: string, name: string) {
    const m = await post('/measurements', { purpose, name, person_id: purpose === 'ENROLLMENT' ? person.id : null, idempotency_key: crypto.randomUUID() })
    await expect.poll(async () => (await (await page.request.get('/api/v1/measurements/' + m.id)).json()).status, { timeout: 15000 }).toBe('COMPLETED')
    const row = await (await page.request.get('/api/v1/measurements/' + m.id)).json(); measurements.push(row); return row.sample_id
  }
  await collect('ENROLLMENT', 'Mẫu đăng ký · Minh Anh')
  const sample = await collect('IDENTIFICATION', 'Mẫu xác minh · Minh Anh')
  const job = await post('/samples/' + sample + '/inferences', { task: 'IDENTIFICATION', target_person_id: null, idempotency_key: crypto.randomUUID() })
  await expect.poll(async () => (await (await page.request.get('/api/v1/inferences/' + job.id)).json()).status).toBe('SUCCEEDED')
  for (const [name, route] of [['user-dashboard', '/app'], ['enrollment', '/app/identity?purpose=ENROLLMENT'], ['identification', '/app/identity?purpose=IDENTIFICATION'], ['coffee', '/app/coffee'], ['library', '/app/history'], ['measurement-history', '/app/history?view=measurements'], ['monitoring', '/app/monitor'], ['user-persons', '/app/persons'], ['ai-result', '/app/history?sample=' + sample], ['user-account', '/app/account'], ['user-help', '/app/help']]) await capture(name, route)
  const active = await post('/measurements', { purpose: 'COFFEE', name: 'Đang thu · mẫu kiểm tra', idempotency_key: crypto.randomUUID() })
  await capture('measurement', '/app/measurements/' + active.id)
  await expect.poll(async () => (await (await page.request.get('/api/v1/measurements/' + active.id)).json()).status, { timeout: 15000 }).toBe('COMPLETED')
  await login(true)
  for (const [name, route] of [['admin-dashboard', '/admin'], ['admin-users', '/admin/users'], ['admin-persons', '/admin/persons'], ['admin-samples', '/admin/samples?sample=' + sample], ['admin-device', '/admin/device'], ['admin-signals', '/admin/device?tab=signals'], ['admin-timing', '/admin/device?tab=timing'], ['admin-ai', '/admin/device?tab=ai'], ['admin-backups', '/admin/backups'], ['admin-logs', '/admin/logs'], ['admin-account', '/admin/account'], ['admin-help', '/admin/help']]) await capture(name, route)
  if (after) {
    await page.goto('/admin/device'); await page.setViewportSize({ width: 1366, height: 768 })
    await expect(page.getByRole('button', { name: 'Kết thúc phiên an toàn' })).toBeVisible()
    await page.screenshot({ path: path.join(output, 'admin-device-laptop.png'), fullPage: true })
  }
  expect(issues).toEqual([])
  fs.writeFileSync(path.join(output, 'checks.json'), JSON.stringify({ phase: process.env.ROBONOSE_UI_PHASE, issues, measurements, screenshots: fs.readdirSync(output).filter(n => n.endsWith('.png')).length, savedSampleRefresh: after, mobileNavigation: false }, null, 2))
})

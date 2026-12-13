import { test, expect, type Page, type BrowserContext } from '@playwright/test'
import path from 'node:path'

let context: BrowserContext, page: Page, personId = '', firstSample = '', querySample = '', current = ''
const username = 'browser' + Date.now(), password = 'browser-test-password-123', errors: string[] = []
async function post(url: string, body: unknown, p = page) { const me = await (await p.request.get('/api/v1/auth/me')).json(); return p.request.post('/api/v1' + url, { data: body, headers: { 'X-CSRF-Token': me.csrf_token } }) }
async function get(url: string) { return (await page.request.get('/api/v1' + url)).json() }
async function login(admin = false) {
  await page.goto('/login'); await page.getByLabel('Tên đăng nhập', { exact: true }).fill(admin ? process.env.ROBONOSE_E2E_ADMIN! : username)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(admin ? process.env.ROBONOSE_E2E_PASSWORD! : password)
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click(); await expect(page).toHaveURL(admin ? /\/admin$/ : /\/app$/)
}
async function completed(id: string) { await expect.poll(async () => (await get('/measurements/' + id)).status, { timeout: 15000 }).toBe('COMPLETED'); return get('/measurements/' + id) }
async function startUI(purpose: string, name = '') {
  await page.goto('/app/identity'); await page.getByLabel('Mục đích', { exact: true }).selectOption(purpose)
  if (purpose === 'ENROLLMENT') await page.getByLabel('Danh tính đăng ký', { exact: true }).selectOption(personId)
  if (purpose === 'ENROLLMENT') await expect(page.getByRole('region', { name: 'Tám tín hiệu đăng ký mùi' }).getByRole('img')).toHaveCount(8)
  await page.getByLabel('Tên mẫu (tùy chọn)', { exact: true }).fill(name)
  const response = page.waitForResponse(r => r.url().endsWith('/api/v1/measurements') && r.request().method() === 'POST')
  await page.getByRole('button', { name: 'Bắt đầu thu mẫu' }).click(); const r = await response; expect(r.status()).toBe(202); return (await r.json()).id as string
}
async function selectSample(id: string) { await page.goto('/app/history?sample=' + id); await expect(page.getByRole('heading', { name: 'Phân tích mẫu', exact: true })).toBeVisible() }
async function runAI(task: string, target = '') {
  await page.getByLabel('Tác vụ AI', { exact: true }).selectOption(task)
  if (target) await page.getByLabel('Danh tính đối sánh', { exact: true }).selectOption(target)
  const wait = page.waitForResponse(r => r.url().endsWith('/inferences') && r.request().method() === 'POST')
  await page.getByRole('button', { name: /^(Xác minh danh tính|Nhận diện danh tính|Phát hiện cà phê|Chuẩn bị tham chiếu)$/ }).click(); const r = await wait; expect(r.status()).toBe(202); const id = (await r.json()).id
  await expect.poll(async () => (await get('/inferences/' + id)).status).toBe('SUCCEEDED'); await expect(page.getByText('MOCK · KHÔNG PHẢI KẾT QUẢ THẬT').first()).toBeVisible()
}
test.describe.serial('Product user and admin workflows', () => {
  test.beforeAll(async ({ browser }) => { context = await browser.newContext({ baseURL: process.env.ROBONOSE_E2E_URL, viewport: { width: 1366, height: 768 } }); page = await context.newPage(); page.on('pageerror', e => errors.push(e.message)) })
  test.afterAll(async () => { await context.close() })
  test('01 register user', async () => {
    await page.goto('/register'); await page.getByLabel('Tên hiển thị').fill('Người dùng thử'); await page.getByLabel('Tên đăng nhập', { exact: true }).fill(username); await page.getByLabel('Mật khẩu', { exact: true }).fill(password)
    await page.getByRole('button', { name: 'Tạo tài khoản' }).click(); await expect(page.getByText('Đã tạo tài khoản. Bạn có thể đăng nhập.')).toBeVisible()
  })
  test('02 login, refresh, role boundary', async () => { await login(); await page.reload(); await expect(page.getByRole('heading', { name: 'Xin chào, Người dùng thử' })).toBeVisible(); await page.goto('/admin'); await expect(page).toHaveURL(/\/app$/); expect((await page.request.get('/api/v1/admin/users')).status()).toBe(403) })
  test('03 person information before enrollment', async () => { await page.goto('/app/identity'); await page.getByText('Thêm hồ sơ mới', { exact: true }).click(); await page.getByLabel('Tên danh tính', { exact: true }).fill('Nguyễn An'); await page.getByLabel('Đồng ý lưu mẫu mùi và dùng cho đối sánh').check(); await page.getByRole('button', { name: 'Tạo hồ sơ' }).click(); await expect(page.getByText('Đã tạo hồ sơ danh tính.')).toBeVisible(); personId = (await get('/persons'))[0].id })
  test('04 first reference auto saves', async () => { current = await startUI('ENROLLMENT', 'Mẫu đăng ký đầu'); firstSample = (await completed(current)).sample_id; await expect(page.getByTestId('measurement-status')).toHaveText('Đã lưu') })
  test('05 second reference for the same person', async () => { expect((await completed(await startUI('ENROLLMENT', 'Mẫu đăng ký hai'))).sample_id).toBeTruthy(); expect((await get('/samples?status=REGISTERED')).filter((s: { reference_person_id: string }) => s.reference_person_id === personId)).toHaveLength(2) })
  test('06 one Start query with automatic sampleN name', async () => { querySample = (await completed(await startUI('VERIFICATION'))).sample_id; const s = await get('/samples/' + querySample); expect(s.display_name).toMatch(/^sample\d+_\d{4}-\d{2}-\d{2}$/); expect(s.reference_status).toBe('QUERY') })
  test('07 optional name without WAIT_NAME screen', async () => { const m = await completed(await startUI('IDENTIFICATION', 'Query tên tự chọn')); expect((await get('/samples/' + m.sample_id)).display_name).toBe('Query tên tự chọn') })
  test('08 verification with new query', async () => { await selectSample(querySample); await runAI('VERIFICATION', personId) })
  test('09 reuse saved query for another verification', async () => { await page.reload(); await runAI('VERIFICATION', personId); expect((await get('/samples/' + querySample + '/inferences')).filter((r: { task: string }) => r.task === 'VERIFICATION')).toHaveLength(2) })
  test('10 mock identification 1:N', async () => { await runAI('IDENTIFICATION') })
  test('11 independent coffee analysis', async () => { await runAI('COFFEE'); expect((await get('/device/status')).station_status).toBe('READY') })
  test('12 prepare reference and result history', async () => { await selectSample(firstSample); await runAI('REFERENCE', personId); await expect(page.getByText(/\/ Đã chuẩn bị$/)).toBeVisible(); await page.evaluate(() => window.scrollTo(0, 0)); await page.screenshot({ path: path.join(process.env.ROBONOSE_E2E_OUTPUT!, 'user-sample-ai.png'), fullPage: true }) })
  test('13 rename preserves raw hash', async () => { const before = await get('/samples/' + firstSample); await page.getByLabel('Tên hiển thị', { exact: true }).fill('Tên hiển thị mới'); await page.getByRole('button', { name: 'Đổi tên mẫu' }).click(); await expect(page.getByText('Đã đổi tên hiển thị; UUID và raw được giữ nguyên.')).toBeVisible(); expect((await get('/samples/' + firstSample)).raw_sha256).toBe(before.raw_sha256) })
  test('14 cancel baseline keeps raw', async () => { current = await startUI('VERIFICATION'); await page.getByRole('button', { name: 'Hủy lượt' }).click(); await expect.poll(async () => (await get('/measurements/' + current)).status).toBe('CANCELLED'); await expect(page.getByTestId('measurement-status')).toHaveText('Đã hủy · raw được giữ') })
  test('15 cancel WAIT_EXPOSURE prevents reference registration', async () => { current = await startUI('ENROLLMENT'); await expect.poll(async () => (await get('/device/status')).phase, { intervals: [50] }).toBe('WAIT_EXPOSURE'); expect((await post('/measurements/' + current + '/cancel', {})).status()).toBe(202); await expect.poll(async () => (await get('/measurements/' + current)).status).toBe('CANCELLED') })
  test('16 concurrent users and unauthorized cross-owner access', async ({ browser }) => {
    const second = await browser.newContext({ baseURL: process.env.ROBONOSE_E2E_URL }), p = await second.newPage(), u = 'other' + Date.now()
    await p.request.post('/api/v1/auth/register', { data: { username: u, display_name: 'Other', password } }); await p.request.post('/api/v1/auth/login', { data: { username: u, password } })
    expect((await p.request.get('/api/v1/samples/' + firstSample)).status()).toBe(404); current = await startUI('VERIFICATION'); expect((await post('/measurements', { purpose: 'COFFEE', idempotency_key: crypto.randomUUID() }, p)).status()).toBe(409); await completed(current); await second.close()
  })
  test('17 refresh and close tab keep capture running', async () => { current = await startUI('IDENTIFICATION'); await expect(page).toHaveURL(/\/app\/measurements\//); await page.goto('/app'); await expect(page.getByRole('region', { name: 'Trạng thái lượt đo' })).toBeVisible(); await expect(page.getByRole('region', { name: 'Lượt đo hiện tại' })).toHaveCount(0); await page.getByRole('link', { name: 'Quay lại lượt đo' }).click(); await page.reload(); await expect(page.getByRole('region', { name: 'Lượt đo hiện tại' })).toBeVisible(); await page.close(); page = await context.newPage(); page.on('pageerror', e => errors.push(e.message)); await page.goto('/app/history'); expect((await completed(current)).sample_id).toBeTruthy() })
  test('18 laptop and phone layout have no overflow or runtime errors', async () => {
    await page.goto('/app'); await expect(page.locator('.action-card')).toHaveCount(4); await expect(page.getByRole('img', { name: /5/ })).toHaveCount(1); await page.screenshot({ path: path.join(process.env.ROBONOSE_E2E_OUTPUT!, 'user-desktop.png'), fullPage: true }); await page.setViewportSize({ width: 390, height: 844 }); await page.goto('/app/identity'); await expect(page.getByRole('heading', { name: 'Đăng ký mẫu mùi', exact: true })).toBeVisible(); await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true); await page.screenshot({ path: path.join(process.env.ROBONOSE_E2E_OUTPUT!, 'user-mobile.png'), fullPage: true }); expect(errors).toEqual([]); await page.setViewportSize({ width: 1440, height: 960 })
  })
  test('19 admin account and sample controls', async () => {
    await page.getByRole('button', { name: 'Đăng xuất' }).click(); await login(true); await expect(page.getByRole('heading', { name: 'Tổng quan hệ thống' })).toBeVisible(); await expect(page.getByRole('img', { name: /Biểu đồ/ })).toHaveCount(0); await page.screenshot({ path: path.join(process.env.ROBONOSE_E2E_OUTPUT!, 'admin-desktop.png'), fullPage: true }); await page.goto('/admin/users'); const row = page.getByRole('row').filter({ has: page.getByRole('cell', { name: username, exact: true }) }); await row.getByRole('button', { name: 'Khóa tài khoản' }).click(); await expect(row.getByRole('button', { name: 'Mở lại' })).toBeVisible(); await row.getByRole('button', { name: 'Mở lại' }).click(); await page.goto('/admin/samples?sample=' + firstSample); await expect(page.getByRole('link', { name: 'Tải raw CSV' })).toBeVisible(); await page.getByRole('button', { name: 'Thu hồi tham chiếu', exact: true }).click(); await expect(page.getByText('Đã thu hồi mẫu tham chiếu. Raw vẫn được giữ.')).toBeVisible()
  })
  test('20 simulated device fault OFF and safe close', async () => { await page.goto('/admin/device'); await page.getByRole('button', { name: 'Giả lập lỗi thiết bị' }).click(); await expect.poll(async () => (await get('/device/status')).station_status).toBe('FAULT'); expect((await get('/device/status')).pump_pwm_pct).toBe(0); await page.getByRole('button', { name: 'Kết thúc phiên an toàn' }).click(); await expect.poll(async () => (await get('/device/status')).station_status).toBe('OFFLINE') })
  test('21 backup, download and restore into a new destination', async () => { await page.goto('/admin/backups'); await page.getByRole('button', { name: 'Tạo bản sao lưu' }).click(); await expect(page.getByText('Đã tạo bản sao database và dữ liệu product với kiểm tra hash.')).toBeVisible(); const download = page.waitForEvent('download'); await page.getByRole('link', { name: 'Tải ZIP' }).first().click(); await (await download).saveAs(path.join(process.env.ROBONOSE_E2E_OUTPUT!, 'backup.zip')); await page.getByRole('button', { name: 'Khôi phục vào vùng mới' }).first().click(); await expect(page.getByRole('status')).toContainText('Đã khôi phục vào thư mục mới') })
})
test('22 @restart interrupted backend reconciles without resuming device', async ({ page: p }) => {
  test.skip(!process.env.ROBONOSE_E2E_RESTART_MEASUREMENT, 'Runner restart phase only'); page = p; await login(true)
  expect(['FAILED', 'CANCELLED']).toContain((await get('/measurements/' + process.env.ROBONOSE_E2E_RESTART_MEASUREMENT)).status); const d = await get('/device/status'); expect(d.station_status).toBe('OFFLINE'); expect(d.pump_pwm_pct).toBe(0)
})

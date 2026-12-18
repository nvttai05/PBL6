import { chromium, expect } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { createHash } from 'node:crypto'

const lab=process.env.ROBONOSE_PWM_LAB
const output=process.env.ROBONOSE_PWM_OUTPUT
if (!lab || !output) throw new Error('Set isolated lab and output paths')
const version=process.env.ROBONOSE_PWM_VERSION || '0.7.34'
const releaseId='pi-pwm-b-'+version
const url='https://localhost:18443'
const credentials=JSON.parse(await readFile(join(lab,'test-creds.json'),'utf8'))
const browser=await chromium.launch({executablePath:'/usr/bin/chromium',args:['--disable-dev-shm-usage']})
try {
  const context=await browser.newContext({baseURL:url,ignoreHTTPSErrors:true,viewport:{width:1400,height:900}})
  const page=await context.newPage()
  const status = async () => (await page.request.get('/admin/updates/api/status')).json()
  const device = async () => (await page.request.get('/api/v1/device/status')).json()
  page.on('dialog', d => d.accept())
  await page.goto('/login')
  await page.getByLabel('Tên đăng nhập').fill(credentials.username)
  await page.getByLabel('Mật khẩu', {exact:true}).fill(credentials.password)
  await page.getByRole('button',{name:'Đăng nhập',exact:true}).click()
  await page.waitForURL('**/admin')
  await page.goto('/admin/device')
  await expect(page.getByText('Phiên thiết bị & bảo trì')).toBeVisible()
  await expect(page.getByRole('slider')).toHaveCount(0)
  await page.screenshot({path:join(output,'staging-a.png')})
  expect((await page.request.get('/api/v1/internal/update-status')).status()).toBe(404)

  await page.getByRole('button',{name:'Mở phiên & warm-up'}).click()
  await expect.poll(async () => (await device()).station_status).toBe('READY')
  expect((await device()).pump_pwm_pct).toBe(80)
  await page.goto('/admin/updates/')
  await expect(page.locator('#current')).toContainText('baseline')
  await page.locator('#package').setInputFiles(join(output,`robonose-pwm-b-${version}-STAGING.zip`))
  await page.getByRole('button',{name:'Kiểm tra gói'}).click()
  await expect.poll(async () => (await status()).jobs[0]?.state,{timeout:20000}).toBe('VERIFIED')
  await expect.poll(async () => (await status()).reason).toContain('Đóng phiên')
  console.log('PASS A baseline: 80%, no slider; staged upload verified and waits for active station')
  await page.goto('/admin/device')
  await page.getByRole('button',{name:'Kết thúc phiên an toàn'}).click()
  await expect.poll(async () => (await device()).station_status).toBe('OFFLINE')
  await page.goto('/admin/updates/')
  await expect.poll(async () => (await status()).jobs[0]?.state,{timeout:480000}).toBe('READY')
  const applied=page.waitForResponse(r => r.url().endsWith('/activate') && r.status()===202)
  await page.getByRole('button',{name:'Cập nhật',exact:true}).click()
  await applied
  await page.close() // Closing the browser tab must not cancel activation.
  const post=await context.newPage()
  await post.goto('/admin/updates/')
  const release=async () => (await post.request.get('/admin/updates/api/status')).json()
  await expect.poll(async () => (await release()).actual,{timeout:150000}).toBe(releaseId)
  await expect.poll(async () => (await release()).jobs[0]?.state,{timeout:150000}).toBe('SUCCEEDED')
  const b=await (await post.request.get('/api/v1/device/status')).json()
  expect(b.station_status).toBe('OFFLINE')
  const manifest=JSON.parse(await readFile(join(lab,'managed/releases',releaseId,'release.json'),'utf8'))
  const digest=body => createHash('sha256').update(body).digest('hex')
  expect(digest(await (await post.request.get('/login')).body())).toBe(manifest.files['frontend/index.html'].sha256)
  expect(digest(await readFile(join(lab,'managed/releases',releaseId,'product/backend/services/pump_pwm.py'))))
    .toBe(manifest.files['product/backend/services/pump_pwm.py'].sha256)
  await post.screenshot({path:join(output,'staging-ota-b.png')})
  await post.goto('/admin/device')
  await expect(post.getByRole('slider')).toBeDisabled()
  await expect(post.getByText('Chỉ điều khiển PWM trong phiên phần cứng')).toBeVisible()
  await post.screenshot({path:join(output,'staging-b.png')})
  console.log('PASS B release started OFFLINE; shared authenticated session and disabled PWM simulation UI verified')
  await post.goto('/admin/updates/')
  post.on('dialog', d => d.accept())
  await post.getByRole('button',{name:'Quay lại bản ổn định'}).click()
  await expect.poll(async () => (await release()).actual,{timeout:150000}).toBe('baseline')
  await expect.poll(async () => (await release()).jobs[0]?.state,{timeout:150000}).toBe('SUCCEEDED')
  await post.goto('/admin/device')
  await expect(post.getByText('Phiên thiết bị & bảo trì')).toBeVisible()
  await expect(post.getByRole('slider')).toHaveCount(0)
  console.log('PASS Admin rollback B→A with same login and no slider')
  if (process.env.ROBONOSE_PWM_SKIP_FORCED_FAILURE !== '1') {
    await post.goto('/admin/updates/')
    await post.locator('#package').setInputFiles(join(lab,'health-fail.zip'))
    await post.getByRole('button',{name:'Kiểm tra gói'}).click()
    await expect.poll(async () => (await release()).jobs[0]?.state,{timeout:480000}).toBe('READY')
    await post.getByRole('button',{name:'Cập nhật',exact:true}).click()
    await expect.poll(async () => (await release()).jobs[0]?.state,{timeout:150000}).toBe('ROLLED_BACK')
    expect((await release()).actual).toBe('baseline')
    console.log('PASS signed candidate with invalid frontend health automatically rolled back to A under the same DB')
  }
} finally {
  await browser.close()
}

import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { DeviceControls } from './workflows'

afterEach(() => vi.unstubAllGlobals())

const result = (body: unknown) => new Response(JSON.stringify(body), {
  headers: { 'Content-Type': 'application/json' },
})

it('does not send PWM until Apply and keeps ESP32 duty separate during a NACK', async () => {
  let applied: unknown
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith('/admin/settings')) return result({})
    if (url.endsWith('/device/pwm')) {
      applied = JSON.parse(init?.body as string)
      return result({ id: 'job-1' })
    }
    return result({ station_status: 'READY', phase: 'MONITOR', pump_pwm_pct: 80, pump_pwm: {
      bounds: [70, 90, 5], applied_pct: 80, reason: null,
      job: applied ? { id: 'job-1', pct: 70, state: 'FAILED', applied: null, error: 'ESP32 từ chối' } : null,
    } })
  })
  vi.stubGlobal('fetch', fetcher)
  render(<DeviceControls />)
  const slider = await screen.findByRole('slider')
  await waitFor(() => expect(slider).toBeEnabled())
  fireEvent.change(slider, { target: { value: '70' } })
  expect(applied).toBeUndefined()
  expect(screen.getByText('ESP32 đã xác nhận 80%')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Áp dụng' }))
  expect(await screen.findByText('ESP32 từ chối')).toBeVisible()
  expect(applied).toMatchObject({ pct: 70, idempotency_key: expect.any(String) })
  expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/device/pwm'))).toHaveLength(1)
  expect(slider).toHaveValue('70')
  expect(screen.getByText('ESP32 đã xác nhận 80%')).toBeVisible()
})

it('disables the controls when the MCU is legacy', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => result({ station_status: 'READY', phase: 'MONITOR',
    pump_pwm: { applied_pct: null, bounds: null, job: null, reason: 'Firmware chưa hỗ trợ điều chỉnh PWM' },
  })))
  render(<DeviceControls />)
  expect(await screen.findByText('Firmware chưa hỗ trợ điều chỉnh PWM')).toBeVisible()
  expect(screen.getByRole('slider')).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Về 80%' })).toBeDisabled()
})

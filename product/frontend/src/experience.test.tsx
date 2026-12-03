import { render, screen, waitFor } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AIEngine, ScentFingerprint, SensorHealth, UserDashboard } from './experience'
import { ModeBanner } from './workflows'
import type { Device } from './types'

afterEach(() => vi.unstubAllGlobals())
const offline: Device = { mode: 'SIMULATED', synthetic: true, station_status: 'OFFLINE', phase: null, hardware_connected: false, capturing: false, timestamp: 0, channels: [], message: '', pump_pwm_pct: 0, valve_energized: false, air_path_commanded: 'FILTERED_AIR', remaining_s: null, active_measurement_id: null, quality: {} }
function mockAPI(models: Record<string, unknown> = { VERIFICATION: { status: 'MODEL_NOT_CONFIGURED', synthetic: false } }) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(url.endsWith('/models/status') ? models : url.endsWith('/dashboard') ? { display_name: 'Test', samples: 0, reference_samples: 0, measurements: 0, recent_measurements: [] } : offline), { status: 200, headers: { 'Content-Type': 'application/json' } })))
}
describe('AI / IoT redesign keeps system state honest', () => {
  it('marks the scent fingerprint as an illustration', () => {
    render(<ScentFingerprint />)
    expect(screen.getByRole('img', { name: /không phải kết quả đo/ })).toBeInTheDocument()
  })
  it('does not declare all five sensors healthy while offline', () => {
    render(<SensorHealth device={offline} />)
    expect(screen.getAllByText('Chưa kết nối')).toHaveLength(5)
    expect(screen.queryByText('Có dữ liệu')).not.toBeInTheDocument()
  })
  it('shows missing models without inventing a confidence score', async () => {
    mockAPI(); render(<AIEngine />)
    expect(await screen.findByText('Chưa tích hợp model')).toBeInTheDocument()
    expect(screen.queryByText(/\d+%/)).not.toBeInTheDocument()
  })
  it('distinguishes MOCK AI from a ready real model', async () => {
    mockAPI({ VERIFICATION: { status: 'READY', synthetic: true }, COFFEE: { status: 'READY', synthetic: false } })
    render(<AIEngine />)
    expect(await screen.findByText('MOCK · Kiểm thử')).toBeInTheDocument()
    expect(screen.getByText('Sẵn sàng')).toBeInTheDocument()
  })
  it('never labels a loading device as hardware', async () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => undefined)))
    render(<ModeBanner />)
    expect(screen.getByText('ĐANG KẾT NỐI')).toBeInTheDocument()
    expect(screen.queryByText('HARDWARE THẬT')).not.toBeInTheDocument()
  })
  it('opens each primary task with its own purpose', async () => {
    mockAPI(); render(<BrowserRouter><UserDashboard /></BrowserRouter>)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Xin chào, Test' })).toBeInTheDocument())
    for (const [label, purpose] of [['Đăng ký mẫu mùi', 'ENROLLMENT'], ['Xác minh danh tính', 'VERIFICATION'], ['Nhận diện danh tính', 'IDENTIFICATION']]) {
      expect(screen.getByRole('link', { name: new RegExp(label) })).toHaveAttribute('href', '/app/identity?purpose=' + purpose)
    }
    expect(screen.getByRole('link', { name: /Phát hiện cà phê/ })).toHaveAttribute('href', '/app/coffee')
  })
})

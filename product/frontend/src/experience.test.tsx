import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AIEngine, ScentFingerprint, SensorHealth, Telemetry, UserDashboard } from './experience'
import { AIResultDetails, ModeBanner } from './workflows'
import type { Device } from './types'

afterEach(() => vi.unstubAllGlobals())
const offline: Device = { mode: 'SIMULATED', synthetic: true, station_status: 'OFFLINE', phase: null, hardware_connected: false, capturing: false, timestamp: 0, channels: [], message: '', pump_pwm_pct: 0, valve_energized: false, air_path_commanded: 'FILTERED_AIR', remaining_s: null, active_measurement_id: null, quality: {} }
function mockAPI(models: Record<string, unknown> = { VERIFICATION: { status: 'MODEL_NOT_CONFIGURED', synthetic: false } }) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(url.endsWith('/models/status') ? models : url.endsWith('/dashboard') ? { display_name: 'Test', samples: 0, reference_samples: 0, measurements: 0, recent_measurements: [] } : offline), { status: 200, headers: { 'Content-Type': 'application/json' } })))
}
describe('AI / IoT redesign keeps system state honest', () => {
  it('shows real candidate names and cosine without claiming calibrated identity', () => {
    render(<AIResultDetails payload={{ calibrated: false, candidates: [{ person_id: 'p1', sample_id: 's1', similarity: .923456 }], warnings: ['Chưa nghiệm thu protocol'] }} people={[{ id: 'p1', display_name: 'Nguyễn An' }]} />)
    expect(screen.getByText('Nguyễn An')).toBeInTheDocument()
    expect(screen.getByText('0.923456')).toBeInTheDocument()
    expect(screen.getByText(/không phải xác suất/)).toBeInTheDocument()
    expect(screen.getByText('Chưa nghiệm thu protocol')).toBeInTheDocument()
  })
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
    for (const [label, route] of [['Đăng ký mẫu mùi', '/app/enroll'], ['Nhận diện danh tính', '/app/identify']]) {
      expect(screen.getByRole('link', { name: new RegExp(label) })).toHaveAttribute('href', route)
    }
    expect(screen.queryByRole('link', { name: /Xác minh danh tính/ })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Phát hiện cà phê/ })).toHaveAttribute('href', '/app/coffee')
    expect(screen.getByRole('img', { name: /Biểu đồ tgs2602|Biểu đồ TGS2602/ })).toBeInTheDocument()
    expect(screen.queryByText('AI INFERENCE')).not.toBeInTheDocument()
  })
  it('shows odor and environmental signals in separate views', async () => {
    mockAPI()
    const channels = ['TGS2602', 'MQ3 #1', 'MQ135 #2', 'MQ3 #2', 'BME688 · Gas', 'Nhiệt độ', 'Độ ẩm', 'Áp suất'].map((label, i) => ({ key: String(i), label, source: i < 4 ? 'A' + i : 'BME', value: 1, values: [1, 2], unit: 'V', color: '#123' }))
    render(<Telemetry device={{ ...offline, channels }} />)
    expect(screen.getAllByRole('img')).toHaveLength(5)
    fireEvent.click(screen.getByRole('button', { name: 'Môi trường · T / RH / P' }))
    await waitFor(() => expect(screen.getAllByRole('img')).toHaveLength(3))
    expect(screen.queryByRole('img', { name: 'Biểu đồ TGS2602' })).not.toBeInTheDocument()
  })
})

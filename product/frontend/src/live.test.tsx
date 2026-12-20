import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DetailedSignals, SensorOverview, UserStationControls } from './live'
import type { Device } from './types'
import { signalDomain, signalPath, visibleSignalValues } from './signal-window'

const keys = ['tgs2602', 'mq3_1', 'mq135_2', 'mq3_2', 'gas', 'temperature', 'humidity', 'pressure']
const device: Device = { mode: 'EMULATED', synthetic: true, station_status: 'READY', phase: 'MONITOR', hardware_connected: false, capturing: false, timestamp: 0, message: '', pump_pwm_pct: 80, valve_energized: true, air_path_commanded: 'SAMPLE', remaining_s: null, active_measurement_id: null, quality: {}, session_controls: { open: false, close: true }, channels: keys.map((key, i) => ({ key, label: key, source: i < 4 ? 'A' + i : 'BME', color: '#123', unit: i === 4 ? 'kΩ' : 'V', value: i === 4 ? 80 : 1, values: i === 4 ? [70, null, 80] : [1, null, 2] })) }
afterEach(() => vi.unstubAllGlobals())
describe('User live acquisition controls and charts', () => {
  it('draws independent sensor axes and leaves gaps for missed samples', () => {
    render(<SensorOverview device={device} />)
    expect(screen.getAllByRole('img')).toHaveLength(5)
    expect(screen.getAllByText(/Min–max:/)).toHaveLength(5)
    expect(signalPath([1,2,3],[-4,-2,0],60,0,280,x=>x).match(/M/g)).toHaveLength(3)
  })
  it('fits small voltage changes using only the visible points and handles a constant line', () => {
    const visible = visibleSignalValues([10,1.001, null, 1.004], [-100,-60,-1,0], 60)
    const [min,max] = signalDomain(visible,.001)
    expect(visible).toEqual([1.001,1.004])
    expect(max-min).toBeCloseTo(.0036)
    const [flatMin,flatMax] = signalDomain([1.003,1.003],.001)
    expect(flatMax-flatMin).toBeCloseTo(.0012)
  })
  it('shows all eight separate registration traces and min–max without tabs', () => {
    render(<DetailedSignals device={device} />)
    expect(screen.getAllByRole('img')).toHaveLength(8)
    expect(screen.getAllByText(/Min–max:/)).toHaveLength(8)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
  it('never invents readings while offline', () => {
    render(<SensorOverview device={null} />)
    expect(screen.getByText(/Chưa có tín hiệu/)).toBeInTheDocument()
    expect(screen.getAllByText(/Chưa đủ dữ liệu/)).toHaveLength(5)
  })
  it('opens only on a click and refreshes device state', async () => {
    const fetch = vi.fn(async (_url: string, _options?: RequestInit) => new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', fetch)
    const reload = vi.fn()
    render(<UserStationControls device={{ ...device, station_status: 'OFFLINE', session_controls: { open: true, close: false } }} reload={reload} />)
    expect(fetch).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Tắt hệ thống thu mùi' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Bật hệ thống thu mùi' }))
    await waitFor(() => expect(reload).toHaveBeenCalledOnce())
    expect(fetch.mock.calls[0][0]).toBe('/api/v1/device/actions')
  })
  it('disables close for a foreign active measurement', () => {
    render(<UserStationControls device={{ ...device, capturing: true, session_controls: { open: false, close: false } }} reload={() => {}} />)
    expect(screen.getByRole('button', { name: 'Tắt hệ thống thu mùi' })).toBeDisabled()
  })
})

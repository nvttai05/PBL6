import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { ResultCard } from './result-card'
import { Capture } from './simple-workflows'

afterEach(() => vi.unstubAllGlobals())
it('shows a large winner and hides Top3 scores until requested', () => {
  render(<ResultCard job={{ id: 'j', task: 'IDENTIFICATION', status: 'SUCCEEDED', synthetic: false, payload: { winner_person_id: 'p1', experimental: true, score_type: 'gallery_z_bme_fusion', candidates: [{ person_id: 'p1', display_name: 'Tài', score: 1.23 }, { person_id: 'p2', display_name: 'Dương', score: .42 }, { person_id: 'p3', display_name: 'An', score: -.56 }] } }} />)
  expect(screen.getByRole('heading', { name: 'Tài' })).toHaveClass('result-name')
  expect(screen.queryByRole('table')).not.toBeInTheDocument()
  expect(screen.queryByText('Dương')).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Chi tiết kết quả' }))
  expect(screen.getByRole('table')).toBeInTheDocument()
  expect(screen.getByText('Dương')).toBeInTheDocument()
  expect(screen.getByText('1.23000000')).toBeInTheDocument()
  expect(screen.getByText(/tái dựng thử nghiệm/)).toBeInTheDocument()
})
it('never presents a MOCK candidate as a real identity', () => {
  render(<ResultCard job={{ id: 'j', task: 'IDENTIFICATION', status: 'SUCCEEDED', synthetic: true, payload: { candidates: [{ person_id: 'p', display_name: 'Fake' }] } }} />)
  expect(screen.getByRole('heading', { name: 'Kết quả mô phỏng' })).toBeInTheDocument()
  expect(screen.queryByText('Fake')).not.toBeInTheDocument()
})
function mockAPI() {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const body = url.endsWith('/persons') ? [{ id: 'p1', display_name: 'Tài', consent: true, status: 'ACTIVE' }] : url.includes('/reference-options') ? { active_samples: [{ id: 's1' }] } : url.includes('/samples') ? [] : url.endsWith('/models/status') ? { REFERENCE: { status: 'READY' }, IDENTIFICATION: { status: 'READY' } } : { mode: 'SIMULATED', quality: {}, station_status: 'READY', channels: [] }
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
}
it('enrollment only asks for a person, warns on replacement and shows 8 charts', async () => {
  mockAPI(); render(<MemoryRouter><Capture /></MemoryRouter>)
  const select = await screen.findByRole('combobox', { name: 'Hồ sơ đăng ký' })
  await screen.findByRole('option', { name: 'Tài' })
  fireEvent.change(select, { target: { value: 'p1' } })
  expect(await screen.findByText(/Thu mẫu mới sẽ thay thế/)).toBeInTheDocument()
  expect(screen.queryByRole('combobox', { name: 'Mục đích' })).not.toBeInTheDocument()
  expect(screen.queryByRole('textbox', { name: /Tên mẫu/ })).not.toBeInTheDocument()
  expect(screen.getAllByRole('img')).toHaveLength(8)
})
it('identification offers a name and saved sample without a target person', async () => {
  mockAPI(); render(<MemoryRouter><Capture purpose="IDENTIFICATION" /></MemoryRouter>)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Bắt đầu thu' })).toBeEnabled())
  expect(screen.getByRole('textbox', { name: 'Tên mẫu (tùy chọn)' })).toBeInTheDocument()
  expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  expect(screen.getAllByRole('img')).toHaveLength(8)
  fireEvent.click(screen.getByRole('button', { name: 'Dùng mẫu đã lưu' }))
  expect(screen.getByRole('region', { name: 'Danh sách mẫu đã lưu' })).toBeInTheDocument()
  expect(screen.getByRole('table')).toBeInTheDocument()
  expect(screen.queryByRole('combobox', { name: 'Mẫu đã lưu' })).not.toBeInTheDocument()
  expect(screen.queryByRole('img')).not.toBeInTheDocument()
})

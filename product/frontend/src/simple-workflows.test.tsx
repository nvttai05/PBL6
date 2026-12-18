import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { ResultCard } from './result-card'
import { Capture } from './simple-workflows'

afterEach(() => vi.unstubAllGlobals())
it('shows a large winner and hides Top3 scores until requested', () => {
  render(<ResultCard job={{ id: 'j', task: 'IDENTIFICATION', status: 'SUCCEEDED', synthetic: false, payload: { winner_person_id: 'p1', experimental: true, score_type: 'gallery_z_bme_fusion', candidates: [{ person_id: 'p1', display_name: 'Tài', score: 1.23 }, { person_id: 'p2', display_name: 'Dương', score: .42 }, { person_id: 'p3', display_name: 'An', score: -.56 }] } }} />)
  expect(screen.getByRole('heading', { name: 'Mẫu giống nhất: Tài' })).toHaveClass('result-name')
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
it('enrollment offers an optional sample name, warns on replacement and shows 8 charts', async () => {
  mockAPI(); render(<MemoryRouter><Capture /></MemoryRouter>)
  const select = await screen.findByRole('combobox', { name: 'Hồ sơ đăng ký' })
  await screen.findByRole('option', { name: 'Tài' })
  fireEvent.change(select, { target: { value: 'p1' } })
  expect(await screen.findByText(/Thu mẫu mới sẽ thay thế/)).toBeInTheDocument()
  expect(screen.queryByRole('combobox', { name: 'Mục đích' })).not.toBeInTheDocument()
  expect(screen.getByRole('textbox', { name: /Tên mẫu/ })).toBeInTheDocument()
  expect(screen.getAllByRole('img')).toHaveLength(8)
})
it('identification offers a name and saved sample without a target person', async () => {
  mockAPI(); render(<MemoryRouter><Capture purpose="IDENTIFICATION" /></MemoryRouter>)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Bắt đầu thu' })).toBeEnabled())
  expect(screen.getByRole('textbox', { name: 'Tên mẫu (tùy chọn)' })).toBeInTheDocument()
  expect(screen.queryByRole('combobox', { name: 'Hồ sơ đăng ký' })).not.toBeInTheDocument()
  expect(screen.getAllByRole('img')).toHaveLength(8)
  fireEvent.click(screen.getByRole('button', { name: 'Dùng mẫu đã lưu' }))
  expect(screen.getByRole('region', { name: 'Danh sách mẫu đã lưu' })).toBeInTheDocument()
  const list = screen.getByRole('region', { name: 'Cuộn để xem mẫu đã lưu' })
  const action = screen.getByRole('button', { name: 'Nhận diện danh tính' })
  expect(action.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(screen.getByRole('table')).toBeInTheDocument()
  expect(screen.queryByRole('combobox', { name: 'Mẫu đã lưu' })).not.toBeInTheDocument()
  expect(screen.queryByRole('img')).not.toBeInTheDocument()
})

it.each(['Mẫu tên riêng', ''])('sends the enrollment sample name %j unchanged', async (name) => {
  mockAPI()
  render(<MemoryRouter><Capture /></MemoryRouter>)
  await screen.findByRole('option', { name: 'Tài' })
  fireEvent.change(screen.getByLabelText('Hồ sơ đăng ký'), { target: { value: 'p1' } })
  fireEvent.change(screen.getByRole('textbox', { name: /Tên mẫu/ }), { target: { value: name } })
  const start = screen.getByRole('button', { name: 'Bắt đầu thu' })
  await waitFor(() => expect(start).toBeEnabled())
  fireEvent.click(start)
  await waitFor(() => {
    const request = vi.mocked(fetch).mock.calls.find(([url, init]) => String(url).endsWith('/measurements') && init?.method === 'POST')
    expect(request && JSON.parse(String(request[1]?.body))).toMatchObject({ purpose:'ENROLLMENT', person_id:'p1', name })
  })
})

it('requests the extended history when the chart window is changed', async () => {
  mockAPI()
  render(<MemoryRouter><Capture purpose="IDENTIFICATION" /></MemoryRouter>)
  const control = screen.getByLabelText('Khoảng thời gian')
  expect(control).toHaveValue('120')
  fireEvent.change(control, { target: { value: '600' } })
  await waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).endsWith('/device/status?history_seconds=600'))).toBe(true))
  expect(screen.getAllByText('600 giây trước')).toHaveLength(8)
})

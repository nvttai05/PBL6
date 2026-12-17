import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { useState } from 'react'
import type { SampleRow } from './lists'
import { SamplePicker } from './sample-picker'
import { People } from './people'
import { Library } from './workflows'

afterEach(() => vi.unstubAllGlobals())
const samples = ['QUERY', 'REGISTERED', 'REVOKED'].map((reference_status, i) => ({ id: 's' + i, display_name: ['Tai_query', 'sample1', 'Tai_xacminh02'][i], reference_status, process_status: 'COMPLETE', mode: 'SIMULATED', created_at: 1 }))
function response(value: unknown) { return new Response(JSON.stringify(value), { status: 200, headers: { 'Content-Type': 'application/json' } }) }
function page(items: unknown[]) { return { items, total: items.length, offset: 0, limit: 20, has_more: false } }
function Picker() { const [selected, setSelected] = useState(''), [, setSample] = useState<SampleRow | null>(null); return <SamplePicker selected={selected} choose={setSelected} onSelected={setSample} /> }
it('shows every eligible status immediately and keeps selection during search', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url.endsWith('/eligibility')) return response(samples[1])
    const q = new URL(url, 'http://local').searchParams.get('q') || ''
    return response(page(samples.filter(s => s.display_name.includes(q))))
  }))
  render(<MemoryRouter><Picker /></MemoryRouter>)
  expect(await screen.findByRole('button', { name: 'Chọn mẫu sample1' })).toBeEnabled()
  expect(screen.getAllByRole('row')).toHaveLength(4)
  expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Chọn mẫu sample1' }))
  expect(await screen.findByText(/sẽ không được dùng làm tham chiếu/)).toBeInTheDocument()
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'Tai_query' } })
  await waitFor(() => expect(screen.getAllByRole('row')).toHaveLength(2))
  expect(screen.getByText('sample1')).toBeInTheDocument() // pinned selected sample stays visible
})
it('does not replace newer search results with a slower old response', async () => {
  let finishOld: (value: Response) => void = () => undefined
  vi.stubGlobal('fetch', vi.fn((url: string) => {
    const q = new URL(url, 'http://local').searchParams.get('q')
    if (q === 'old') return new Promise(resolve => { finishOld = resolve })
    return Promise.resolve(response(page(q === 'new' ? [samples[2]] : samples)))
  }))
  render(<MemoryRouter><Picker /></MemoryRouter>)
  await screen.findByRole('button', { name: 'Chọn mẫu sample1' })
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'old' } })
  await waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).includes('q=old'))).toBe(true))
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'new' } })
  await waitFor(() => expect(screen.getAllByRole('row')).toHaveLength(2))
  await act(async () => { finishOld(response(page([samples[0]]))) })
  expect(screen.getByRole('button', { name: 'Chọn mẫu Tai_xacminh02' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Chọn mẫu Tai_query' })).not.toBeInTheDocument()
})
it('profile removal asks once, can cancel, and uses DELETE without restore controls', async () => {
  let deleted = false
  const fetcher = vi.fn(async (_url: string, opts?: RequestInit) => {
    if (opts?.method === 'DELETE') { deleted = true; return response({ status: 'DELETED' }) }
    return response(page(deleted ? [] : [{ id: 'p1', display_name: 'Tài', code: 'P1', consent: true, status: 'ACTIVE' }]))
  }); vi.stubGlobal('fetch', fetcher)
  render(<MemoryRouter><People /></MemoryRouter>)
  fireEvent.click(await screen.findByRole('button', { name: 'Xóa hồ sơ Tài' }))
  fireEvent.click(screen.getByRole('button', { name: 'Không xóa' }))
  expect(fetcher.mock.calls.some(([, opts]) => opts?.method === 'DELETE')).toBe(false)
  fireEvent.click(screen.getByRole('button', { name: 'Xóa hồ sơ Tài' }))
  fireEvent.click(screen.getByRole('button', { name: 'Xác nhận xóa' }))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Xóa hồ sơ Tài' })).not.toBeInTheDocument())
  expect(screen.queryByRole('button', { name: /Thu hồi|Khôi phục/ })).not.toBeInTheDocument()
})
it('library opens as rows and restores filter when returning from detail', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url.includes('/samples?')) return response(page(samples))
    if (url.endsWith('/samples/s0')) return response({ ...samples[0], finalized: true, qc: {}, raw_sha256: 'hash' })
    if (url.endsWith('/dashboard')) return response({ samples: 3 })
    return response([])
  }))
  render(<MemoryRouter initialEntries={['/app/history?sample_q=Tai&sample_filter=QUERY']}><Library /></MemoryRouter>)
  expect(await screen.findByRole('button', { name: 'Xem mẫu Tai_query' })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Xem mẫu Tai_query' }))
  await screen.findByRole('heading', { name: 'Tai_query' })
  fireEvent.click(screen.getByRole('button', { name: 'Chọn mẫu khác' }))
  expect(screen.getByRole('searchbox', { name: 'Tìm tên mẫu' })).toHaveValue('Tai')
  expect(screen.getByRole('combobox', { name: 'Loại mẫu' })).toHaveValue('QUERY')
})

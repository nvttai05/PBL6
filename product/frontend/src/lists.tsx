import { useCallback, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from './api'

export type PageData<T> = { items: T[]; total: number; offset: number; limit: number; has_more: boolean }
export function useList<T>(endpoint: string, extras: Record<string, string> = {}, prefix = '') {
  const [params, setParams] = useSearchParams()
  const key = (value: string) => prefix + value
  const search = params.get(key('q')) || '', filter = params.get(key('filter')) || ''
  const offset = Math.max(0, Number(params.get(key('offset'))) || 0), limit = 20
  const [term, setTerm] = useState(search), [data, setData] = useState<PageData<T> | null>(null), [error, setError] = useState(''), [loading, setLoading] = useState(true), [revision, setRevision] = useState(0)
  const generation = useRef(0), paramsRef = useRef(params), endpointRef = useRef(endpoint)
  const editGeneration = useRef(0)
  const lastRequestKey = useRef('')
  useEffect(() => () => { editGeneration.current++ }, [])
  paramsRef.current = params; endpointRef.current = endpoint
  useEffect(() => { editGeneration.current++; generation.current++; setTerm(search) }, [search])
  const update = useCallback((values: Record<string, string>) => {
    const next = new URLSearchParams(paramsRef.current)
    Object.entries(values).forEach(([k, v]) => v ? next.set(prefix + k, v) : next.delete(prefix + k))
    paramsRef.current = next; setParams(next, { replace: true })
  }, [prefix, setParams])
  function setSearch(value: string) {
    setTerm(value); generation.current++; setLoading(true)
    const edit = ++editGeneration.current, path = endpointRef.current
    setTimeout(() => { if (editGeneration.current === edit && endpointRef.current === path) { update({ q: value, offset: '' }); setRevision(n => n + 1) } }, 275)
  }
  function setFilter(value: string) { generation.current++; update({ filter: value, offset: '' }) }
  function setOffset(value: number) { generation.current++; update({ offset: value ? String(value) : '' }) }
  const extraKey = JSON.stringify(extras)
  useEffect(() => {
    let alive = true
    let refresh: ReturnType<typeof setTimeout>
    const id = ++generation.current
    const requestKey = JSON.stringify([endpoint, search, filter, offset, extraKey])
    if (requestKey !== lastRequestKey.current || !data) setLoading(true)
    lastRequestKey.current = requestKey; setError('')
    const query = new URLSearchParams({ ...JSON.parse(extraKey), q: search, offset: String(offset), limit: String(limit), paged: 'true' })
    // Endpoint-specific filters are supplied via extras by the caller.
    api<PageData<T>>(endpoint + '?' + query.toString()).then(value => {
      if (!value || !Array.isArray(value.items) || typeof value.total !== 'number') throw new Error('Backend chưa hỗ trợ danh sách mới. Hãy khởi động lại backend bằng cấu hình đang dùng.')
      if (alive && id === generation.current) {
        if (offset && offset >= value.total) { update({ offset: value.total ? String(Math.floor((value.total - 1) / limit) * limit) : '' }); return }
        setData(value); setLoading(false)
        refresh = setTimeout(() => { if (alive) setRevision(n => n + 1) }, 5000)
      }
    }).catch(e => { if (alive && id === generation.current) { setError(e.message); setLoading(false) } })
    return () => { alive = false; generation.current++; clearTimeout(refresh) }
  }, [endpoint, search, filter, offset, extraKey, revision])
  const reload = useCallback(() => { setLoading(true); setRevision(n => n + 1) }, [])
  return { data, error, loading: loading || term !== search, term, filter, offset, limit, setSearch, setFilter, setOffset, reload }
}

export function ListToolbar({ label, value, onChange, children }: { label: string; value: string; onChange: (v: string) => void; children?: ReactNode }) {
  return <div className="list-toolbar"><label>{label}<input type="search" value={value} onChange={e => onChange(e.target.value)} placeholder="Nhập để tìm kiếm…" /></label>{children}</div>
}
export function ListState({ loading, error, empty, retry }: { loading: boolean; error: string; empty: boolean; retry: () => void }) {
  return <>{loading && <p role="status">Đang tải danh sách…</p>}{error && <p className="error" role="alert">{error} <button className="button subtle" onClick={retry}>Thử lại</button></p>}{!loading && !error && empty && <p>Không có kết quả phù hợp.</p>}</>
}
export function Pagination({ data, offset, onChange, disabled = false }: { data: PageData<unknown> | null; offset: number; onChange: (value: number) => void; disabled?: boolean }) {
  if (!data) return null
  return <div className="list-pagination"><span>{data.total ? `Hiển thị ${offset + 1}–${offset + data.items.length} / ${data.total} kết quả` : '0 kết quả'}</span>{(offset > 0 || data.has_more) && <div className="button-row"><button className="button subtle" disabled={disabled || !offset} onClick={() => onChange(Math.max(0, offset - data.limit))}>Trang trước</button><button className="button subtle" disabled={disabled || !data.has_more} onClick={() => onChange(offset + data.limit)}>Trang tiếp</button></div>}</div>
}

export type SampleRow = { id: string; display_name: string; created_at?: number; reference_status: string; process_status?: string; mode: string }
const names: Record<string, string> = { REGISTERED: 'Đang đăng ký', QUERY: 'Mẫu độc lập', REVOKED: 'Đã thay / thu hồi', COMPLETE: 'Hoàn chỉnh', ABORTED: 'Đã hủy' }
export function SampleTable({ samples, selected, choose, action = 'Chọn', disabled = false, scrollable = false }: { samples: SampleRow[]; selected?: string; choose: (id: string) => void; action?: string; disabled?: boolean; scrollable?: boolean }) {
  return <div className={scrollable ? "table-wrap sample-picker-scroll" : "table-wrap"}
    {...(scrollable ? { tabIndex: 0, role: 'region', 'aria-label': 'Cuộn để xem mẫu đã lưu' } : {})}><table className="sample-table"><thead><tr><th>Tên mẫu</th><th>Thời gian</th><th>Trạng thái</th><th>Thao tác</th></tr></thead><tbody>{samples.map(s => <tr key={s.id} className={selected === s.id ? 'selected-row' : ''} aria-selected={selected === s.id}><td><strong>{s.display_name}</strong>{selected === s.id && <small>Đang chọn</small>}</td><td>{s.created_at ? new Date(s.created_at * 1000).toLocaleString('vi-VN') : '—'}</td><td>{names[s.reference_status] || s.reference_status}{s.process_status && s.process_status !== 'COMPLETE' && <small>{names[s.process_status] || s.process_status}</small>}<small>{s.mode}</small></td><td><button type="button" className="button subtle" disabled={disabled} onClick={() => choose(s.id)} aria-label={`${action} mẫu ${s.display_name}`}>{action}</button></td></tr>)}</tbody></table></div>
}

import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { ReferenceL2 } from './reference-l2'
import { api } from './api'
import { createIdempotencyKey } from './idempotency'
import { useList, ListToolbar, ListState, Pagination, SampleTable } from './lists'
import type { SampleRow } from './lists'

type Sample = SampleRow & { qc: { ai_ready?: boolean } }
type Job = { id: string; status: string; payload: { message?: string; reason?: string } }
export function PersonReference({ person, close }: { person: { id: string; display_name: string; consent: boolean; status: string }; close: () => void }) {
  const location = useLocation(), library = location.pathname.startsWith('/admin') ? '/admin/samples' : '/app/history'
  const list = useList<Sample>(`/persons/${person.id}/reference-options`, {}, 'reference_')
  const data = list.data as (typeof list.data & { active_samples: Sample[]; mode: string })
  const [selected, setSelected] = useState(''), [error, setError] = useState(''), [message, setMessage] = useState(''), [busy, setBusy] = useState(false), [job, setJob] = useState<Job | null>(null)
  const enabled = person.consent && person.status === 'ACTIVE'
  useEffect(() => {
    if (!job || !['PENDING', 'RUNNING'].includes(job.status)) return
    let alive = true
    const timer = setInterval(() => api<Job>('/inferences/' + job.id).then(row => { if (alive) { setJob(row); if (!['PENDING', 'RUNNING'].includes(row.status)) list.reload() } }).catch(e => { if (alive) { setError(e.message); setJob(null) } }), 750)
    return () => { alive = false; clearInterval(timer) }
  }, [job?.id, job?.status, list.reload])
  async function prepare(id: string) {
    try { setJob(await api<Job>('/samples/' + id + '/inferences', 'POST', { task: 'REFERENCE', target_person_id: person.id, idempotency_key: createIdempotencyKey() })) }
    catch (e) { setError((e as Error).message) }
  }
  async function change() {
    setBusy(true); setError(''); setMessage(''); setJob(null)
    try { const result = await api<{ sample: Sample }>(`/persons/${person.id}/reference`, 'POST', { sample_id: selected }); setMessage(`Đã đặt ${result.sample.display_name} làm mẫu đăng ký cho ${person.display_name}. Mẫu cũ vẫn được giữ trong thư viện.`); list.reload(); window.dispatchEvent(new Event('persons-updated')); await prepare(result.sample.id) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const processing = busy || !!job && ['PENDING', 'RUNNING'].includes(job.status)
  return <section className="person-reference" aria-label={'Mẫu đăng ký của ' + person.display_name}>
    <div className="section-heading"><h3>Mẫu đăng ký · {person.display_name}</h3><button type="button" className="button subtle" onClick={close}>Đóng hồ sơ</button></div>
    {error && <p className="error" role="alert">{error}</p>}{message && <p className="notice" role="status">{message}</p>}
    {!enabled && <p>Hồ sơ đã thu hồi sự đồng ý trước đây; không thể đổi mẫu đăng ký.</p>}
    <div className="current-reference"><h4>Mẫu đăng ký hiện tại</h4>{data?.active_samples.length ? <ul>{data.active_samples.map(s => <li key={s.id}><strong>{s.display_name}</strong> <Link to={library + '?sample=' + s.id}>Xem mẫu</Link></li>)}</ul> : <p>{data ? 'Chưa có mẫu đăng ký trong chế độ này.' : 'Đang tải…'}</p>}</div>
    {data?.mode === 'HARDWARE' && <ReferenceL2 key={person.id} personId={person.id} disabled={!enabled || processing} onApplied={() => {
      setMessage('Đã cập nhật bộ mẫu đăng ký theo đề xuất L2.')
      list.reload(); window.dispatchEvent(new Event('persons-updated'))
    }} />}
    <ListToolbar label="Tìm mẫu đã lưu" value={list.term} onChange={list.setSearch} />
    <ListState loading={list.loading} error={list.error} empty={!data?.items.length} retry={list.reload} />
    <SampleTable samples={data?.items || []} selected={selected} choose={setSelected} disabled={!enabled || processing || list.loading} />
    <Pagination data={data} offset={list.offset} onChange={list.setOffset} disabled={list.loading} />
    {selected && <p>Mẫu đã chọn: {data?.items.find(s => s.id === selected)?.display_name || 'Đã chọn ở trang khác'}</p>}
    <button className="button primary" disabled={!selected || !enabled || processing} onClick={change}>Đặt làm mẫu đăng ký</button>
    {job && <p role="status">{processing ? 'Đang chuẩn bị AI…' : job.status === 'SUCCEEDED' ? 'Đã chuẩn bị AI. Có thể dùng mẫu khác để nhận diện.' : 'Đã đổi mẫu đăng ký; AI chưa sẵn sàng.'}</p>}
    {job && !['PENDING', 'RUNNING', 'SUCCEEDED'].includes(job.status) && selected && <details><summary>Chi tiết lỗi AI</summary><p>{job.payload.reason || job.payload.message}</p><button className="button subtle" onClick={() => prepare(selected)}>Thử lại AI</button></details>}
  </section>
}

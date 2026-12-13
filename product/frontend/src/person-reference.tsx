import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { api } from './api'

type Sample = { id: string; display_name: string; mode: string; reference_status: string; qc: { ai_ready?: boolean } }
type Options = { samples: Sample[]; active_samples: Sample[]; mode: string; has_more: boolean }
type Job = { id: string; status: string; payload: { message?: string; reason?: string } }

export function PersonReference({ person, close }: { person: { id: string; display_name: string; consent: boolean; status: string }; close: () => void }) {
  const location = useLocation(), library = location.pathname.startsWith('/admin') ? '/admin/samples' : '/app/history'
  const [data, setData] = useState<Options | null>(null), [search, setSearch] = useState(''), [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState(''), [error, setError] = useState(''), [message, setMessage] = useState(''), [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0), [job, setJob] = useState<Job | null>(null)
  const enabled = person.consent && person.status === 'ACTIVE'
  useEffect(() => {
    let alive = true
    setData(null)
    api<Options>(`/persons/${person.id}/reference-options?q=${encodeURIComponent(search)}&offset=${offset}`).then(value => { if (alive) setData(value) }).catch(e => { if (alive) setError(e.message) })
    return () => { alive = false }
  }, [person.id, search, offset, revision])
  useEffect(() => {
    if (!job || !['PENDING', 'RUNNING'].includes(job.status)) return
    let alive = true
    const timer = setInterval(() => {
      api<Job>('/inferences/' + job.id).then(value => {
        if (!alive) return
        setJob(value)
        if (!['PENDING', 'RUNNING'].includes(value.status)) setRevision(x => x + 1)
      }).catch(e => { if (alive) { setError(e.message); setJob(null) } })
    }, 750)
    return () => { alive = false; clearInterval(timer) }
  }, [job?.id, job?.status])
  async function prepare(sampleId: string) {
    try {
      const result = await api<Job>(`/samples/${sampleId}/inferences`, 'POST', { task: 'REFERENCE', target_person_id: person.id, idempotency_key: crypto.randomUUID() })
      setJob(result)
    } catch (e) { setError('Mẫu đã được đăng ký, nhưng chưa gửi được tác vụ AI: ' + (e as Error).message) }
  }
  async function change() {
    setBusy(true); setError(''); setMessage(''); setJob(null)
    try {
      const result = await api<{ sample: Sample }>(`/persons/${person.id}/reference`, 'POST', { sample_id: selected })
      setMessage(`Đã đặt ${result.sample.display_name} làm mẫu đăng ký cho ${person.display_name}. Mẫu cũ vẫn được giữ trong thư viện.`)
      setRevision(x => x + 1)
      window.dispatchEvent(new Event('persons-updated'))
      await prepare(result.sample.id)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const processing = !!job && ['PENDING', 'RUNNING'].includes(job.status)
  return <section className="person-reference" aria-label={'Mẫu đăng ký của ' + person.display_name}>
    <div className="section-heading"><h3>Mẫu đăng ký · {person.display_name}</h3><button type="button" className="button subtle" onClick={close}>Đóng hồ sơ</button></div>
    {error && <p className="error" role="alert">{error}</p>}{message && <p className="notice" role="status">{message}</p>}
    {!enabled && <p className="error">Hồ sơ đã thu hồi sự đồng ý; không thể đặt mẫu đăng ký.</p>}
    <p>Chế độ: <strong>{data?.mode || 'Đang tải'}</strong>. Chọn mẫu mới sẽ thay các mẫu tham chiếu đang dùng của hồ sơ trong chế độ này. Raw và lịch sử cũ được giữ nguyên.</p>
    <div className="current-reference"><h4>Mẫu đăng ký hiện tại</h4>{!data ? <p>Đang tải mẫu…</p> : data.active_samples.length ? <ul>{data.active_samples.map(s => <li key={s.id}><strong>{s.display_name}</strong> · {s.qc.ai_ready ? 'Đã chuẩn bị AI' : 'Chưa chuẩn bị AI'} <Link to={library + '?sample=' + s.id}>Xem mẫu</Link></li>)}</ul> : <p>Chưa có mẫu đăng ký trong chế độ này.</p>}</div>
    <label>Tìm mẫu đã lưu<input value={search} onChange={e => { setSearch(e.target.value); setOffset(0); setSelected('') }} placeholder="Ví dụ: Tai_xacminh_01" /></label>
    <label>Chọn mẫu làm mẫu đăng ký<select aria-label="Chọn mẫu làm mẫu đăng ký" value={selected} onChange={e => setSelected(e.target.value)} disabled={!data || busy || processing || !enabled}><option value="">Chọn một mẫu COMPLETE đã lưu</option>{data?.samples.map(s => <option key={s.id} value={s.id}>{s.display_name} · {s.mode} · {s.reference_status === 'REGISTERED' ? 'Đang đăng ký' : s.reference_status === 'REVOKED' ? 'Đã thu hồi tham chiếu' : 'Mẫu độc lập'}</option>)}</select></label>
    {data && data.samples.length === 0 && <p>Không có mẫu phù hợp. Chỉ hiển thị mẫu hoàn chỉnh của cùng tài khoản, cùng chế độ và chưa gắn với người khác.</p>}
    <div className="button-row">{(offset > 0 || data?.has_more) && <><button className="button subtle" disabled={offset === 0 || busy} onClick={() => { setOffset(x => Math.max(0, x - 100)); setSelected('') }}>Trang mẫu trước</button><button className="button subtle" disabled={!data?.has_more || busy} onClick={() => { setOffset(x => x + 100); setSelected('') }}>Trang mẫu tiếp</button></>}<button className="button primary" disabled={!selected || !enabled || busy || processing} onClick={change}>{busy ? 'Đang đổi mẫu…' : 'Đặt làm mẫu đăng ký'}</button>{data?.active_samples.length === 1 && <button className="button subtle" disabled={!enabled || busy || processing} onClick={() => { setError(''); void prepare(data.active_samples[0].id) }}>Chuẩn bị lại AI</button>}</div>
    {job && <p role="status">{processing ? 'Đang chuẩn bị AI cho mẫu đăng ký mới…' : job.status === 'SUCCEEDED' ? 'Đã chuẩn bị AI. Có thể dùng mẫu query khác để xác minh.' : `Đã đổi mẫu đăng ký; AI chưa sẵn sàng (${job.status}). ${job.payload.message || job.payload.reason || ''}`}</p>}
  </section>
}

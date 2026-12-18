import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api } from './api'
import { createIdempotencyKey } from './idempotency'
import { DetailedSignals } from './live'
import { signalHistoryPath, type SignalWindow } from './signal-window'
export { People } from './people'
import { useList, ListToolbar, ListState, Pagination, SampleTable } from './lists'
import { ResultCard } from './result-card'
import type { SimpleJob } from './result-card'
import { Empty, Glyph } from './components'
import type { Device } from './types'

type Person = { id: string; display_name: string; code: string; consent: boolean; status: string }
type Measurement = { id: string; purpose: string; status: string; draft_name: string; auto_name: string; error: string | null; sample_id?: string; device?: Device; created_at: number; config?: Record<string, number>; person_name?: string; reference_status?: string; workflow_job?: SimpleJob; ai_status?: { status: string } }
type Sample = { id: string; display_name: string; mode: string; process_status: string; finalized: boolean; reference_status: string; reference_person_id: string | null; raw_sha256: string; qc: { ai_ready: boolean; quality?: string; reasons?: string[] }; created_at: number; eligible_for_inference?: boolean }
type Result = { id: string; task: string; status: string; synthetic: boolean; payload: Record<string, unknown> }
const active = ['CREATED', 'CAPTURING', 'FINALIZING', 'PENDING_SYNC']
const phaseNames: Record<string, string> = { BASELINE: 'Đo nền', WAIT_EXPOSURE: 'Chuẩn bị & ổn định', EXPOSURE: 'Thu mùi', WAIT_RECOVERY: 'Chuyển đường khí', RECOVERY: 'Làm sạch bằng khí lọc', WAIT_FINISH: 'Chuẩn bị chốt', WAIT_NAME: 'Đang lưu tên', MONITOR: 'Theo dõi', ERROR: 'Lỗi thiết bị' }
const statusNames: Record<string, string> = { CREATED: 'Đang chuẩn bị', CAPTURING: 'Đang thu', FINALIZING: 'Đang chốt file', PENDING_SYNC: 'Đang đồng bộ', COMPLETED: 'Đã lưu', CANCELLED: 'Đã hủy · raw được giữ', FAILED: 'Lượt lỗi', REGISTERED: 'Tham chiếu', QUERY: 'Mẫu độc lập', REVOKED: 'Đã thu hồi', SUCCEEDED: 'Đã xử lý', MODEL_NOT_CONFIGURED: 'Chưa cấu hình model', NO_REFERENCE: 'Chưa có mẫu tham chiếu phù hợp', UNAVAILABLE: 'Không còn khả dụng', RUNNING: 'AI đang xử lý', PENDING: 'Đang chờ AI' }
export const statusText = (value: string) => statusNames[value] || value
export function AIResultDetails({ payload, people }: { payload: Record<string, unknown>; people: { id: string; display_name: string }[] }) {
  const candidates = Array.isArray(payload.candidates) ? payload.candidates.filter((item): item is { person_id: string; similarity: number; sample_id: string } => !!item && typeof item === 'object' && typeof item.person_id === 'string' && typeof item.similarity === 'number' && Number.isFinite(item.similarity)) : []
  const warnings = Array.isArray(payload.warnings) ? payload.warnings.filter((item): item is string => typeof item === 'string') : []
  return <>{payload.calibrated === false && <p className="notice">Chưa hiệu chuẩn ngưỡng · Điểm tương đồng không phải xác suất xác nhận danh tính.</p>}{candidates.length > 0 && <ol aria-label="Ứng viên đối sánh">{candidates.map(c => <li key={c.person_id}><strong>{people.find(p => p.id === c.person_id)?.display_name || 'Hồ sơ ' + c.person_id}</strong> · Độ tương đồng cosine: <span className="hash">{c.similarity.toFixed(6)}</span></li>)}</ol>}{warnings.map((w, i) => <p className="muted" key={i}>{w}</p>)}{typeof payload.reason === 'string' && <p className="muted">Lý do: {payload.reason}</p>}</>
}
export function Feedback({ error, message }: { error?: string; message?: string }) { return <>{error && <p className="error" role="alert">{error}</p>}{message && <p className="notice" role="status">{message}</p>}</> }
export function useResource<T>(path: string, interval = 0) {
  const [data, setData] = useState<T | null>(null), [error, setError] = useState('')
  const reload = useCallback(() => { api<T>(path).then(d => { setData(d); setError('') }).catch(e => setError(e.message)) }, [path])
  useEffect(() => { let alive = true; let timer: ReturnType<typeof setTimeout>; async function poll() { try { const d = await api<T>(path); if (alive) { setData(d); setError('') } } catch (e) { if (alive) setError((e as Error).message) }; if (alive && interval) timer = setTimeout(poll, interval) }; void poll(); return () => { alive = false; clearTimeout(timer) } }, [path, interval])
  return { data, error, reload }
}

export function ModeBanner() {
  const { data, error } = useResource<Device>('/device/status', 2000)
  const label = data?.mode === 'HARDWARE' ? 'HARDWARE THẬT' : data?.mode === 'EMULATED' ? 'EMULATION' : data?.mode === 'SIMULATED' ? 'SIMULATION' : 'ĐANG KẾT NỐI'
  return <div className={`stage-banner ${data?.synthetic ? 'synthetic-mode' : data ? 'real-mode' : ''}`}><span className="mode-tag"><Glyph kind="usb" />{label}</span><p>{error || (!data ? 'Đang lấy trạng thái thiết bị…' : data.synthetic ? 'Dữ liệu thử được lưu riêng. Không tác động phần cứng.' : 'Dữ liệu thiết bị thật. Theo dõi trạng thái và xác nhận của trạm.')}<span className="station-inline">Trạm: {data?.station_status || '…'}</span></p><span className="mode-code">{data?.mode || 'CONNECTING'}</span></div>
}

function WorkflowOutcome({ row }: { row: Measurement }) {
  const [error, setError] = useState(''), [busy, setBusy] = useState(false)
  const enrollment = row.purpose === 'ENROLLMENT', job = row.workflow_job
  if (row.purpose === 'VERIFICATION') return <div className="completion-state"><div><h2>Lượt xác minh 1:1 (lịch sử)</h2><p>Chức năng này đã bỏ; dữ liệu và kết quả cũ vẫn được giữ.</p>{job && <details><summary>Kết quả đã lưu</summary><pre>{JSON.stringify(job.payload, null, 2)}</pre></details>}</div></div>
  async function retry() { setBusy(true); setError(''); try { await api('/samples/' + row.sample_id + '/inferences', 'POST', { task: enrollment ? 'REFERENCE' : row.purpose, target_person_id: null, idempotency_key: createIdempotencyKey(), retry_job_id: job?.id }) } catch (e) { setError((e as Error).message) } finally { setBusy(false) } }
  return <div className="workflow-outcome">
    {enrollment ? <div className="completion-state success"><Glyph kind="check" /><div><h2>{row.reference_status === 'REGISTERED' ? 'Đã đăng ký mẫu mùi cho ' + (row.person_name || 'hồ sơ đã chọn') : 'Đã lưu mẫu; chưa thay mẫu đăng ký'}</h2>{row.reference_status === 'REGISTERED' && <p>{job?.status === 'SUCCEEDED' ? 'Mẫu sẵn sàng để nhận diện.' : !job || ['PENDING', 'RUNNING'].includes(job.status) ? row.ai_status?.status === 'READY' ? 'Đang chuẩn bị AI…' : 'AI chưa sẵn sàng; mẫu vẫn được liên kết với hồ sơ.' : 'Mẫu đã liên kết. Chưa thể chuẩn bị AI.'}</p>}</div></div> : job ? <ResultCard key={job.id} job={job} /> : <p>{row.ai_status?.status === 'READY' ? 'Đã lưu mẫu. Đang chờ phân tích…' : 'Đã lưu mẫu. AI chưa sẵn sàng.'}</p>}
    {job && (enrollment || ['gallery','f2','v6a'].includes(job.request_config?.model_key || '')) && !['PENDING', 'RUNNING', 'SUCCEEDED'].includes(job.status) && <button className="button subtle" disabled={busy} onClick={retry}>Thử lại AI</button>}<Feedback error={error} />
  </div>
}

export function MeasurementTracker({ userId, compact = false, measurementId }: { userId: string; compact?: boolean; measurementId?: string }) {
  const navigate = useNavigate()
  const { data, error } = useResource<Measurement[]>('/measurements', 900)
  const [selected, setSelected] = useState(() => sessionStorage.getItem('measurement:' + userId) || '')
  const [message, setMessage] = useState(''), [busy, setBusy] = useState(false), [actionError, setActionError] = useState('')
  const running = data?.find(m => active.includes(m.status))
  const id = measurementId || running?.id || selected
  const [historySeconds, setHistorySeconds] = useState<SignalWindow>(120)
  const detail = useResource<Measurement>(id ? signalHistoryPath('/measurements/' + id, historySeconds) : '/measurements', id ? 750 : 0)
  const row = id && detail.data && !Array.isArray(detail.data) ? detail.data : null
  useEffect(() => { const fn = (e: Event) => { const id = (e as CustomEvent<string>).detail; setSelected(id); sessionStorage.setItem('measurement:' + userId, id); setMessage('') }; window.addEventListener('measurement-started', fn); return () => window.removeEventListener('measurement-started', fn) }, [userId])
  if (!id) return error ? <Feedback error={error} /> : null
  async function cancel() { setBusy(true); setActionError(''); try { await api('/measurements/' + id + '/cancel', 'POST', {}); setMessage('Đã gửi yêu cầu hủy. Đang chốt raw.'); detail.reload() } catch (e) { setActionError((e as Error).message) } finally { setBusy(false) } }
  const device = row?.device
  const phases = ['BASELINE', 'WAIT_EXPOSURE', 'EXPOSURE', 'RECOVERY', 'SAVING']
  const current = row?.status === 'CREATED' ? '' : device?.phase || '', currentIndex = current === 'WAIT_RECOVERY' ? 3 : ['WAIT_FINISH', 'WAIT_NAME', 'MONITOR'].includes(current) ? 4 : Math.max(0, phases.indexOf(current))
  const cfg = row?.config || device?.config || {}, durations = [cfg.baseline_s ?? 60, (cfg.wait_prepare_s ?? 30) + (cfg.wait_stabilize_s ?? 60), cfg.exposure_s ?? 120, cfg.recovery_s ?? 30]
  const total = durations.reduce((a, b) => a + b, 0), elapsed = durations.slice(0, currentIndex).reduce((a, b) => a + b, 0) + (currentIndex < 4 ? Math.max(0, durations[currentIndex] - (device?.remaining_s ?? durations[currentIndex])) : 0)
  const progress = row?.status === 'COMPLETED' ? 100 : row?.status === 'CREATED' ? 0 : device ? Math.min(100, Math.round(elapsed / total * 100)) : 0
  const terminal = row && !active.includes(row.status), seconds = device?.remaining_s == null ? null : Math.max(0, Math.ceil(device.remaining_s))
  if (compact) return <section className="active-measurement-bar" aria-label="Trạng thái lượt đo"><div><Glyph kind={terminal ? 'check' : 'wave'} /><span><strong>{row?.draft_name || row?.auto_name || 'Đang tải lượt đo'}</strong><small>{row ? statusText(row.status) : 'Đang tải'}{device?.phase ? ' · ' + (phaseNames[device.phase] || device.phase) : ''}{seconds !== null ? ' · ' + seconds + ' s' : ''}</small></span></div><div><Link className="button subtle" to={'/app/measurements/' + id}>{terminal ? 'Xem lượt đo' : 'Quay lại lượt đo'}</Link>{terminal && <button className="icon-button" aria-label="Đóng thông báo lượt" onClick={() => { setSelected(''); sessionStorage.removeItem('measurement:' + userId) }}><Glyph kind="close" /></button>}</div><Feedback error={detail.error} /></section>
  return <section className={`panel measurement-tracker ${device ? 'is-capturing' : ''}`} aria-label="Lượt đo hiện tại"><div className="section-heading"><div className="heading-icon"><span className="capture-indicator"><Glyph kind={terminal ? 'check' : 'scan'} /></span><div><span className="eyebrow">MEASUREMENT / LIVE ACQUISITION</span><h2>{(row?.draft_name || (row?.purpose === 'ENROLLMENT' && row.person_name)) || row?.auto_name || 'Đang tải lượt đo'}</h2></div></div><span className={`badge ${row?.status === 'FAILED' ? 'red' : row?.status === 'CANCELLED' ? 'amber' : 'green'}`} data-testid="measurement-status">{row && statusText(row.status)}</span></div>
    <Feedback error={actionError || detail.error} message={message} />
    <div className="measurement-actions"><span><Glyph kind="database" />{row?.status === 'COMPLETED' ? 'Đã chốt file & ghi database' : 'Tự động lưu sau khi chốt file'}</span><div>{row && ['CREATED', 'CAPTURING'].includes(row.status) && <button className="button danger" disabled={busy} onClick={cancel}><Glyph kind="close" />Hủy lượt</button>}{terminal && <button className="button subtle" onClick={() => { setSelected(''); sessionStorage.removeItem('measurement:' + userId); navigate('/app') }}>Trở về tổng quan</button>}</div></div>
    {device && <><div className="measurement-body"><div className="countdown-block"><span>THỜI GIAN CÒN LẠI CỦA PHA</span><div className="countdown" aria-label="Thời gian còn lại">{seconds === null ? '—' : String(Math.floor(seconds / 60)).padStart(2, '0') + ':' + String(seconds % 60).padStart(2, '0')}</div><strong>{phaseNames[current] || current || 'Đang chuẩn bị'}</strong></div><div className="measurement-instructions"><span className="eyebrow">HƯỚNG DẪN THAO TÁC</span><h3>{device.instruction || (current === 'RECOVERY' ? 'Giữ kết nối, đang hồi phục bằng khí lọc.' : 'Giữ đúng vị trí, hệ thống đang thu tín hiệu.')}</h3><p>Tự chuyển pha và lưu dữ liệu. Bạn có thể rời trang; quá trình đo tiếp tục trên trạm.</p><div className="capture-readouts"><div><Glyph kind="wave" /><span>Bơm / PWM<strong>{device.pump_pwm_pct}%</strong></span></div><div><Glyph kind="usb" /><span>Van được lệnh<strong>{device.valve_energized ? 'ON/B · Lấy mẫu' : 'OFF/A · Khí lọc'}</strong></span></div><div><Glyph kind="shield" /><span>Chất lượng<strong>{device.quality?.overall || 'Đang đánh giá'}</strong></span></div></div></div></div>
      <div className="progress-caption"><span>Tiến trình thu mẫu theo cấu hình lượt</span><strong>{progress}%</strong></div><div className="measurement-progress" role="progressbar" aria-label="Tiến trình thu mẫu" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}><span style={{ width: progress + '%' }} /></div>
      <ol className="phase-strip">{phases.map((phase, i) => <li key={phase} className={i === currentIndex ? 'current' : i < currentIndex ? 'done' : ''}><span className="phase-dot">{i < currentIndex ? <Glyph kind="check" /> : <Glyph kind={phase === 'SAVING' ? 'database' : 'wave'} />}</span><div><strong>{phaseNames[phase] || 'Tự động lưu'}</strong><small>{i < 4 ? durations[i] + ' s' : 'Chốt file & ghi DB'}</small></div></li>)}</ol>
      {device.quality?.overall && device.quality.overall !== 'STABLE' && <div className="quality-notice"><Glyph kind="alert" /><p>Chất lượng tín hiệu: {device.quality.overall}. Đây là thông báo đánh giá; hệ thống không tự kéo dài lượt đo.</p></div>}
      <DetailedSignals device={device} seconds={historySeconds} onSeconds={setHistorySeconds} />
    </>}
    {terminal && (row.status === 'COMPLETED' ? <WorkflowOutcome row={row} /> : <p>Dữ liệu raw của lượt được giữ lại.</p>)}
{row?.error && <Feedback error={row.error} />}
  </section>
}


export function MeasurementPage({ userId }: { userId: string }) {
  const { identifier } = useParams()
  return <div className="measurement-page"><div className="page-title"><div><h1>Theo dõi lượt đo</h1><p>Quy trình tiếp tục trên trạm khi bạn chuyển trang.</p></div><Link className="button subtle" to="/app">Về tổng quan</Link></div><MeasurementTracker userId={userId} measurementId={identifier} /></div>
}

export function Library({ compact = false, admin = false }: { compact?: boolean; admin?: boolean }) {
  const [params, setParams] = useSearchParams()
  const rows = useList<Sample>('/samples', { status: params.get('sample_filter') || '' }, 'sample_')
  const people = useResource<Person[]>('/persons', 4000)
  const totals = useResource<{ samples: number; reference_samples?: number; measurements?: number }>(admin ? '/admin/dashboard' : '/dashboard')
  const id = params.get('sample') || '', historyTab = params.get('view') === 'measurements'
  const [error, setError] = useState(''), [message, setMessage] = useState(''), [busy, setBusy] = useState(false)
  const selected = useResource<Sample>(id ? '/samples/' + id : '/samples', id ? 2000 : 0)
  const sample = id && selected.data && !Array.isArray(selected.data) ? selected.data : null
  const results = useResource<Result[]>(id ? '/samples/' + id + '/inferences' : '/samples', id ? 1000 : 0)
  function setHistoryTab(value: boolean) { const next = new URLSearchParams(params); value ? next.set('view', 'measurements') : next.delete('view'); setParams(next, { replace: true }) }
  function choose(value: string) { const next = new URLSearchParams(params); value ? next.set('sample', value) : next.delete('sample'); setParams(next, { replace: true }); setError(''); setMessage('') }
  async function prepare() { if (!sample) return; setBusy(true); setError(''); try { await api('/samples/' + id + '/inferences', 'POST', { task: 'REFERENCE', target_person_id: null, idempotency_key: createIdempotencyKey() }); setMessage('Đã xếp tác vụ AI. Kết quả cập nhật tự động.'); results.reload() } catch (e) { setError((e as Error).message) } finally { setBusy(false) } }
  async function revoke() { try { await api('/samples/' + id + '/revoke-reference', 'POST', {}); setMessage('Đã thu hồi mẫu tham chiếu. Raw vẫn được giữ.'); rows.reload(); selected.reload() } catch (e) { setError((e as Error).message) } }
  async function rename(e: FormEvent<HTMLFormElement>) { e.preventDefault(); try { await api('/samples/' + id, 'PATCH', { display_name: new FormData(e.currentTarget).get('name') }); setMessage('Đã đổi tên hiển thị; UUID và raw được giữ nguyên.'); rows.reload(); selected.reload() } catch (e) { setError((e as Error).message) } }
  if (!compact && historyTab && !id) return <><div className="page-title"><div><h1>Lịch sử lượt đo</h1><p>Theo dõi các lượt thu đã thực hiện.</p></div></div><div className="content-tabs"><button onClick={() => setHistoryTab(false)}>Mẫu đã lưu</button><button aria-pressed>Lịch sử lượt đo</button></div><MeasurementHistory /></>
  return <>{!compact && <div className="page-title"><div><span className="eyebrow">SAMPLE LIBRARY</span><h1>{id ? 'Chi tiết mẫu' : admin ? 'Quản lý mẫu mùi' : 'Thư viện mẫu'}</h1><p>Chọn mẫu để xem chi tiết, chạy lại AI hoặc quản lý mẫu tham chiếu.</p></div></div>}
    {!compact && !id && <div className="library-summary" aria-label="Tổng số trước khi tìm kiếm và lọc"><span><strong>{totals.data?.samples ?? '—'}</strong> tổng mẫu đã lưu</span>{totals.data?.reference_samples !== undefined && <span><strong>{totals.data.reference_samples}</strong> tổng mẫu tham chiếu</span>}{totals.data?.measurements !== undefined && <span><strong>{totals.data.measurements}</strong> tổng lượt đo</span>}</div>}
    {!compact && !id && <div className="content-tabs"><button aria-pressed onClick={() => setHistoryTab(false)}>Mẫu đã lưu</button><button onClick={() => setHistoryTab(true)}>Lịch sử lượt đo</button></div>}
    {id && <div className="sample-back"><button className="button subtle" onClick={() => choose('')}>Chọn mẫu khác</button></div>}
    <section className="panel"><div className="section-heading"><h2>{id ? 'Thông tin mẫu' : compact ? 'Dùng mẫu đã lưu' : 'Mẫu đã lưu'}</h2><span>{rows.data?.items.length || 0} mẫu trong trang</span></div><Feedback error={error || rows.error || people.error || (id ? selected.error : '')} message={message} />{!id && <>
      <ListToolbar label="Tìm tên mẫu" value={rows.term} onChange={rows.setSearch}><label>Loại mẫu<select aria-label="Loại mẫu" value={rows.filter} onChange={e => rows.setFilter(e.target.value)}><option value="">Tất cả</option><option value="REGISTERED">Tham chiếu</option><option value="QUERY">Mẫu độc lập</option><option value="REVOKED">Đã thay / thu hồi</option></select></label></ListToolbar>
      <ListState loading={rows.loading} error={rows.error} empty={!rows.data?.items.length} retry={rows.reload} />
      <SampleTable samples={rows.data?.items || []} choose={choose} action="Xem" disabled={rows.loading} />
      <Pagination data={rows.data} offset={rows.offset} onChange={rows.setOffset} disabled={rows.loading} />
      </>}
      {sample && <div className="sample-detail" key={id}><div className="section-heading"><h3>{sample.display_name}</h3><span className="badge amber">{sample.mode}</span></div><dl className="detail-grid"><div><dt>Quy trình / Lưu file</dt><dd>{sample.process_status} / {sample.finalized ? 'Đã chốt · DB committed' : 'Chưa chốt'}</dd></div><div><dt>Phân loại</dt><dd>{statusText(sample.reference_status)}</dd></div><div><dt>Chất lượng / AI readiness</dt><dd>{sample.qc.quality || 'Xem dữ liệu chi tiết'} / {sample.qc.ai_ready ? 'Đã chuẩn bị' : 'Chưa chuẩn bị model'}</dd></div><div><dt>Thời gian</dt><dd>{new Date(sample.created_at * 1000).toLocaleString('vi-VN')}</dd></div></dl><details><summary>Thông tin định danh và kiểm tra dữ liệu</summary><p className="hash">UUID: {sample.id}<br />SHA256 raw: {sample.raw_sha256}</p></details>
        <form className="inline-form" onSubmit={rename}><label>Tên hiển thị<input name="name" defaultValue={sample.display_name} maxLength={100} required /></label><button className="button subtle">Đổi tên mẫu</button>{sample.reference_status === 'REGISTERED' && <button type="button" className="button subtle" onClick={revoke}>Thu hồi tham chiếu</button>}{admin && <a className="button subtle" href={'/api/v1/admin/samples/' + id + '/export'}>Tải raw CSV</a>}</form>
        <div className="button-row">{sample.eligible_for_inference && <><Link className="button primary" to={'/app/identify?sample=' + id}>Nhận diện danh tính</Link><Link className="button subtle" to={'/app/coffee?sample=' + id}>Phát hiện cà phê</Link></>}{sample.reference_status === 'REGISTERED' && <button className="button subtle" disabled={busy} onClick={prepare}>Chuẩn bị lại AI</button>}</div>
        <details><summary>Lịch sử phân tích</summary><Feedback error={results.error} />{(Array.isArray(results.data) ? results.data : []).filter(r => r.task).map(r => r.task === 'REFERENCE' || r.task === 'VERIFICATION' ? <details key={r.id}><summary>{r.task} · {statusText(r.status)} (lịch sử)</summary><pre>{JSON.stringify(r.payload, null, 2)}</pre></details> : <ResultCard key={r.id} job={r} people={people.data || []} />)}</details>
      </div>}
    </section></>
}

function MeasurementHistory() {
  const [params] = useSearchParams()
  const rows = useList<Measurement>('/measurements', { status: params.get('history_filter') || '' }, 'history_')
  return <section className="panel table-wrap"><h2>Lịch sử lượt đo</h2><ListToolbar label="Tìm lượt đo" value={rows.term} onChange={rows.setSearch}><label>Trạng thái<select value={rows.filter} onChange={e => rows.setFilter(e.target.value)}><option value="">Tất cả</option>{['COMPLETED','CANCELLED','FAILED','CAPTURING'].map(s => <option key={s} value={s}>{statusText(s)}</option>)}</select></label></ListToolbar>
    <ListState loading={rows.loading} error={rows.error} empty={!rows.data?.items.length} retry={rows.reload} />
    <table><thead><tr><th>Mẫu</th><th>Chức năng</th><th>Trạng thái</th><th>Thời gian</th><th>Thao tác</th></tr></thead><tbody>{rows.data?.items.map(m => <tr key={m.id}><td>{m.draft_name || m.auto_name}</td><td>{{ ENROLLMENT: 'Đăng ký', IDENTIFICATION: 'Nhận diện', COFFEE: 'Cà phê', VERIFICATION: 'Xác minh 1:1 (lịch sử)' }[m.purpose] || m.purpose}</td><td>{statusText(m.status)}</td><td>{new Date(m.created_at * 1000).toLocaleString('vi-VN')}</td><td><Link to={'/app/measurements/' + m.id}>Xem</Link></td></tr>)}</tbody></table>
    <Pagination data={rows.data} offset={rows.offset} onChange={rows.setOffset} disabled={rows.loading} />
  </section>
}

function PumpPwmControls({ status, reload }: { status: Device['pump_pwm']; reload: () => void }) {
  const [draft, setDraft] = useState(80), [busy, setBusy] = useState(false), [error, setError] = useState('')
  const [jobId, setJobId] = useState<string | null>(null)
  const [min, max, step] = status?.bounds ?? [80, 80, 1]
  const value = Math.min(max, Math.max(min, draft))
  const queued = jobId !== null && status?.job?.id !== jobId && status?.applied_pct != null
  const pending = busy || queued || status?.job?.state === 'PENDING'
  const reason = status?.reason ?? (!status ? 'Đang tải trạng thái thiết bị' : '')
  const disabled = Boolean(reason || pending)
  async function apply(pct: number) {
    setBusy(true); setError('')
    try {
      const job = await api<{ id: string }>('/admin/device/pwm', 'POST', { pct, idempotency_key: createIdempotencyKey() })
      setJobId(job.id); reload()
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }
  return <fieldset className="pump-pwm">
    <legend>Mức điều khiển bơm (PWM %)</legend>
    <label>Giá trị chọn {value}%<input type="range" min={min} max={max} step={step} value={value} disabled={disabled} onChange={event => setDraft(Number(event.currentTarget.value))} /></label>
    <p aria-live="polite">ESP32 đã xác nhận {status?.applied_pct == null ? '—' : status.applied_pct + '%'}</p>
    <div className="button-row">
      <button className="button primary" disabled={disabled} onClick={() => void apply(value)}>Áp dụng</button>
      <button className="button subtle" disabled={disabled} onClick={() => { setDraft(80); void apply(80) }}>Về 80%</button>
    </div>
    {pending ? <p role="status">Đang chờ ESP32 xác nhận</p> : reason && <p>{reason}</p>}
    <Feedback error={error || status?.job?.error || ''} />
  </fieldset>
}

export function DeviceControls({ section = 'session' }: { section?: 'session' | 'timing' }) {
  const state = useResource<Device>('/device/status', 1000), config = useResource<Record<string, number>>('/admin/settings')
  const [error, setError] = useState(''), [message, setMessage] = useState(''), [busy, setBusy] = useState(false), [seconds, setSeconds] = useState(60)
  async function action(action: string) { setBusy(true); setError(''); try { await api('/admin/device/actions', 'POST', { action, seconds, ...(action === 'clean' ? { idempotency_key: createIdempotencyKey() } : {}) }); setMessage('Đã thực hiện: ' + action); state.reload() } catch (e) { setError((e as Error).message) } finally { setBusy(false) } }
  async function timings(e: FormEvent<HTMLFormElement>) { e.preventDefault(); const d = new FormData(e.currentTarget), body = Object.fromEntries([...d].map(([k, v]) => [k, Number(v)])); try { await api('/admin/settings', 'PATCH', body); setMessage('Đã lưu cấu hình. Các lượt đang có giữ snapshot cũ.'); config.reload() } catch (e) { setError((e as Error).message) } }
  const d = state.data
  return <>{section === 'session' && <section className="panel pump-session"><h2>Phiên thiết bị & bảo trì</h2><Feedback error={error || state.error || config.error} message={message} /><div className="device-summary"><span className="badge">{d?.station_status || '…'} · {d?.phase || 'Chưa mở'}</span><span>Bơm {d?.pump_pwm_pct ?? 0}%</span><span>Van {d?.valve_energized ? 'ON/B · Lấy mẫu' : 'OFF/A · Khí lọc'}</span><span>Heartbeat: {d?.heartbeat_healthy === undefined ? '—' : d.heartbeat_healthy ? 'OK' : 'Chưa ổn định'}</span></div><PumpPwmControls status={d?.pump_pwm} reload={state.reload} /><p>{d?.message}</p><div className="button-row"><button className="button primary" disabled={busy || d?.station_status !== 'OFFLINE'} onClick={() => action('open')}>Mở phiên & warm-up</button><button className="button danger" disabled={busy || d?.station_status === 'OFFLINE'} onClick={() => action('close')}>Kết thúc phiên an toàn</button></div><p className="muted">Mở phiên hardware sẽ tự bật bơm 80% sau preflight hợp lệ. Kết thúc phiên gửi OFF và đóng kết nối. Sau lỗi phải kết thúc và kiểm tra thiết bị trước khi mở lại.</p><div className="inline-form"><label>Vệ sinh bằng khí lọc (giây)<input type="number" value={seconds} min={1} max={3600} onChange={e => setSeconds(Number(e.target.value))} /></label><button className="button subtle" disabled={busy || d?.station_status !== 'READY'} onClick={() => action('clean')}>Vệ sinh đường khí</button>{d?.synthetic && <button className="button subtle" disabled={busy || d?.station_status === 'OFFLINE'} onClick={() => action('fault')}>Giả lập lỗi thiết bị</button>}</div><p className="muted">Vệ sinh được ghi thành lượt kỹ thuật ABORTED, giữ bơm 80% và van khí lọc; không làm mẫu tham chiếu.</p>{d?.writer && <details><summary>Thông tin kỹ thuật, quality & ACK</summary><pre>{JSON.stringify({ device: d.device_info, writer: d.writer, quality: d.quality, messages: d.messages, off_confirmed: d.off_confirmed }, null, 2)}</pre></details>}</section>}
    {section === 'timing' && <section className="panel"><h2>Thời gian quy trình</h2><p className="muted">Chỉ đổi khi trạm rảnh. Mỗi giá trị từ 1 đến 3600 giây. Mặc định 60 + 30 + 60 + 120 + 30 = 300 giây.</p>{config.data && <form className="inline-form" key={JSON.stringify(config.data)} onSubmit={timings}>{Object.entries(config.data).map(([key, value]) => <label key={key}>{{ baseline_s: 'Nền', wait_prepare_s: 'Chuẩn bị', wait_stabilize_s: 'Ổn định', exposure_s: 'Thu mùi', recovery_s: 'Hồi phục' }[key] || key}<input name={key} type="number" min={1} max={3600} defaultValue={value} required /></label>)}<button className="button primary" disabled={d?.capturing}>Lưu thời gian</button></form>}<Feedback error={error || config.error} message={message} /></section>}</>
}

export function Backups() {
  const rows = useResource<{ id: string; bytes: number }[]>('/admin/backups'), [error, setError] = useState(''), [message, setMessage] = useState(''), [busy, setBusy] = useState(false)
  async function run(id?: string) { setBusy(true); setError(''); try { const r = await api<{ config_path?: string }>('/admin/backups' + (id ? '/' + id + '/restore' : ''), 'POST', {}); setMessage(id ? 'Đã khôi phục vào thư mục mới: ' + r.config_path : 'Đã tạo bản sao database và dữ liệu product với kiểm tra hash.'); rows.reload() } catch (e) { setError((e as Error).message) } finally { setBusy(false) } }
  return <><div className="page-title"><div><span className="eyebrow">SYSTEM BACKUP</span><h1>Sao lưu & khôi phục</h1><p>Backup gồm database và dữ liệu product. Restore tạo vùng mới, không ghi đè hệ thống đang chạy.</p></div></div><section className="panel"><Feedback error={error || rows.error} message={message} /><button className="button primary" disabled={busy} onClick={() => run()}>Tạo bản sao lưu</button><p className="muted">Kết thúc phiên thiết bị trước khi tạo backup. Sau restore, tắt server và chọn file cấu hình mới theo PRODUCT_RUN.md. Các phiên đăng nhập cũ bị thu hồi.</p>{rows.data?.map(row => <article className="backup-row" key={row.id}><div><strong>{row.id}</strong><small>{Math.ceil(row.bytes / 1024)} KB</small></div><a className="button subtle" href={'/api/v1/admin/backups/' + row.id}>Tải ZIP</a><button className="button subtle" disabled={busy} onClick={() => run(row.id)}>Khôi phục vào vùng mới</button></article>)}{rows.data?.length === 0 && <Empty title="Chưa có bản sao">Tạo backup đầu tiên trước khi thay đổi cấu hình vận hành.</Empty>}</section></>
}

export function Help() { return <><div className="page-title"><h1>Hướng dẫn sử dụng</h1></div><section className="panel help"><h2>Đăng ký mẫu mùi</h2><ol><li>Chọn hoặc tạo hồ sơ có sự đồng ý sử dụng mẫu.</li><li>Bấm Bắt đầu thu và theo dõi hướng dẫn cùng 8 biểu đồ.</li><li>Khi hoàn tất, mẫu tự lưu và liên kết với hồ sơ. Mẫu mới hợp lệ thay mẫu đăng ký cũ; dữ liệu cũ được giữ.</li></ol><h2>Nhận diện danh tính</h2><p>Thu mẫu mới với tên tùy chọn hoặc dùng mẫu đã lưu. Hệ thống tự phân tích sau khi thu xong, hiển thị danh tính gần nhất. Bấm Chi tiết kết quả để xem Top 3 và điểm từng người. Kết quả gần nhất chưa phải xác nhận danh tính đã hiệu chuẩn.</p><h2>Phát hiện cà phê</h2><p>Thu mẫu mới hoặc dùng mẫu đã lưu. AI cà phê hoạt động độc lập.</p><h2>Hủy lượt và phiên thu</h2><p>Hủy lượt giữ dữ liệu raw và không tắt bơm. Tắt hệ thống thu mùi để kết thúc phiên an toàn. WAIT 90 giây vẫn thu liên tục trên đường lấy mẫu.</p><p>Simulation, Emulation và MOCK là dữ liệu thử, được ghi nhãn riêng. User chỉ truy cập dữ liệu được phép; thu hồi đồng ý cũng thu hồi tham chiếu.</p></section></> }

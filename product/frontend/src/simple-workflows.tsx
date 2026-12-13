import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from './api'
import { DetailedSignals } from './live'
import type { Device } from './types'
import { Feedback, People, useResource } from './workflows'
import { ResultCard } from './result-card'
import type { SimpleJob } from './result-card'

type Person = { id: string; display_name: string; consent: boolean; status: string }
type Sample = { id: string; display_name: string; reference_status: string; process_status: string; finalized: boolean; mode: string }
export function Capture({ purpose = 'ENROLLMENT', coffee = false }: { purpose?: 'ENROLLMENT' | 'IDENTIFICATION' | 'COFFEE'; coffee?: boolean }) {
  const task = coffee ? 'COFFEE' : purpose
  const navigate = useNavigate(), [params, setParams] = useSearchParams()
  const [personId, setPersonId] = useState(''), [name, setName] = useState(''), [source, setSource] = useState(params.has('sample') ? 'saved' : 'new')
  const [sampleId, setSampleId] = useState(params.get('sample') || ''), [busy, setBusy] = useState(false), [error, setError] = useState(''), [createPerson, setCreatePerson] = useState(false), [hasReference, setHasReference] = useState(false)
  const [requestKey, setRequestKey] = useState(() => crypto.randomUUID()), [jobId, setJobId] = useState(params.get('job') || '')
  const people = useResource<Person[]>('/persons'), device = useResource<Device>('/device/status', 1200)
  const samples = useResource<Sample[]>('/samples?status=QUERY')
  const job = useResource<SimpleJob>(jobId ? '/inferences/' + jobId : '/models/status', jobId ? 750 : 0)
  const models = useResource<Record<string, { status: string }>>('/models/status', 5000)
  useEffect(() => { let active = true; setHasReference(false); if (personId) api<{ active_samples: unknown[] }>('/persons/' + personId + '/reference-options').then(d => { if (active) setHasReference(d.active_samples.length > 0) }).catch(() => undefined); return () => { active = false } }, [personId])
  async function start(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError('')
    try {
      const m = await api<{ id: string }>('/measurements', 'POST', { purpose: task, person_id: task === 'ENROLLMENT' ? personId : null, name: task === 'ENROLLMENT' ? '' : name, idempotency_key: requestKey })
      setRequestKey(crypto.randomUUID()); window.dispatchEvent(new CustomEvent('measurement-started', { detail: m.id })); navigate('/app/measurements/' + m.id)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function identify() {
    setBusy(true); setError('')
    try { const row = await api<SimpleJob>('/samples/' + sampleId + '/inferences', 'POST', { task, target_person_id: null, idempotency_key: crypto.randomUUID() }); setJobId(row.id); setParams({ sample: sampleId, job: row.id }, { replace: true }) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const title = task === 'ENROLLMENT' ? 'Đăng ký mẫu mùi' : task === 'COFFEE' ? 'Phát hiện cà phê' : 'Nhận diện danh tính'
  const offline = device.data?.station_status === 'OFFLINE'
  const pending = busy || (!!jobId && ['PENDING', 'RUNNING'].includes(job.data?.status || 'PENDING'))
  return <div className="simple-workflow"><div className="page-title"><h1>{title}</h1></div>
    {params.get('notice') === 'verification-removed' && <p className="notice">Xác minh 1:1 đã được bỏ. Bạn có thể nhận diện danh tính trong các hồ sơ đã đăng ký.</p>}
    {task !== 'ENROLLMENT' && <div className="source-choice" role="group" aria-label="Nguồn mẫu"><button className={source === 'new' ? 'selected' : ''} onClick={() => setSource('new')}>Thu mẫu mới</button><button className={source === 'saved' ? 'selected' : ''} onClick={() => setSource('saved')}>Dùng mẫu đã lưu</button></div>}
    <section className="panel simple-form"><Feedback error={error || people.error || (source === 'new' ? device.error : samples.error)} />
      {source === 'new' ? <form onSubmit={start}>
        {task === 'ENROLLMENT' ? <><label>Hồ sơ đăng ký<select aria-label="Hồ sơ đăng ký" required value={personId} onChange={e => setPersonId(e.target.value)} disabled={busy}><option value="">Chọn hồ sơ</option>{people.data?.filter(p => p.consent && p.status === 'ACTIVE').map(p => <option key={p.id} value={p.id}>{p.display_name}</option>)}</select></label><button type="button" className="button subtle" onClick={() => setCreatePerson(!createPerson)}>Tạo hồ sơ mới</button>{hasReference && <p className="notice">Hồ sơ này đã đăng ký. Thu mẫu mới sẽ thay thế mẫu đăng ký hiện tại.</p>}</> : <label>Tên mẫu (tùy chọn)<input value={name} onChange={e => setName(e.target.value)} maxLength={100} placeholder="Để trống để tự đặt tên" /></label>}
        {offline && <button type="button" className="button subtle" disabled={busy} onClick={async () => { setBusy(true); setError(''); try { await api('/device/actions', 'POST', { action: 'open' }); device.reload() } catch (e) { setError((e as Error).message) } finally { setBusy(false) } }}>Bật hệ thống thu mùi</button>}
        <button className="button primary start-button" disabled={busy || !device.data || !!device.data.capturing || ['OFFLINE', 'FAULT', 'WARMING_UP'].includes(device.data?.station_status || '')}>{busy ? 'Đang bắt đầu…' : 'Bắt đầu thu'}</button>
        {device.data?.capturing && <p>Trạm đang có lượt đo. Vui lòng chờ.</p>}
      </form> : <><label>Mẫu đã lưu<select aria-label="Mẫu đã lưu" value={sampleId} onChange={e => { setSampleId(e.target.value); setJobId(''); setParams({ sample: e.target.value }, { replace: true }) }}><option value="">Chọn mẫu</option>{samples.data?.filter(s => s.finalized && s.process_status === 'COMPLETE' && (!device.data || s.mode === device.data.mode)).map(s => <option key={s.id} value={s.id}>{s.display_name}</option>)}</select></label><button className="button primary" disabled={!sampleId || pending} onClick={identify}>{pending ? 'Đang phân tích…' : title}</button></>}
      {models.data?.[task === 'ENROLLMENT' ? 'REFERENCE' : task]?.status === 'MODEL_NOT_CONFIGURED' && <p className="muted">AI chưa sẵn sàng. Mẫu thu vẫn được lưu.</p>}
    </section>
    {createPerson && task === 'ENROLLMENT' && <People formOnly onCreated={person => { people.reload(); setPersonId(person.id); setCreatePerson(false) }} />}
    {source === 'new' && <DetailedSignals device={device.data} />}
    {source === 'saved' && jobId && job.data?.task && <ResultCard job={job.data} people={people.data || []} />}
  </div>
}

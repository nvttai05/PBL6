import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from './api'
import { createIdempotencyKey } from './idempotency'
import { DetailedSignals } from './live'
import { signalHistoryPath, type SignalWindow } from './signal-window'
import type { Device } from './types'
import { Feedback, People, useResource } from './workflows'
import { SamplePicker } from './sample-picker'
import type { SampleRow } from './lists'
import { ResultCard } from './result-card'
import type { SimpleJob } from './result-card'

type Person = { id: string; display_name: string; consent: boolean; status: string }
export function Capture({ purpose = 'ENROLLMENT', coffee = false }: { purpose?: 'ENROLLMENT' | 'IDENTIFICATION' | 'COFFEE'; coffee?: boolean }) {
  const task = coffee ? 'COFFEE' : purpose
  const navigate = useNavigate(), [params, setParams] = useSearchParams()
  const [personId, setPersonId] = useState(''), [name, setName] = useState(''), [source, setSource] = useState(params.has('sample') ? 'saved' : 'new')
  const [sampleId, setSampleId] = useState(params.get('sample') || ''), [busy, setBusy] = useState(false), [error, setError] = useState(''), [createPerson, setCreatePerson] = useState(false), [hasReference, setHasReference] = useState(false)
  const [requestKey, setRequestKey] = useState(() => createIdempotencyKey()), [jobId, setJobId] = useState(params.get('job') || '')
  const [j3Candidate,setJ3Candidate]=useState(false)
  const [seconds, setSeconds] = useState<SignalWindow>(60)
  const people = useResource<Person[]>('/persons'), device = useResource<Device>(signalHistoryPath('/device/status', seconds), 1200)
  const [selectedSample, setSelectedSample] = useState<SampleRow | null>(null)
  const job = useResource<SimpleJob>(jobId ? '/inferences/' + jobId : '/models/status', jobId ? 750 : 0)
  const models = useResource<Record<string, { status: string }>>('/models/status', 5000)
  const [modelKey,setModelKey] = useState('')
  const choices = useResource<{default: string; options: {key:string;label:string;ready:boolean;reason:string|null;people?:string[];ready_new?:boolean}[]}>(
    task === 'ENROLLMENT' ? '/models/status' : '/models/options?task=' + task, 5000)
  const selectedModel = modelKey || choices.data?.default || ''
  const selectedOption = choices.data?.options?.find(item => item.key === selectedModel)
  const blocked = selectedOption?.ready === false || (source==='new' && selectedOption?.ready_new===false)

  useEffect(() => { let active = true; setHasReference(false); if (personId) api<{ active_samples: unknown[] }>('/persons/' + personId + '/reference-options').then(d => { if (active) setHasReference(d.active_samples.length > 0) }).catch(() => undefined); return () => { active = false } }, [personId])
  async function start(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError('')
    try {
      const m = await api<{ id: string }>('/measurements', 'POST', { purpose: task, person_id: task === 'ENROLLMENT' ? personId : null, name, idempotency_key: requestKey, ...(selectedModel ? {model_key:selectedModel} : {}), ...(task==='ENROLLMENT' && j3Candidate ? {j3_candidate:true} : {}) })
      setRequestKey(createIdempotencyKey()); window.dispatchEvent(new CustomEvent('measurement-started', { detail: m.id })); navigate('/app/measurements/' + m.id)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function identify() {
    setBusy(true); setError('')
    try { const row = await api<SimpleJob>('/samples/' + sampleId + '/inferences', 'POST', { task, target_person_id: null, idempotency_key: createIdempotencyKey(), ...(selectedModel ? {model_key:selectedModel} : {}) }); setJobId(row.id); setParams(previous => { const next = new URLSearchParams(previous); next.set('sample', sampleId); next.set('job', row.id); return next }, { replace: true }) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const title = task === 'ENROLLMENT' ? 'Đăng ký mẫu mùi' : task === 'COFFEE' ? 'Phát hiện cà phê' : 'Nhận diện danh tính'
  const offline = device.data?.station_status === 'OFFLINE'
  const pending = busy || (!!jobId && ['PENDING', 'RUNNING'].includes(job.data?.status || 'PENDING'))
  return <div className="simple-workflow"><div className="page-title"><h1>{title}</h1></div>
    {params.get('notice') === 'verification-removed' && <p className="notice">Xác minh 1:1 đã được bỏ. Bạn có thể nhận diện danh tính trong các hồ sơ đã đăng ký.</p>}
    {task !== 'ENROLLMENT' && <div className="source-choice" role="group" aria-label="Nguồn mẫu"><button className={source === 'new' ? 'selected' : ''} onClick={() => setSource('new')}>Thu mẫu mới</button><button className={source === 'saved' ? 'selected' : ''} onClick={() => setSource('saved')}>Dùng mẫu đã lưu</button></div>}
    <section className="panel simple-form"><Feedback error={error || people.error || (source === 'new' ? device.error : '')} />
      {task === 'IDENTIFICATION' && !!choices.data?.options?.length && <label>Phương pháp nhận diện<select value={selectedModel} disabled={busy}
        onChange={event=>{setModelKey(event.target.value); setRequestKey(createIdempotencyKey())}}>
        {choices.data.options.map(item=><option key={item.key} value={item.key} disabled={!item.ready}>{item.label}{item.reason?' · '+item.reason:''}</option>)}
      </select></label>}
      {selectedModel==='j3' && !!selectedOption?.people?.length && <p>J3 dùng các mẫu đăng ký cùng phiên: {selectedOption.people.join(', ')}.</p>}
      {source==='new' && selectedModel==='j3' && selectedOption?.ready_new===false && <p>Phiên đang mở cần ít nhất hai mẫu đăng ký hiện hành để thu lượt đối sánh J3.</p>}
      {task === 'COFFEE' && <p className="muted">Model cà phê V6A{blocked ? ' · Chưa sẵn sàng' : ''}</p>}
      {source === 'new' ? <form onSubmit={start}>
        {task === 'ENROLLMENT' ? <><label>Hồ sơ đăng ký<select aria-label="Hồ sơ đăng ký" required value={personId} onChange={e => setPersonId(e.target.value)} disabled={busy}><option value="">Chọn hồ sơ</option>{people.data?.filter(p => p.consent && p.status === 'ACTIVE').map(p => <option key={p.id} value={p.id}>{p.display_name}</option>)}</select></label><button type="button" className="button subtle" onClick={() => setCreatePerson(!createPerson)}>Tạo hồ sơ mới</button>{device.data?.mode==='HARDWARE' && <label className="j3-check"><input type="checkbox" checked={j3Candidate} onChange={e=>{setJ3Candidate(e.target.checked);setRequestKey(createIdempotencyKey())}} />Thu làm ứng viên L2</label>}{j3Candidate && <p>Mẫu được giữ riêng để L2 gợi ý trong mục Đổi mẫu đăng ký. Mẫu tham chiếu hiện tại vẫn được dùng.</p>}{hasReference && !j3Candidate && <p className="notice">Hồ sơ này đã đăng ký. Thu mẫu mới sẽ thay thế mẫu đăng ký hiện tại.</p>}</> : null}
        <label>Tên mẫu (tùy chọn)<input value={name} onChange={e => setName(e.target.value)} maxLength={100} placeholder="Để trống để tự đặt tên" /></label>
        {offline && <button type="button" className="button subtle" disabled={busy} onClick={async () => { setBusy(true); setError(''); try { await api('/device/actions', 'POST', { action: 'open' }); device.reload() } catch (e) { setError((e as Error).message) } finally { setBusy(false) } }}>Bật hệ thống thu mùi</button>}
        <button className="button primary start-button" disabled={busy || blocked || !device.data || !!device.data.capturing || ['OFFLINE', 'FAULT', 'WARMING_UP'].includes(device.data?.station_status || '')}>{busy ? 'Đang bắt đầu…' : 'Bắt đầu thu'}</button>
        {device.data?.capturing && <p>Trạm đang có lượt đo. Vui lòng chờ.</p>}
      </form> : <SamplePicker selected={sampleId} onSelected={setSelectedSample} choose={value => {
        setSampleId(value); setJobId('')
        setParams(previous => { const next = new URLSearchParams(previous); next.set('sample', value); next.delete('job'); return next }, { replace: true })
      }} action={
        <button className="button primary" disabled={blocked || !sampleId || selectedSample?.id !== sampleId || pending}
          onClick={identify}>{pending ? 'Đang phân tích…' : title}</button>
      } />}


      {models.data?.[task === 'ENROLLMENT' ? 'REFERENCE' : task]?.status === 'MODEL_NOT_CONFIGURED' && <p className="muted">AI chưa sẵn sàng. Mẫu thu vẫn được lưu.</p>}
    </section>
    {createPerson && task === 'ENROLLMENT' && <People formOnly onCreated={person => { people.reload(); setPersonId(person.id); setCreatePerson(false) }} />}
    {source === 'new' && <DetailedSignals device={device.data} seconds={seconds} onSeconds={setSeconds} />}
    {source === 'saved' && jobId && job.data?.task && <ResultCard job={job.data} people={people.data || []} />}
  </div>
}

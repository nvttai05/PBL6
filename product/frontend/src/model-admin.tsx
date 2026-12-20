import { useState } from 'react'
import { J3Admin } from './j3-admin'
import { api } from './api'
import { Feedback, useResource } from './workflows'

type Policy = Record<string, { default: string }>
type Choice = { key: string; task: string; label: string; status: string }

export function ModelAdmin() {
  const { data, error: loadError } = useResource<{ policy: Policy; models: Choice[] }>('/admin/model-policy')
  const [selected, setSelected] = useState('')
  const [saved, setSaved] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const current = saved || data?.policy.IDENTIFICATION.default || ''
  const value = selected || current

  async function save() {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const policy = await api<Policy>('/admin/model-policy', 'POST', { task: 'IDENTIFICATION', default: value })
      setSaved(policy.IDENTIFICATION.default)
      setSelected('')
      setMessage('Đã lưu phương pháp mặc định.')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return <><div className="page-title"><h1>Quản lý model</h1></div>
    <Feedback error={error || loadError} message={message} />
    {data && <>
      <section className="panel"><h2>Nhận diện danh tính</h2>
        <label>Phương pháp mặc định<select value={value} disabled={busy} onChange={e=>setSelected(e.target.value)}>
          {data.models.filter(model=>model.task==='IDENTIFICATION' && model.key!=='j3').map(model=>
            <option value={model.key} key={model.key} disabled={model.status!=='READY'}>
              {model.label}{model.status==='READY' ? '' : ' · Chưa sẵn sàng'}
            </option>)}
        </select></label>
        <button className="button primary" disabled={busy || value===current} onClick={save}>Lưu cấu hình</button>
      </section>
      <section className="panel"><h2>Phát hiện cà phê</h2>
        <p>V6A · {data.models.some(model=>model.key==='v6a' && model.status==='READY') ? 'Sẵn sàng' : 'Chưa sẵn sàng'}</p>
      </section>
      <J3Admin />
    </>}
  </>
}

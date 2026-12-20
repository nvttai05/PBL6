import { useState } from 'react'
import { api } from './api'
import { Feedback, useResource } from './workflows'

type Candidate = {id: string; name: string}
type Person = {id: string; name: string; samples: Candidate[]}
type Status = {
  owners: {id: string; label: string}[]
  owner: string
  people: Person[]
  session_open: boolean
  available: boolean
  approved_current: boolean
  approved: Record<string, {Q: number; weak: boolean; sample_id: string}>
}

export function J3Admin() {
  const [owner, setOwner] = useState('')
  const { data, error, reload } = useResource<Status>('/admin/j3' + (owner ? '?owner_id=' + encodeURIComponent(owner) : ''), 5000)
  const [excluded, setExcluded] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const selected = data?.people.map(person => [person.id, person.samples.filter(sample => !excluded.includes(sample.id)).map(sample => sample.id)] as const) ?? []
  const ready = (owner === '' || owner === data?.owner) && data?.available && data?.session_open && selected.length === 3 && selected.every(([, ids]) => ids.length >= 1 && ids.length <= 4)

  async function approve() {
    if (!data || !ready) return
    setBusy(true)
    setFeedback('')
    try {
      await api('/admin/j3', 'POST', {owner_id: data.owner, samples: Object.fromEntries(selected)})
      reload()
    } catch (error) {
      setFeedback((error as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return <section className="panel">
    <h2>Bộ chuẩn J3 + L2</h2>
    <Feedback error={feedback || error} />
    {data && <>
      <label>Chủ thư viện mẫu<select value={owner || data.owner} disabled={busy} onChange={event => {
        setOwner(event.target.value); setExcluded([]); setFeedback('')
      }}>{data.owners.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label>
      {!data.available && <p>Bộ model J3 chưa sẵn sàng.</p>}
      {!data.session_open && <p>Mở phiên phần cứng và đợi trạm rảnh để duyệt mẫu.</p>}
      {data.people.length !== 3 && <p>J3 cần đúng 3 hồ sơ đang hoạt động và đã đồng ý trong thư viện.</p>}
      {data.people.length === 3 && <ul>{data.people.map(person => <li key={person.id}>
        <strong>{person.name}</strong>
        {person.samples.length === 0 && <p>Chưa có mẫu hợp lệ trong phiên này.</p>}
        {person.samples.map(sample => <label className="j3-check" key={sample.id}>
          <input type="checkbox" checked={!excluded.includes(sample.id)} disabled={busy}
            onChange={event => setExcluded(old => event.target.checked ? old.filter(id => id !== sample.id) : [...old, sample.id])} />
          {sample.name}
        </label>)}
        {data.approved[person.id] && <p>Mẫu đã duyệt: {person.samples.find(sample => sample.id === data.approved[person.id].sample_id)?.name ?? data.approved[person.id].sample_id} · Q {data.approved[person.id].Q}{data.approved[person.id].weak ? ' · Tín hiệu yếu' : ''}</p>}
      </li>)}</ul>}
      {selected.some(([, ids]) => ids.length > 4) && <p>Chọn tối đa 4 ứng viên mỗi hồ sơ.</p>}
      {data.approved_current && <p role="status">Bộ chuẩn đã duyệt cho phiên hiện tại. Giữ phiên mở rồi thu mẫu đối sánh.</p>}
      <button className="button primary" disabled={busy || !ready} onClick={() => void approve()}>{busy ? 'Đang chạy L2…' : 'Duyệt bộ chuẩn J3'}</button>
    </>}
  </section>
}

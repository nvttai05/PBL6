import { useState } from 'react'
import { api } from './api'

type Candidate = { id: string; name: string; registered: boolean }
type Group = { id: string; name: string; samples: Candidate[] }
type Session = { id: string; created_at: number; people: Group[] }
type Catalog = { available: boolean; sessions: Session[] }
type Proposal = {
  preview: string
  selected: { person_id: string; person_name: string; sample_name: string; registered: boolean; current_name: string | null; Q: number; weak: boolean }[]
}

export function ReferenceL2({ personId, disabled, onApplied }: {
  personId: string; disabled: boolean; onApplied: () => void
}) {
  const path = '/persons/' + personId + '/reference-l2'
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [sessionId, setSessionId] = useState('')
  const [samples, setSamples] = useState<Record<string, string[]>>({})
  const [proposal, setProposal] = useState<Proposal | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const session = catalog?.sessions.find(item => item.id === sessionId)
  const groups = Object.fromEntries(Object.entries(samples).filter(([, ids]) => ids.length))
  const ready = !disabled && !busy && !!session && !!groups[personId] &&
    Object.keys(groups).length >= 2 && Object.keys(groups).length <= 30 && Object.values(groups).every(ids => ids.length <= 4)

  function chooseSession(item?: Session) {
    setSessionId(item?.id ?? '')
    setSamples(Object.fromEntries((item?.people ?? []).map(p => [
      p.id, p.samples.length <= 4 ? p.samples.map(sample => sample.id) : p.samples.filter(sample => sample.registered).map(sample => sample.id),
    ])))
    setProposal(null)
    setError('')
  }
  async function open() {
    if (catalog) { setCatalog(null); setProposal(null); return }
    setBusy(true); setError('')
    try {
      const result = await api<Catalog>(path)
      setCatalog(result)
      chooseSession(result.sessions[0])
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  async function run(apply: boolean) {
    if (!ready || (apply && !proposal)) return
    setBusy(true); setError('')
    try {
      const result = await api<Proposal>(path, 'POST', {
        session_id: sessionId, samples: groups, ...(apply ? { preview: proposal?.preview } : {}),
      })
      if (apply) { setCatalog(null); setProposal(null); onApplied() }
      else setProposal(result)
    } catch (err) {
      setError((err as Error).message)
      if (apply) setProposal(null)
    } finally { setBusy(false) }
  }

  return <div className="current-reference">
    <button type="button" className="button subtle" disabled={disabled || busy} onClick={() => void open()}>
      {catalog ? 'Đóng gợi ý L2' : 'Gợi ý mẫu bằng L2'}
    </button>
    {error && <p role="alert" className="error">{error}</p>}
    {catalog && <div>
      {!catalog.available ? <p>L2 cần bộ model và dữ liệu phần cứng.</p> :
       !catalog.sessions.length ? <p>Cần ít nhất hai hồ sơ có ứng viên đã gán đúng người trong cùng phiên.</p> : <>
        <label>Phiên thu mẫu đăng ký<select value={sessionId} disabled={busy}
          onChange={event => chooseSession(catalog.sessions.find(item => item.id === event.target.value))}>
          {catalog.sessions.map(item => <option key={item.id} value={item.id}>{new Date(item.created_at * 1000).toLocaleString('vi-VN')} · {item.people.length} hồ sơ</option>)}
        </select></label>
        <p>Chọn 1–4 ứng viên mỗi hồ sơ. Bỏ chọn tất cả để loại hồ sơ đó khỏi lượt gợi ý.</p>
        {session?.people.map(person => <fieldset key={person.id} disabled={busy}>
          <legend>{person.name}</legend>
          {person.samples.map(sample => <label className="j3-check" key={sample.id}>
            <input type="checkbox" checked={samples[person.id]?.includes(sample.id) ?? false} onChange={event => {
              const checked = event.target.checked
              setSamples(old => ({ ...old, [person.id]: checked ? [...(old[person.id] ?? []), sample.id] : (old[person.id] ?? []).filter(id => id !== sample.id) }))
              setProposal(null)
            }} />
            {sample.name}{sample.registered ? ' · Đang đăng ký' : ''}
          </label>)}
        </fieldset>)}
        <button type="button" className="button subtle" disabled={!ready} onClick={() => void run(false)}>{busy ? 'Đang xử lý…' : 'Tính gợi ý L2'}</button>
        {proposal && <div>
          <h4>Đề xuất mẫu đăng ký</h4>
          <ul>{proposal.selected.map(row => <li key={row.person_id}>
            {row.person_name}: {row.registered ? 'giữ ' + row.sample_name : (row.current_name || 'Chưa có mẫu') + ' → ' + row.sample_name} · Q {row.Q}{row.weak ? ' · Tín hiệu yếu' : ''}
          </li>)}</ul>
          <p>Áp dụng sẽ cập nhật mẫu đăng ký chung cho J3, Gallery Z+BME và F2.</p>
          <button type="button" className="button primary" disabled={!ready} onClick={() => void run(true)}>Áp dụng các mẫu L2 đã chọn</button>
        </div>}
      </>}
    </div>}
  </div>
}

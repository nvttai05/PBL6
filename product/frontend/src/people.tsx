import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from './api'
import { PersonReference } from './person-reference'
import { useList, ListToolbar, ListState, Pagination } from './lists'

type Person = { id: string; display_name: string; code: string; consent: boolean; status: string }
export function People({ formOnly = false, onCreated }: { formOnly?: boolean; onCreated?: (person: Person) => void }) {
  const list = useList<Person>('/persons', {}, 'person_')
  const [message, setMessage] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false), [selected, setSelected] = useState(''), [deleting, setDeleting] = useState<Person | null>(null)
  useEffect(() => { const reload = () => list.reload(); window.addEventListener('persons-updated', reload); return () => window.removeEventListener('persons-updated', reload) }, [list.reload])
  async function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const form = e.currentTarget, d = new FormData(form); setBusy(true); setError('')
    try { const person = await api<Person>('/persons', 'POST', { display_name: d.get('name'), code: '', consent: d.get('consent') === 'on' }); form.reset(); setMessage('Đã tạo hồ sơ danh tính.'); onCreated?.(person); list.reload(); window.dispatchEvent(new Event('persons-updated')) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function remove() {
    if (!deleting) return
    setBusy(true); setError('')
    try { await api('/persons/' + deleting.id, 'DELETE', {}); setMessage('Đã xóa hồ sơ ' + deleting.display_name + '. Mẫu đo và lịch sử vẫn được giữ.'); setSelected(''); setDeleting(null); list.reload(); window.dispatchEvent(new Event('persons-updated')) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return <section className="panel people-page"><h2>{formOnly ? 'Tạo hồ sơ mới' : 'Hồ sơ danh tính'}</h2>
    <form className="inline-form" onSubmit={create}><label>Tên danh tính<input name="name" required maxLength={100} /></label><label className="check-label"><input type="checkbox" name="consent" required /> Đồng ý lưu mẫu mùi và dùng cho đối sánh</label><button className="button primary" disabled={busy}>Tạo hồ sơ</button></form>
    {error && !deleting && <p role="alert" className="error">{error}</p>}{message && <p role="status" className="notice">{message}</p>}
    {!formOnly && <><ListToolbar label="Tìm hồ sơ" value={list.term} onChange={list.setSearch} /><ListState loading={list.loading} error={list.error} empty={!list.data?.items.length} retry={list.reload} />
      <div className="person-list">{list.data?.items.map(p => <div className="person-entry" key={p.id}><article><div><button className="person-open" onClick={() => setSelected(selected === p.id ? '' : p.id)} aria-expanded={selected === p.id}>{p.display_name}</button>{!p.consent && <small>Đã thu hồi trước đây</small>}</div><div className="button-row"><button className="button subtle" disabled={busy || !p.consent || p.status !== 'ACTIVE'} onClick={() => setSelected(p.id)}>Đổi mẫu đăng ký</button><button className="button danger" disabled={busy} aria-label={'Xóa hồ sơ ' + p.display_name} onClick={() => { setError(''); setDeleting(p) }}>Xóa hồ sơ</button></div></article>{selected === p.id && <PersonReference person={p} close={() => setSelected('')} />}</div>)}</div>
      <Pagination data={list.data} offset={list.offset} onChange={list.setOffset} disabled={list.loading} /></>}
    {deleting && <div className="dialog-backdrop"><section role="dialog" aria-modal="true" aria-labelledby="delete-person-title" className="panel confirm-dialog" onKeyDown={e => {
      if (e.key === 'Escape' && !busy) setDeleting(null)
      if (e.key === 'Tab') {
        const buttons = e.currentTarget.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')
        const first = buttons[0], last = buttons[buttons.length - 1]
        if (!first) e.preventDefault()
        else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
      }
    }}><h2 id="delete-person-title">Xóa hồ sơ {deleting.display_name}?</h2><p>Hồ sơ sẽ không còn dùng để nhận diện. Các mẫu đo và lịch sử vẫn được giữ.</p>{error && <p role="alert" className="error">{error}</p>}<div className="button-row"><button className="button subtle" autoFocus disabled={busy} onClick={() => setDeleting(null)}>Không xóa</button><button className="button danger" disabled={busy} onClick={remove}>Xác nhận xóa</button></div></section></div>}
  </section>
}

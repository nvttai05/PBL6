import { useEffect, useState } from 'react'
import { api } from './api'
import { useList, ListToolbar, ListState, Pagination, SampleTable } from './lists'
import type { SampleRow } from './lists'

export function SamplePicker({ selected, choose, onSelected }: { selected: string; choose: (id: string) => void; onSelected: (sample: SampleRow | null) => void }) {
  const list = useList<SampleRow>('/samples', { eligible_for_inference: 'true' }, 'pick_')
  const [sample, setSample] = useState<SampleRow | null>(null), [error, setError] = useState('')
  useEffect(() => {
    let alive = true; setSample(null); setError(''); onSelected(null)
    if (selected) api<SampleRow>('/samples/' + selected + '/eligibility').then(row => { if (alive) { setSample(row); onSelected(row) } }).catch(e => { if (alive) setError(e.message) })
    return () => { alive = false }
  }, [selected, onSelected])
  return <section aria-label="Danh sách mẫu đã lưu">
    <ListToolbar label="Tìm mẫu đã lưu" value={list.term} onChange={list.setSearch} />
    {sample && <p className="notice">Đang chọn: <strong>{sample.display_name}</strong></p>}
    {sample?.reference_status === 'REGISTERED' && <p className="muted">Mẫu đang chọn sẽ không được dùng làm tham chiếu cho chính lượt nhận diện này.</p>}
    {error && <p role="alert" className="error">{error}</p>}
    <ListState loading={list.loading} error={list.error} empty={!list.data?.items.length} retry={list.reload} />
    <SampleTable samples={list.data?.items || []} selected={selected} choose={choose} disabled={list.loading} />
    <Pagination data={list.data} offset={list.offset} onChange={list.setOffset} disabled={list.loading} />
  </section>
}

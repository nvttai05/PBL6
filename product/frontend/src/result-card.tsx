import { useState } from 'react'

export type SimpleJob = { id: string; task: string; status: string; synthetic: boolean; payload: Record<string, unknown> }
export function ResultCard({ job, people = [] }: { job: SimpleJob; people?: { id: string; display_name: string }[] }) {
  const [details, setDetails] = useState(false)
  const candidates = (Array.isArray(job.payload.candidates) ? job.payload.candidates : []) as { person_id: string; display_name?: string; score?: number; similarity?: number; rank?: number }[]
  const name = (id: string) => candidates.find(c => c.person_id === id)?.display_name || people.find(p => p.id === id)?.display_name || 'Hồ sơ không còn hiển thị'
  const pending = ['PENDING', 'RUNNING'].includes(job.status)
  const winner = typeof job.payload.winner_person_id === 'string' ? job.payload.winner_person_id : job.payload.decision === 'UNCERTAIN' ? null : candidates[0]?.person_id
  const coffee = job.task === 'COFFEE'
  const success = job.status === 'SUCCEEDED'
  return <section className="panel simple-result" aria-label="Kết quả nhận diện">
    {job.synthetic && <p className="badge amber">MOCK · Kết quả kiểm thử</p>}
    <p>{pending ? 'Đang phân tích mẫu…' : coffee ? 'Kết quả cà phê' : 'Danh tính gần nhất'}</p>
    {!pending && <h2 className="result-name">{!success ? job.status === 'NO_REFERENCE' ? 'Chưa có hồ sơ mùi phù hợp' : 'Chưa thể phân tích mẫu' : job.synthetic ? 'Kết quả mô phỏng' : coffee ? job.payload.decision === 'DETECTED' ? 'Có dấu hiệu cà phê' : 'Không phát hiện dấu hiệu cà phê' : winner ? name(winner) : 'Chưa có danh tính gần nhất duy nhất'}</h2>}
    {!success && !pending && <p>Mẫu đã được lưu. {job.status === 'MODEL_NOT_CONFIGURED' ? 'AI chưa sẵn sàng.' : 'Bạn có thể thử lại sau khi kiểm tra hệ thống.'}</p>}
    {!pending && <button type="button" className="button subtle" onClick={() => setDetails(!details)} aria-expanded={details}>Chi tiết kết quả</button>}
    {details && <div className="result-details">
      {job.payload.experimental === true && <p className="notice">Gallery Z+BME tái dựng thử nghiệm; chưa xác nhận khớp runtime gốc.</p>}
      {candidates.length > 0 && <><h3>Top 3 danh tính</h3><table><thead><tr><th>Hạng</th><th>Danh tính</th><th>{job.payload.score_type === 'gallery_z_bme_fusion' ? 'Điểm đối sánh Gallery Z+BME' : 'Điểm đối sánh'}</th></tr></thead><tbody>{candidates.slice(0, 3).map((c, index) => <tr key={c.person_id}><td>Top {index + 1}</td><td>{name(c.person_id)}</td><td>{typeof (c.score ?? c.similarity) === 'number' ? (c.score ?? c.similarity)!.toFixed(8) : '—'}</td></tr>)}</tbody></table><p className="muted">Điểm cao hơn đứng trước; không phải xác suất xác nhận danh tính.</p>{candidates.length > 3 && <details><summary>Xem tất cả danh tính</summary><ol>{candidates.map(c => <li key={c.person_id}>{name(c.person_id)} · {c.score ?? c.similarity ?? '—'}</li>)}</ol></details>}</>}
      <details><summary>Thông tin kỹ thuật</summary><pre>{JSON.stringify(job.payload, null, 2)}</pre></details>
    </div>}
  </section>
}

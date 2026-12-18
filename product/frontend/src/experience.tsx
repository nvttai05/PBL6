import { useState } from 'react'
import { SensorOverview, UserStationControls } from './live'
import { SignalWindowPicker, signalHistoryPath, type SignalWindow } from './signal-window'
import { Link, useSearchParams } from 'react-router-dom'
import { Empty, Glyph, Trace } from './components'
import { DeviceControls, Feedback, statusText, useResource } from './workflows'
import type { AdminDashboard, AuditLog, Dashboard, Device } from './types'

export type ModelInfo = { status: string; model_version?: string | null; synthetic?: boolean; calibrated?: boolean | null; protocol_validated?: boolean; warning?: string }
export type ModelStatus = Record<string, ModelInfo>
export const stationText = (s?: string) => ({ READY: 'Sẵn sàng đo', BUSY: 'Đang thu mẫu', OFFLINE: 'Chưa mở phiên', FAULT: 'Cần kiểm tra', WARMING_UP: 'Đang khởi tạo' }[s || ''] || 'Đang kết nối')
export const modeText = (s?: string) => ({ SIMULATED: 'SIMULATION', EMULATED: 'EMULATION', HARDWARE: 'HARDWARE THẬT' }[s || ''] || 'ĐANG KẾT NỐI')
const sensorNames = ['TGS2602', 'MQ3 #1', 'MQ135 #2', 'MQ3 #2', 'BME688']

export function ScentFingerprint({ scanning = false }: { scanning?: boolean }) {
  return <div className={`scent-art ${scanning ? 'scanning' : ''}`}>
    <svg viewBox="0 0 440 260" fill="none" role="img" aria-label="Minh họa mảng cảm biến và dấu vân tay mùi, không phải kết quả đo">
      <defs><pattern id="sensor-grid" width="22" height="22" patternUnits="userSpaceOnUse"><path d="M22 0H0V22" stroke="currentColor" strokeWidth=".5" /></pattern></defs>
      <rect width="440" height="260" fill="url(#sensor-grid)" opacity=".13" />
      <g stroke="currentColor"><path d="M135 100V78h28 M277 78h28v22 M135 164v20h28 M277 184h28v-20" strokeWidth="2" opacity=".7" />
      {[0, 1, 2, 3, 4, 5].map(i => <path key={i} d={`M${158 + i * 10} 170v-${34 + i * 3}a${62 - i * 10} ${62 - i * 10} 0 0 1 ${124 - i * 20} 0v${24 + i * 3}`} strokeWidth="2.4" opacity={.4 + i * .1} />)}
      <path d="M218 125v58 M230 125v50" strokeWidth="2.4" />
      {[[65, 55], [65, 130], [65, 207], [375, 55], [375, 207]].map(([x, y], i) => <g key={i}><path d={`M${x} ${y}H${x < 220 ? 108 : 332}L${x < 220 ? 135 : 305} ${y < 130 ? 100 : 160}`} opacity=".4" /><rect x={x - 17} y={y - 17} width="34" height="34" rx="8" fill="#122A3E" /><rect x={x - 6} y={y - 6} width="12" height="12" rx="2" strokeWidth="1.5" /><circle cx={x + 12} cy={y - 12} r="2" fill="currentColor" stroke="none" /></g>)}
      </g><path className="scan-line" d="M135 130h170" stroke="#A5B4FC" strokeWidth="1.5" />
      <text x="220" y="235" textAnchor="middle" fill="#94A3B8" fontSize="11" fontFamily="monospace">SENSOR ARRAY / SCENT FINGERPRINT</text>
    </svg><span className="art-caption">Minh họa công nghệ · Không phải kết quả phân tích</span>
  </div>
}

export function SensorHealth({ device }: { device: Device | null }) {
  return <div className="sensor-health" aria-label="Trạng thái năm cảm biến">{sensorNames.map((name, i) => {
    const channel = device?.channels[i], hasValue = channel?.value != null
    return <div key={name}><span className={`sensor-light ${hasValue ? 'ok' : ''}`} /><div><strong>{name}</strong><small>{hasValue ? 'Có dữ liệu' : device?.station_status === 'OFFLINE' ? 'Chưa kết nối' : 'Chưa có dữ liệu hợp lệ'}</small></div><Glyph kind="chip" /></div>
  })}</div>
}

export function AIEngine({ compact = false }: { compact?: boolean }) {
  const { data, error } = useResource<ModelStatus>('/models/status', 5000)
  const labels: Record<string, string> = { IDENTIFICATION: 'Nhận diện 1:N', VERIFICATION: 'Xác minh 1:1', COFFEE: 'Phát hiện cà phê', REFERENCE: 'Mẫu tham chiếu' }
  return <section className={`panel ai-engine ${compact ? 'compact' : ''}`}><div className="section-heading"><div className="heading-icon"><Glyph kind="chip" /><h2>AI Engine</h2></div><span className="badge indigo">AI INFERENCE</span></div><Feedback error={error} />
    {!data && !error && <p role="status">Đang kiểm tra model…</p>}
    <div className="model-list">{data && Object.entries(data).filter(([task]) => !compact || task !== 'REFERENCE').map(([task, info]) => <div key={task}><span>{labels[task] || task}</span><span className={`model-state ${info.synthetic ? 'mock' : info.status === 'READY' ? 'ready' : ''}`}>{info.synthetic ? 'MOCK · Kiểm thử' : info.status === 'READY' ? info.calibrated === false ? 'Model thật · Chưa hiệu chuẩn' : 'Sẵn sàng' : info.status === 'MODEL_NOT_CONFIGURED' ? 'Chưa tích hợp model' : info.status}</span></div>)}</div>{data && Object.values(data).some(info => info.protocol_validated === false) && <p className="panel-foot">Model thật đã tích hợp. Độ chính xác trên quy trình đo mới chưa được nghiệm thu; danh tính chỉ đối sánh và xếp hạng.</p>}<p className="panel-foot">Kết quả MOCK chỉ kiểm tra luồng phần mềm.</p></section>
}

export function Telemetry({ compact = false, title = true, device: supplied }: { compact?: boolean; title?: boolean; device?: Device }) {
  const [seconds, setSeconds] = useState<SignalWindow>(120)
  const { data, error } = useResource<Device>(signalHistoryPath('/device/status', seconds), 1000), device = (seconds === 120 ? supplied : undefined) || data
  const [group, setGroup] = useState<'odor' | 'environment'>('odor')
  const channels = group === 'odor' ? device?.channels.slice(0, 5) : device?.channels.slice(5)
  return <section className="panel monitoring">{title && <div className="section-heading"><div><h2>Tín hiệu cảm biến trực tiếp</h2><p>Chọn nhóm tín hiệu cần theo dõi.</p></div><span className={`badge ${device?.synthetic ? 'amber' : 'green'}`}>{modeText(device?.mode)}</span></div>}
    <div className="content-tabs" role="group" aria-label="Nhóm tín hiệu"><button aria-pressed={group === 'odor'} onClick={() => setGroup('odor')}>Tín hiệu mùi · 5 cảm biến</button><button aria-pressed={group === 'environment'} onClick={() => setGroup('environment')}>Môi trường · T / RH / P</button></div><SignalWindowPicker seconds={seconds} onChange={setSeconds} /><Feedback error={error} />
    {!device && !error && <p role="status">Đang tải tín hiệu…</p>}
    <div className="channels">{channels?.map(c => <Trace key={c.key} channel={c} offsets={device?.history_offsets_s} seconds={seconds} />)}</div>
    {device?.channels.length === 0 && <Empty title="Chưa có tín hiệu cảm biến">Bắt đầu thu mẫu simulation hoặc nhờ admin mở phiên thiết bị.</Empty>}
    <div className="signal-footer"><span>Chất lượng: <strong>{device?.quality.overall || 'Chưa đủ dữ liệu'}</strong></span><span>Khoảng trống giữ nguyên · Không nội suy</span></div>
  </section>
}

function ReadinessSummary({ device }: { device: ReturnType<typeof useResource<Device>> }) {
  const models = useResource<ModelStatus>('/models/status', 5000)
  const entries = Object.values(models.data || {}), mock = entries.some(m => m.synthetic)
  const ready = entries.filter(m => m.status === 'READY').length
  const ai = !models.data ? 'Đang kiểm tra' : mock ? 'MOCK · Kiểm thử' : ready === 0 ? 'Chưa tích hợp model' : `${ready} tác vụ sẵn sàng`
  return <><Feedback error={device.error || models.error} /><section className="readiness-summary" aria-label="Trạng thái sẵn sàng"><div><Glyph kind="usb" /><span>Trạm đo<strong>{stationText(device.data?.station_status)}</strong></span></div><div><Glyph kind="chip" /><span>AI Engine<strong>{ai}</strong></span></div><Link to="/app/monitor">Xem giám sát</Link></section></>
}

const actions = [
  ['ENROLLMENT', 'fingerprint', 'Đăng ký mẫu mùi', 'Tạo hồ sơ và lưu mẫu tham chiếu.', 'cyan', '/app/enroll'],
  ['IDENTIFICATION', 'scan', 'Nhận diện danh tính', 'Tìm danh tính trong tập tham chiếu — 1:N.', 'violet', '/app/identify'],
  ['COFFEE', 'wave', 'Phát hiện cà phê', 'Kiểm tra dấu hiệu cà phê từ mẫu mùi.', 'amber', '/app/coffee'],
]
export function UserDashboard() {
  const { data, error } = useResource<Dashboard>('/dashboard', 4000)
  const [seconds, setSeconds] = useState<SignalWindow>(120)
  const device = useResource<Device>(signalHistoryPath('/device/status', seconds), 1000)
  return <div className="overview-page"><div className="page-title"><div><h1>Xin chào{data ? ', ' + data.display_name : ''}</h1><p>Chọn chức năng để bắt đầu.</p></div></div><Feedback error={error} /><ReadinessSummary device={device} /><UserStationControls device={device.data} reload={device.reload} /><SensorOverview device={device.data} seconds={seconds} onSeconds={setSeconds} />
    <section className="primary-tasks" aria-label="Chức năng chính"><div className="action-grid">{actions.map(([id, icon, label, description, color, route]) => <Link key={id} to={route} className={`action-card ${color}`}><span className="action-icon"><Glyph kind={icon} /></span><div><h2>{label}</h2><p>{description}</p></div><span className="action-open">Mở chức năng</span></Link>)}</div></section>
    <section className="panel recent-panel"><div className="section-heading"><h2>Hoạt động gần đây</h2><Link to="/app/history">Xem tất cả</Link></div>{data?.recent_measurements.length ? <div className="recent-list">{data.recent_measurements.slice(0, 3).map(m => <article key={m.id}><span className="event-icon"><Glyph kind="wave" /></span><strong>{m.name}</strong><span className="badge">{statusText(m.status)}</span></article>)}</div> : <Empty title="Chưa có lượt đo">Chọn một chức năng để bắt đầu thu mẫu.</Empty>}</section>
  </div>
}

function Metric({ label, value, icon, note }: { label: string; value?: number; icon: string; note?: string }) { return <div className="stat"><div className="stat-heading"><span>{label}</span><Glyph kind={icon} /></div><strong>{value ?? '—'}</strong><small>{note || 'Số liệu từ hệ thống'}</small></div> }

export function AdminDashboardView() {
  const { data, error } = useResource<AdminDashboard & { persons: number }>('/admin/dashboard', 4000)
  const device = useResource<Device>('/device/status', 1500), logs = useResource<AuditLog[]>('/admin/logs', 5000)
  const incidents = logs.data?.filter(l => /FAULT|ERROR|INTERRUPTED/.test(l.action)).slice(0, 3)
  return <div className="overview-page"><div className="page-title"><div><h1>Tổng quan hệ thống</h1><p>Trạng thái vận hành và các khu vực quản trị.</p></div></div><Feedback error={error || device.error || logs.error} />
    <section className="readiness-summary"><div><Glyph kind="usb" /><span>Trạm đo<strong>{stationText(device.data?.station_status)}</strong></span></div><div><Glyph kind="wave" /><span>Pha hiện tại<strong>{device.data?.phase || 'Chưa mở phiên'}</strong></span></div><Link to="/admin/device">Mở trang thiết bị</Link></section>
    <div className="stats"><Metric label="Tài khoản" value={data?.accounts} icon="person" /><Metric label="Hồ sơ danh tính" value={data?.persons} icon="fingerprint" /><Metric label="Mẫu mùi" value={data?.samples} icon="database" /></div>
    <section className="panel quick-config"><h2>Khu vực quản trị</h2><div className="admin-destinations"><Link to="/admin/device"><Glyph kind="settings" />Thiết bị & cấu hình</Link><Link to="/admin/samples"><Glyph kind="database" />Quản lý mẫu mùi</Link><Link to="/admin/users"><Glyph kind="person" />Quản lý tài khoản</Link><Link to="/admin/logs"><Glyph kind="clock" />Nhật ký hệ thống</Link></div></section>
    {incidents?.length ? <section className="panel"><div className="section-heading"><h2>Sự cố cần chú ý</h2><Link to="/admin/logs">Xem nhật ký</Link></div><div className="incident-list">{incidents.map(l => <article key={l.id}><span className="event-icon danger"><Glyph kind="alert" /></span><div><strong>{l.message}</strong><small>{new Date(l.created_at * 1000).toLocaleString('vi-VN')}</small></div></article>)}</div></section> : null}
  </div>
}

export function MonitoringPage() {
  const [tab, setTab] = useState<'signals' | 'ai'>('signals')
  const device = useResource<Device>('/device/status', 1500)
  return <><div className="page-title"><div><h1>Giám sát cảm biến</h1><p>Theo dõi tín hiệu và chất lượng dữ liệu của trạm.</p></div></div><div className="content-tabs" role="group" aria-label="Nội dung giám sát"><button aria-pressed={tab === 'signals'} onClick={() => setTab('signals')}>Cảm biến & tín hiệu</button><button aria-pressed={tab === 'ai'} onClick={() => setTab('ai')}>Trạng thái AI Engine</button></div>{tab === 'signals' ? <><details className="panel sensor-details"><summary>Trạng thái năm cảm biến</summary><SensorHealth device={device.data} /></details><Telemetry /></> : <AIEngine />}</>
}

export function DevicePage() {
  const [params, setParams] = useSearchParams()
  const value = params.get('tab') || 'session'
  const tab = ['session', 'signals', 'timing', 'ai'].includes(value) ? value : 'session'
  function setTab(value: string) { setParams({ tab: value }, { replace: true }) }
  return <><div className="page-title"><div><h1>Thiết bị & tín hiệu</h1><p>Chọn khu vực cần giám sát hoặc cấu hình.</p></div></div><div className="content-tabs" role="group" aria-label="Khu vực thiết bị">{([['session', 'Phiên thiết bị'], ['signals', 'Tín hiệu cảm biến'], ['timing', 'Thời gian đo'], ['ai', 'AI Engine']] as const).map(([id, label]) => <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>)}</div>{tab === 'session' ? <DeviceControls section="session" /> : tab === 'timing' ? <DeviceControls section="timing" /> : tab === 'signals' ? <Telemetry /> : <AIEngine />}</>
}

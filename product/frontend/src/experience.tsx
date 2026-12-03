import { Link } from 'react-router-dom'
import { Empty, Glyph, Trace } from './components'
import { Feedback, statusText, useResource } from './workflows'
import type { AdminDashboard, AuditLog, Dashboard, Device } from './types'

export type ModelInfo = { status: string; model_version?: string | null; synthetic?: boolean }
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
    <div className="model-list">{data && Object.entries(data).filter(([task]) => !compact || task !== 'REFERENCE').map(([task, info]) => <div key={task}><span>{labels[task] || task}</span><span className={`model-state ${info.synthetic ? 'mock' : info.status === 'READY' ? 'ready' : ''}`}>{info.synthetic ? 'MOCK · Kiểm thử' : info.status === 'READY' ? 'Sẵn sàng' : info.status === 'MODEL_NOT_CONFIGURED' ? 'Chưa tích hợp model' : info.status}</span></div>)}</div><p className="panel-foot">Kết quả MOCK chỉ kiểm tra luồng phần mềm.</p></section>
}

export function Telemetry({ compact = false, title = true, device: supplied }: { compact?: boolean; title?: boolean; device?: Device }) {
  const { data, error } = useResource<Device>('/device/status', 1000), device = supplied || data
  return <section className="panel monitoring">{title && <div className="section-heading"><div><span className="eyebrow">LIVE SENSOR MONITORING</span><h2>Tín hiệu cảm biến trực tiếp</h2><p>5 cảm biến · {compact ? '5 tín hiệu mùi' : '8 đại lượng'} · Cập nhật mỗi giây</p></div><span className={`badge ${device?.synthetic ? 'amber' : 'green'}`}>{modeText(device?.mode)}</span></div>}
    <Feedback error={error} />
    {!device && !error && <p role="status">Đang tải tín hiệu…</p>}
    <div className={`channels ${compact ? 'five-channels' : ''}`}>{device?.channels.slice(0, compact ? 5 : 8).map(c => <Trace key={c.key} channel={c} />)}</div>
    {device?.channels.length === 0 && <Empty title="Chưa có tín hiệu cảm biến">Bắt đầu thu mẫu simulation hoặc nhờ admin mở phiên thiết bị.</Empty>}
    <div className="signal-footer"><span>Chất lượng: <strong>{device?.quality.overall || 'Chưa đủ dữ liệu'}</strong></span><span>Khoảng trống giữ nguyên · Không nội suy</span></div>
  </section>
}

const actions = [
  ['ENROLLMENT', 'fingerprint', 'Đăng ký mẫu mùi', 'Tạo hồ sơ và lưu mẫu tham chiếu.', 'cyan', '/app/identity?purpose=ENROLLMENT'],
  ['VERIFICATION', 'shield', 'Xác minh danh tính', 'Đối sánh mẫu với một danh tính — 1:1.', 'indigo', '/app/identity?purpose=VERIFICATION'],
  ['IDENTIFICATION', 'scan', 'Nhận diện danh tính', 'Tìm danh tính trong tập tham chiếu — 1:N.', 'violet', '/app/identity?purpose=IDENTIFICATION'],
  ['COFFEE', 'wave', 'Phát hiện cà phê', 'Kiểm tra dấu hiệu cà phê từ mẫu mùi.', 'amber', '/app/coffee'],
]
export function UserDashboard() {
  const { data, error } = useResource<Dashboard>('/dashboard', 4000), device = useResource<Device>('/device/status', 1500)
  return <><div className="page-title"><div><span className="eyebrow">ROBONOSE / USER CONSOLE</span><h1>Xin chào{data ? ', ' + data.display_name : ''}</h1><p>Thu tín hiệu. Phân tích mùi. Đối sánh danh tính.</p></div><span className="date-label">AI + IoT / Electronic Nose</span></div><Feedback error={error || device.error} />
    <section className="hero"><div className="hero-copy"><span className="hero-kicker"><Glyph kind="chip" /> AI-POWERED ELECTRONIC NOSE SYSTEM</span><h2>Nhận diện mùi<br /><em>bằng trí tuệ nhân tạo.</em></h2><p>Kết nối mảng cảm biến với hệ thống thu mẫu, xác minh danh tính và phát hiện mùi cà phê.</p><div className="button-row"><Link className="button primary" to="/app/identity?purpose=ENROLLMENT"><Glyph kind="play" />Bắt đầu thu mẫu</Link><Link className="button subtle" to="/app/history">Thư viện mẫu</Link></div><span className="hero-note">AI thật hoạt động khi model tương ứng đã được tích hợp.</span></div><ScentFingerprint /></section>
    <div className="section-heading dashboard-section"><div><h2>Chức năng chính</h2><p>Thu mẫu mới hoặc sử dụng lại mẫu đã lưu.</p></div><span className="mono">IDENTITY / ODOR ANALYSIS</span></div>
    <div className="action-grid">{actions.map(([id, icon, label, description, color, route]) => <Link key={id} to={route} className={`action-card ${color}`}><span className="action-icon"><Glyph kind={icon} /></span><h3>{label}</h3><p>{description}</p><span className="action-open">Mở chức năng</span></Link>)}</div>
    <div className="system-grid"><section className="panel station-panel"><div className="section-heading"><div className="heading-icon"><Glyph kind="usb" /><h2>Trạm RoboNose</h2></div><span className={`badge ${device.data?.station_status === 'READY' ? 'green' : 'amber'}`}>{stationText(device.data?.station_status)}</span></div><SensorHealth device={device.data} /><p className="panel-foot">Trạng thái cảm biến phản ánh dữ liệu mới nhất từ API, không thay cho kiểm tra phần cứng.</p></section><AIEngine compact /></div>
    <div className="stats compact-stats"><Metric label="Mẫu đã lưu" value={data?.samples} icon="database" /><Metric label="Mẫu tham chiếu" value={data?.reference_samples} icon="fingerprint" /><Metric label="Lượt đo" value={data?.measurements} icon="wave" /><Metric label="Cảm biến" value={5} icon="chip" note="Cấu hình trạm · 4 analog + BME688" /></div>
    <Telemetry compact /><section className="panel"><div className="section-heading"><h2>Hoạt động gần đây</h2><Link to="/app/history">Xem lịch sử</Link></div>{data?.recent_measurements.length ? <div className="recent-list">{data.recent_measurements.map(m => <article key={m.id}><span className="event-icon"><Glyph kind="wave" /></span><strong>{m.name}</strong><span className="badge">{statusText(m.status)}</span></article>)}</div> : <Empty title="Chưa có lượt đo">Chọn một chức năng để bắt đầu thu mẫu.</Empty>}</section></>
}

function Metric({ label, value, icon, note }: { label: string; value?: number; icon: string; note?: string }) { return <div className="stat"><div className="stat-heading"><span>{label}</span><Glyph kind={icon} /></div><strong>{value ?? '—'}</strong><small>{note || 'Số liệu từ hệ thống'}</small></div> }

export function AdminDashboardView() {
  const { data, error } = useResource<AdminDashboard & { persons: number }>('/admin/dashboard', 4000)
  const people = useResource<unknown[]>('/persons'), measurements = useResource<unknown[]>('/measurements', 4000), device = useResource<Device>('/device/status', 1000), logs = useResource<AuditLog[]>('/admin/logs', 5000)
  return <><div className="page-title"><div><span className="eyebrow">OPERATIONS / CONTROL CENTER</span><h1>Tổng quan hệ thống</h1><p>Giám sát thiết bị, luồng tín hiệu và AI Engine tại một trạm đo.</p></div><Link className="button primary" to="/admin/device"><Glyph kind="settings" />Điều khiển & cấu hình</Link></div><Feedback error={error || device.error || people.error || measurements.error} />
    <div className="stats"><Metric label="Tài khoản" value={data?.accounts} icon="person" /><Metric label="Hồ sơ danh tính" value={data?.persons ?? people.data?.length} icon="fingerprint" /><Metric label="Mẫu mùi" value={data?.samples} icon="database" /><Metric label="Lượt đo gần nhất" value={measurements.data?.length} icon="wave" note="Tối đa 100 lượt theo API hiện tại" /></div>
    <section className="panel operational-panel"><div className="section-heading"><div className="heading-icon"><Glyph kind="usb" /><h2>Trạng thái vận hành</h2></div><span className="badge">{stationText(device.data?.station_status)}</span></div><div className="operation-grid"><Readout label="Serial connection" value={device.data?.mode === 'HARDWARE' ? device.data.hardware_connected ? 'Đã kết nối' : 'Chưa kết nối' : 'Không dùng COM thật'} /><Readout label="Chế độ dữ liệu" value={modeText(device.data?.mode)} /><Readout label="Bơm / PWM" value={(device.data?.pump_pwm_pct ?? 0) + '%'} /><Readout label="Van được lệnh" value={device.data?.valve_energized ? 'ON/B · Lấy mẫu' : 'OFF/A · Khí lọc'} /><Readout label="Pha hiện tại" value={device.data?.phase || 'Chưa mở phiên'} /><Readout label="Warm-up / Heartbeat" value={device.data?.heartbeat_healthy ? 'Theo dõi · heartbeat OK' : device.data?.station_status === 'OFFLINE' ? 'Chưa mở phiên' : 'Xem trạng thái thiết bị'} /></div><SensorHealth device={device.data} /></section>
    <div className="admin-live-grid"><Telemetry /><div><AIEngine /><section className="panel"><div className="section-heading"><h2>Nhật ký vận hành</h2><Link to="/admin/logs">Xem tất cả</Link></div><Feedback error={logs.error} /><div className="incident-list">{logs.data?.slice(0, 4).map(l => <article key={l.id}><span className={`event-icon ${l.action.includes('FAULT') ? 'danger' : ''}`}><Glyph kind={l.action.includes('FAULT') ? 'alert' : 'clock'} /></span><div><strong>{l.message}</strong><small>{new Date(l.created_at * 1000).toLocaleString('vi-VN')}</small></div></article>)}</div></section><section className="panel quick-config"><h2>Quản trị hệ thống</h2><Link to="/admin/device"><Glyph kind="settings" />Timing & phiên thiết bị</Link><Link to="/admin/backups"><Glyph kind="database" />Sao lưu & khôi phục</Link><Link to="/admin/users"><Glyph kind="person" />Tài khoản & quyền truy cập</Link></section></div></div></>
}
function Readout({ label, value }: { label: string; value: string }) { return <div><span>{label}</span><strong>{value}</strong></div> }

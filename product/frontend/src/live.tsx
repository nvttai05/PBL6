import { useState } from 'react'
import { api } from './api'
import { Glyph, Trace } from './components'
import type { Channel, Device } from './types'
import { SignalWindowPicker, type SignalWindow } from './signal-window'

const colors = ['#0E7490', '#4F46E5', '#7E22CE', '#B45309', '#047857']
const specs = [
  ['tgs2602', 'TGS2602', 'A0', 'V'], ['mq3_1', 'MQ3 #1', 'A1', 'V'],
  ['mq135_2', 'MQ135 #2', 'A2', 'V'], ['mq3_2', 'MQ3 #2', 'A3', 'V'],
  ['gas', 'BME688 · Gas', 'BME', 'kΩ'], ['temperature', 'Nhiệt độ', 'BME', '°C'],
  ['humidity', 'Độ ẩm', 'BME', '%RH'], ['pressure', 'Áp suất', 'BME', 'hPa'],
]
function channelsOf(device: Device | null | undefined) {
  return specs.map(([key, label, source, unit], i) => device?.channels.find(c => c.key === key) ||
    { key, label, source, unit, color: colors[i % colors.length], value: null, values: [] } as Channel)
}
const qualityText = (value?: string) => ({ STABLE: 'Ổn định', WARN: 'Cần theo dõi', INSUFFICIENT: 'Thiếu dữ liệu', WARMING_UP: 'Đang tích lũy dữ liệu', UNCONFIGURED: 'Chưa có tiêu chí đánh giá' }[value || ''] || value || 'Chưa đủ dữ liệu')

export function UserStationControls({ device, reload }: { device: Device | null; reload: () => void }) {
  const [busy, setBusy] = useState(false), [error, setError] = useState(''), [message, setMessage] = useState('')
  async function action(value: 'open' | 'close') {
    setBusy(true); setError(''); setMessage('')
    try {
      await api('/device/actions', 'POST', { action: value })
      setMessage(value === 'open' ? 'Đã mở phiên thu mùi.' : 'Đã kết thúc phiên. Kiểm tra xác nhận OFF của thiết bị.')
      reload()
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return <section className="panel user-station" aria-label="Điều khiển hệ thống thu mùi"><div className="user-station-heading"><div><h2>Hệ thống thu mùi</h2><p>{device?.station_status === 'OFFLINE' ? 'Bật hệ thống để theo dõi tín hiệu và chuẩn bị thu mẫu.' : device?.capturing ? 'Đang thu mẫu. Tắt hệ thống sẽ kết thúc phiên và giữ raw của lượt dở.' : 'Phiên thu đang mở. Có thể theo dõi tín hiệu trước khi bắt đầu lượt đo.'}</p></div><div className="button-row"><button className="button primary" disabled={busy || !device || !(device.session_controls?.open ?? device.station_status === 'OFFLINE')} onClick={() => action('open')}><Glyph kind="play" />{busy ? 'Đang xử lý…' : 'Bật hệ thống thu mùi'}</button><button className="button danger" disabled={busy || !device?.session_controls?.close} onClick={() => action('close')}><Glyph kind="logout" />Tắt hệ thống thu mùi</button></div></div>{error && <p className="error" role="alert">{error}</p>}{message && <p className="notice" role="status">{message}</p>}<p className="panel-foot">Hardware: bật phiên sẽ tự chạy bơm 80% sau preflight; tắt phiên gửi OFF. Đây là bật/tắt toàn phiên, khác với Hủy lượt.</p>{device && !device.session_controls?.close && device.capturing && <p className="muted">Không thể tắt khi tài khoản khác đang đo hoặc phiên đang chuyển trạng thái.</p>}</section>
}

type WindowProps = { seconds?: SignalWindow; onSeconds?: (seconds: SignalWindow) => void }

export function SensorOverview({ device, seconds = 60, onSeconds }: { device: Device | null } & WindowProps) {
  const channels = channelsOf(device).slice(0, 5)
  return <section className="panel sensor-overview" aria-label="Tổng quan tín hiệu năm cảm biến">
    <div className="section-heading"><div><h2>Tín hiệu 5 cảm biến</h2><p>Mỗi cảm biến có thang dọc riêng. Xem Min–max để so biên độ.</p></div>
      {onSeconds && <SignalWindowPicker seconds={seconds} onChange={onSeconds} />}</div>
    <div className="channels">{channels.map(channel => <Trace key={channel.key} channel={channel} offsets={device?.history_offsets_s} seconds={seconds} />)}</div>
    {!channels.some(channel => channel.values.some(value => value !== null)) && <p>Chưa có tín hiệu · Bật hệ thống để theo dõi</p>}
  </section>
}

export function DetailedSignals({ device, error, seconds = 60, onSeconds }: { device: Device | null | undefined; error?: string } & WindowProps) {
  const channels = channelsOf(device)
  const keys: Record<string, string> = { tgs2602: 'tgs2602_voltage_v', mq3_1: 'mq3_1_voltage_v', mq135_2: 'mq135_2_voltage_v', mq3_2: 'mq3_2_voltage_v', gas: 'gas_resistance_ohm', temperature: 'temperature_c', humidity: 'humidity_pct', pressure: 'pressure_hpa' }
  return <section className="panel detailed-signals" aria-label="Tám tín hiệu thu mùi"><div className="section-heading"><div><h2>Độ ổn định tín hiệu · 8 biểu đồ</h2><p>5 tín hiệu mùi và nhiệt độ, độ ẩm, áp suất</p></div>{onSeconds && <SignalWindowPicker seconds={seconds} onChange={onSeconds} />}</div>{error && <p className="error" role="alert">{error}</p>}<p className="signal-quality-summary">Chất lượng chung: <strong>{qualityText(device?.quality.overall) || 'Chưa đủ dữ liệu'}</strong>. Xem khoảng min–max bên dưới từng biểu đồ.</p><div className="channels registration-channels">{channels.map(c => <div key={c.key} className="signal-detail"><Trace channel={c} offsets={device?.history_offsets_s} seconds={seconds} /><p className="signal-quality">Đánh giá: {qualityText(device?.quality.signals?.[keys[c.key]]?.status) || 'Chưa đủ dữ liệu'}</p></div>)}</div><p className="panel-foot">Cảnh báo chất lượng mang tính tham khảo, không tự kéo dài lượt đo. Không nội suy hoặc thay giá trị thiếu bằng 0.</p></section>
}

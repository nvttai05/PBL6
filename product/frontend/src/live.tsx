import { useEffect, useRef, useState } from 'react'
import { api } from './api'
import { Glyph, Trace } from './components'
import type { Channel, Device } from './types'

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
function domain(values: number[], minimumSpan: number) {
  if (!values.length) return [0, minimumSpan]
  const min = Math.min(...values), max = Math.max(...values), span = Math.max(max - min, minimumSpan)
  return [(min + max) / 2 - span * .6, (min + max) / 2 + span * .6]
}
const finite = (v: number | null): v is number => v !== null && Number.isFinite(v)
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

export function SensorOverview({ device }: { device: Device | null }) {
  const plot = useRef<SVGSVGElement>(null), [width, setWidth] = useState(900)
  useEffect(() => {
    const node = plot.current
    if (!node || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() => setWidth(Math.max(320, Math.round(node.clientWidth))))
    observer.observe(node)
    return () => observer.disconnect()
  }, [])
  const channels = channelsOf(device).slice(0, 5)
  const voltages = channels.slice(0, 4).flatMap(c => c.values.filter(finite))
  const gas = channels[4].values.filter(finite)
  const left = domain(voltages, .02), right = domain(gas, 1)
  const count = Math.max(2, ...channels.map(c => c.values.length))
  const hasData = channels.some(c => c.values.some(finite))
  const paths = channels.map((c, index) => {
    const [lo, hi] = index === 4 ? right : left
    let gap = true
    return c.values.map((v, i) => {
      if (!finite(v)) { gap = true; return '' }
      const command = gap ? 'M' : 'L'; gap = false
      return `${command}${60 + (count - c.values.length + i) * (width - 120) / (count - 1)},${210 - (v - lo) / (hi - lo) * 180}`
    }).join(' ')
  })
  return <section className="panel sensor-overview" aria-label="Tổng quan tín hiệu năm cảm biến"><div className="section-heading"><div><h2>Tín hiệu 5 cảm biến</h2><p>60 điểm gần nhất · Trục trái: điện áp V · Trục phải: BME gas kΩ</p></div><span className="badge">{device?.mode || 'Đang kết nối'}</span></div><svg ref={plot} viewBox={`0 0 ${width} 250`} className="overview-trace" role="img" aria-label="Biểu đồ chung 5 cảm biến: 4 đường điện áp và 1 đường BME gas"><title>Hai trục Y theo đơn vị thật; không chuẩn hóa tín hiệu</title>{[0, .5, 1].map(t => <g key={t}><path d={`M60 ${210 - t * 180}H${width - 60}`} className="chart-grid" strokeDasharray="4 4" /><text x="50" y={214 - t * 180} textAnchor="end">{voltages.length ? (left[0] + t * (left[1] - left[0])).toFixed(2) : '—'}</text><text x={width - 50} y={214 - t * 180}>{gas.length ? (right[0] + t * (right[1] - right[0])).toFixed(1) : '—'}</text></g>)}<text x="60" y="17">V</text><text x={width - 60} y="17" textAnchor="end">kΩ</text>{paths.map((d, i) => <path key={channels[i].key} data-sensor={channels[i].key} d={d} fill="none" stroke={colors[i]} strokeWidth="2" vectorEffect="non-scaling-stroke" />)}<text x="60" y="240">Đầu cửa sổ</text><text x={width - 60} y="240" textAnchor="end">Hiện tại</text>{!hasData && <text x={width / 2} y="120" textAnchor="middle">Chưa có tín hiệu · Bật hệ thống để theo dõi</text>}</svg><ul className="sensor-legend" aria-label="Giá trị năm cảm biến">{channels.map((c, i) => <li key={c.key}><span className="legend-swatch" style={{ backgroundColor: colors[i] }} /><span>{c.label}<strong>{c.value !== null && Number.isFinite(c.value) ? c.value.toLocaleString('vi-VN', { maximumFractionDigits: 3 }) : '—'} {c.unit}</strong></span></li>)}</ul><p className="panel-foot">Hai trục có thang đo khác nhau. Khoảng thiếu giữ trống; xem từng tín hiệu ở trang đăng ký để đánh giá ổn định.</p></section>
}

export function DetailedSignals({ device, error }: { device: Device | null | undefined; error?: string }) {
  const channels = channelsOf(device)
  const keys: Record<string, string> = { tgs2602: 'tgs2602_voltage_v', mq3_1: 'mq3_1_voltage_v', mq135_2: 'mq135_2_voltage_v', mq3_2: 'mq3_2_voltage_v', gas: 'gas_resistance_ohm', temperature: 'temperature_c', humidity: 'humidity_pct', pressure: 'pressure_hpa' }
  return <section className="panel detailed-signals" aria-label="Tám tín hiệu đăng ký mùi"><div className="section-heading"><div><h2>Độ ổn định tín hiệu · 8 biểu đồ</h2><p>5 tín hiệu mùi và nhiệt độ, độ ẩm, áp suất · 60 điểm gần nhất</p></div><span className="badge">{device?.mode || 'Đang kết nối'}</span></div>{error && <p className="error" role="alert">{error}</p>}<p className="signal-quality-summary">Chất lượng chung: <strong>{qualityText(device?.quality.overall) || 'Chưa đủ dữ liệu'}</strong>. Mỗi biểu đồ tự co giãn trục Y; đối chiếu khoảng min–max và đơn vị, không chỉ nhìn độ cao đường vẽ.</p><div className="channels registration-channels">{channels.map(c => <div key={c.key} className="signal-detail"><Trace channel={c} /><p className="signal-quality">Đánh giá: {qualityText(device?.quality.signals?.[keys[c.key]]?.status) || 'Chưa đủ dữ liệu'}</p></div>)}</div><p className="panel-foot">Cảnh báo chất lượng mang tính tham khảo, không tự kéo dài lượt đo. Không nội suy hoặc thay giá trị thiếu bằng 0.</p></section>
}

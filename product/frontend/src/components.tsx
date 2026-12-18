import { signalDomain, signalPath, type SignalWindow } from './signal-window'
import type { Channel } from './types'

export function Mark({ small = false }: { small?: boolean }) {
  return <span className={`brand-mark ${small ? 'small' : ''}`} aria-hidden="true"><svg viewBox="0 0 32 32" fill="none"><path d="M6 23V14a10 10 0 0 1 20 0v9M11 22v-9a5 5 0 0 1 10 0v9M16 9v17" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /><circle cx="6" cy="26" r="1.5" fill="currentColor" /><circle cx="26" cy="26" r="1.5" fill="currentColor" /></svg></span>
}

export function Glyph({ kind }: { kind: string }) {
  const paths: Record<string, string> = {
    grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
    person: 'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M4 21v-2a8 8 0 0 1 16 0v2',
    wave: 'M2 12h3l3-8 4 16 4-12 3 4h3',
    coffee: 'M4 8h12v7a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5z M16 9h2a3 3 0 0 1 0 6h-2 M7 3v2 M12 3v2',
    clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M12 7v5l3 2',
    shield: 'M12 2l8 4v6c0 5-8 10-8 10S4 17 4 12V6z M8 12l3 3 5-6',
    logout: 'M9 3H4v18h5 M12 12h9 M17 8l4 4-4 4',
    fingerprint: 'M4 12a8 8 0 0 1 16 0 M7 14v-2a5 5 0 0 1 10 0v4 M10 18v-6a2 2 0 0 1 4 0v7 M4 16v3 M7 18v3 M17 20v1 M20 16v3',
    chip: 'M7 7h10v10H7z M10 10h4v4h-4z M9 3v4 M15 3v4 M9 17v4 M15 17v4 M3 9h4 M3 15h4 M17 9h4 M17 15h4',
    scan: 'M3 8V3h5 M16 3h5v5 M21 16v5h-5 M8 21H3v-5 M7 12h10 M12 7v10',
    database: 'M20 6c0 2-4 3-8 3S4 8 4 6s4-3 8-3 8 1 8 3 M4 6v12c0 2 4 3 8 3s8-1 8-3V6 M4 12c0 2 4 3 8 3s8-1 8-3',
    settings: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M9 3h6l1 3 3 1 2 5-2 5-3 1-1 3H9l-1-3-3-1-2-5 2-5 3-1z',
    play: 'M8 4l12 8-12 8z',
    menu: 'M4 6h16 M4 12h16 M4 18h16',
    close: 'M6 6l12 12 M6 18L18 6',
    check: 'M5 12l4 4L19 6',
    alert: 'M12 3l10 18H2z M12 9v5 M12 17v1',
    usb: 'M12 21V3 M9 6l3-3 3 3 M12 15l6-4V7 M12 18l-6-4v-4 M16 5h4v3h-4 M4 9a2 2 0 1 0 4 0 2 2 0 0 0-4 0',
    help: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M9 9a3 3 0 0 1 6 0c0 2-3 2-3 5 M12 17v1',
  }
  return <svg aria-hidden="true" className="glyph" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={paths[kind] || paths.wave} /></svg>
}

export function Trace({ channel, offsets, seconds = 120 }: { channel: Channel; offsets?: number[]; seconds?: SignalWindow }) {
  const color = ({ A0: '#0E7490', A1: '#4F46E5', A2: '#7E22CE', A3: '#B45309', BME: '#0369A1' } as Record<string, string>)[channel.source] || '#0E7490'
  const valid = channel.values.filter((v): v is number => v !== null && Number.isFinite(v))
  const lo = valid.length ? Math.min(...valid) : 0, hi = valid.length ? Math.max(...valid) : 0
  const minimumSpans: Record<string, number> = { V: .15, 'kΩ': 8, '°C': 2, '%RH': 5, hPa: 3 }
  const [bottom, top] = signalDomain(valid, minimumSpans[channel.unit] || .1)
  const points = signalPath(channel.values, offsets, seconds, 0, 280, value=>102 - (value - bottom) / (top - bottom) * 83)
  return <article className="channel-card">
    <div className="channel-head"><span>{channel.label}</span><span className="source">{channel.source}</span></div>
    <div className="reading" style={{ color }}>{channel.value?.toLocaleString('vi-VN', { maximumFractionDigits: channel.unit === 'V' ? 3 : 1 }) ?? '—'}<span>{channel.unit}</span></div>
    <svg className="trace" viewBox="0 0 280 120" preserveAspectRatio="none" role="img" aria-label={`Biểu đồ ${channel.label}`}><path d="M0 20H280 M0 60H280 M0 100H280" className="chart-grid" strokeDasharray="3 4" /><path d={points} fill="none" stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" /></svg>
    <div className="trace-caption"><span>{seconds} giây trước</span><span>Mẫu mới nhất</span></div>
    <div className="signal-range">Min–max: {valid.length ? `${lo.toLocaleString('vi-VN', { maximumFractionDigits: 4 })} – ${hi.toLocaleString('vi-VN', { maximumFractionDigits: 4 })} ${channel.unit}` : 'Chưa đủ dữ liệu'}</div>
  </article>
}

export function Empty({ title, children }: { title: string; children: React.ReactNode }) {
  return <div className="empty"><Glyph kind="wave" /><h3>{title}</h3><p>{children}</p></div>
}

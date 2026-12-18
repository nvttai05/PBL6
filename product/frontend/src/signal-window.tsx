export type SignalWindow = 120 | 600

export function signalHistoryPath(path: string, seconds: SignalWindow) {
  return seconds === 120 ? path : path + '?history_seconds=' + seconds
}

export function SignalWindowPicker({ seconds, onChange }: { seconds: SignalWindow; onChange: (seconds: SignalWindow) => void }) {
  return <label className="signal-window">Khoảng thời gian<select value={seconds}
    onChange={e=>onChange(e.target.value === '600' ? 600 : 120)}>
    <option value={120}>120 giây</option><option value={600}>600 giây</option>
  </select></label>
}

export function signalPath(values: (number | null)[], offsets: number[] | undefined, seconds: SignalWindow,
                           start: number, width: number, y: (value: number) => number) {
  const times = offsets?.length === values.length ? offsets : undefined
  let previous: number | undefined
  return values.map((value, index) => {
    const elapsed = times ? times[index] : index - values.length + 1
    if (elapsed < -seconds || value === null || !Number.isFinite(value)) {
      previous = undefined
      return ''
    }
    const command = previous === undefined || elapsed - previous > 3 ? 'M' : 'L'
    previous = elapsed
    const x = start + (1 + elapsed / seconds) * width
    return command + x.toFixed(2) + ',' + y(value).toFixed(2)
  }).join(' ')
}

export function signalDomain(values: number[], minimumSpan: number): [number, number] {
  if (!values.length) return [0, minimumSpan]
  const min = Math.min(...values), max = Math.max(...values), span = Math.max(max - min, minimumSpan)
  const center = (min + max) / 2
  return [center - span * .6, center + span * .6]
}

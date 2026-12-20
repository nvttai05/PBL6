export type SignalWindow = 60 | 600

export function signalHistoryPath(path: string, seconds: SignalWindow) {
  return seconds === 60 ? path : path + '?history_seconds=' + seconds
}

export function SignalWindowPicker({ seconds, onChange }: { seconds: SignalWindow; onChange: (seconds: SignalWindow) => void }) {
  return <label className="signal-window">Khoảng thời gian<select value={seconds}
    onChange={e=>onChange(e.target.value === '600' ? 600 : 60)}>
    <option value={60}>60 giây</option><option value={600}>600 giây</option>
  </select></label>
}

export function signalPath(values: (number | null)[], offsets: number[] | undefined, seconds: SignalWindow,
                           start: number, width: number, y: (value: number) => number) {
  const times = offsets?.length === values.length ? offsets : undefined
  let previous: number | undefined
  return values.map((value, index) => {
    const elapsed = times ? times[index] : index - values.length + 1
    if (!Number.isFinite(elapsed) || elapsed < -seconds || elapsed > 0 || value === null || !Number.isFinite(value)) {
      previous = undefined
      return ''
    }
    const command = previous === undefined || elapsed <= previous || elapsed - previous > 1.5 ? 'M' : 'L'
    previous = elapsed
    const x = start + (1 + elapsed / seconds) * width
    return command + x.toFixed(2) + ',' + y(value).toFixed(2)
  }).join(' ')
}

export function visibleSignalValues(values: (number | null)[], offsets: number[] | undefined, seconds: SignalWindow) {
  const times = offsets?.length === values.length ? offsets : undefined
  return values.filter((value, index): value is number => {
    const elapsed = times ? times[index] : index - values.length + 1
    return elapsed >= -seconds && elapsed <= 0 && value !== null && Number.isFinite(value)
  })
}

export function signalDomain(values: number[], flatSpan: number): [number, number] {
  if (!values.length) return [0, flatSpan]
  const min = Math.min(...values), max = Math.max(...values), span = max > min ? max - min : flatSpan
  const center = (min + max) / 2
  return [center - span * .6, center + span * .6]
}

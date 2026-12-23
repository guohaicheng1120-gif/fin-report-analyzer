export function fmtAmount(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const abs = Math.abs(v)
  if (abs >= 1e8) return `${(v / 1e8).toFixed(2)} 亿元`
  if (abs >= 1e4) return `${(v / 1e4).toFixed(2)} 万元`
  return `${Number(v).toFixed(2)} 元`
}

export function fmtNum(v, unit = '') {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return `${Number(v).toFixed(2)}${unit}`
}

export function fmtYoY(cur, prev) {
  if (cur == null || prev == null || prev === 0) return '—'
  const pct = ((cur - prev) / Math.abs(prev)) * 100
  const sign = pct > 0 ? '+' : ''
  return `${sign}${pct.toFixed(2)}%`
}

export function fmtFileSize(bytes) {
  if (!bytes) return '0 B'
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(2)} MB`
  return `${(bytes / 1024).toFixed(1)} KB`
}

export function fmtTime(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('zh-CN', { hour12: false })
}

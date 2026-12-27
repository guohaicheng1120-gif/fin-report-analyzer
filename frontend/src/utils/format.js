const CURRENCY_UNITS = {
  CNY: ['亿元', '万元', '元'],
  USD: ['亿美元', '万美元', '美元'],
  HKD: ['亿港元', '万港元', '港元'],
  EUR: ['亿欧元', '万欧元', '欧元'],
  TWD: ['亿新台币', '万新台币', '新台币'],
  JPY: ['亿日元', '万日元', '日元'],
  GBP: ['亿英镑', '万英镑', '英镑'],
  DKK: ['亿丹麦克朗', '万丹麦克朗', '丹麦克朗'],
}

function _currencyTuple(currency = 'CNY') {
  const code = String(currency || 'CNY').trim().toUpperCase()
  return CURRENCY_UNITS[code] || [`亿 ${code}`, `万 ${code}`, code]
}

export function currencyYiUnit(currency = 'CNY') {
  return _currencyTuple(currency)[0]
}

export function currencyBaseUnit(currency = 'CNY') {
  return _currencyTuple(currency)[2]
}

export function fmtAmount(v, currency = 'CNY') {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const [uYi, uWan, uBase] = _currencyTuple(currency)
  const abs = Math.abs(v)
  if (abs >= 1e8) return `${(v / 1e8).toFixed(2)} ${uYi}`
  if (abs >= 1e4) return `${(v / 1e4).toFixed(2)} ${uWan}`
  return `${Number(v).toFixed(2)} ${uBase}`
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

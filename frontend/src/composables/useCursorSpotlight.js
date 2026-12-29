/**
 * 全局柔光跟随与卡片边缘光晕（GPU 合成层，零全页重绘）
 * 单一 passive pointermove + rAF 节流，触屏设备与“减少动态效果”下自动跳过。
 */

const CARD_SELECTOR = '.card, .kpi-card, .decision-card, .hp-card, .persona-item-card, .pv-award-box'

export function startCursorSpotlight() {
  if (typeof window === 'undefined' || !window.matchMedia) return () => {}
  const enabled =
    window.matchMedia('(hover: hover) and (pointer: fine)').matches &&
    !window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (!enabled) return () => {}

  const aura = document.createElement('div')
  aura.className = 'cursor-aura-layer'
  aura.setAttribute('aria-hidden', 'true')
  document.body.appendChild(aura)

  let rafId = 0
  let px = -999
  let py = -999
  let activeCard = null

  const clearCard = () => {
    if (activeCard) {
      activeCard.classList.remove('spot-lit')
      activeCard = null
    }
  }

  const tick = () => {
    rafId = 0
    aura.style.transform = `translate3d(${(px - 260).toFixed(1)}px, ${(py - 260).toFixed(1)}px, 0)`
    aura.style.opacity = '1'

    const el = document.elementFromPoint(px, py)
    const card = el && el.closest ? el.closest(CARD_SELECTOR) : null
    if (card !== activeCard) {
      clearCard()
      activeCard = card
      if (activeCard) activeCard.classList.add('spot-lit')
    }
    if (activeCard) {
      const rect = activeCard.getBoundingClientRect()
      activeCard.style.setProperty('--mx', `${(px - rect.left).toFixed(1)}px`)
      activeCard.style.setProperty('--my', `${(py - rect.top).toFixed(1)}px`)
    }
  }

  const onMove = (e) => {
    px = e.clientX
    py = e.clientY
    if (!rafId) rafId = window.requestAnimationFrame(tick)
  }

  const onLeave = () => {
    if (rafId) {
      window.cancelAnimationFrame(rafId)
      rafId = 0
    }
    aura.style.opacity = '0'
    clearCard()
  }

  window.addEventListener('pointermove', onMove, { passive: true })
  document.addEventListener('pointerleave', onLeave, { passive: true })
  window.addEventListener('blur', onLeave, { passive: true })

  return () => {
    if (rafId) window.cancelAnimationFrame(rafId)
    window.removeEventListener('pointermove', onMove)
    document.removeEventListener('pointerleave', onLeave)
    window.removeEventListener('blur', onLeave)
    clearCard()
    aura.remove()
  }
}

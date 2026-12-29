/**
 * 克制的桌面端鼠标微交互指令集（v-tilt 3D 柔光微倾 / v-magnet 磁吸微引与点击涟漪）
 * 仅在桌面精细指针设备且未开启“减少动态效果”时生效，移动端 0 开销、无残留悬停态。
 */

function canUseFinePointerMotion() {
  if (typeof window === 'undefined' || !window.matchMedia) return false
  return (
    window.matchMedia('(hover: hover) and (pointer: fine)').matches &&
    !window.matchMedia('(prefers-reduced-motion: reduce)').matches
  )
}

export const vTilt = {
  mounted(el, binding) {
    if (!canUseFinePointerMotion()) return
    const opts = typeof binding.value === 'object' && binding.value ? binding.value : {}
    const maxDeg = Number(opts.max ?? 4.2)
    const liftPx = Number(opts.lift ?? 2)
    const perspective = Number(opts.perspective ?? 920)
    const glare = opts.glare !== false

    el.classList.add('fx-tilt-card')
    let rafId = 0
    let lastX = 0
    let lastY = 0

    const apply = () => {
      rafId = 0
      const rect = el.getBoundingClientRect()
      if (!rect.width || !rect.height) return
      const px = Math.max(0, Math.min(1, (lastX - rect.left) / rect.width))
      const py = Math.max(0, Math.min(1, (lastY - rect.top) / rect.height))
      const rotY = (px - 0.5) * 2 * maxDeg
      const rotX = (0.5 - py) * 2 * maxDeg
      el.style.transform = `perspective(${perspective}px) rotateX(${rotX.toFixed(2)}deg) rotateY(${rotY.toFixed(2)}deg) translateY(-${liftPx}px)`
      if (glare) {
        el.style.setProperty('--gx', `${(px * 100).toFixed(1)}%`)
        el.style.setProperty('--gy', `${(py * 100).toFixed(1)}%`)
        el.style.setProperty('--glare-o', '1')
      }
    }

    const onEnter = () => {
      el.style.willChange = 'transform'
      el.style.transition = 'transform 0.14s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.25s cubic-bezier(0.22, 1, 0.36, 1), border-color 0.25s ease'
    }

    const onMove = (e) => {
      lastX = e.clientX
      lastY = e.clientY
      if (!rafId) rafId = window.requestAnimationFrame(apply)
    }

    const onLeave = () => {
      if (rafId) {
        window.cancelAnimationFrame(rafId)
        rafId = 0
      }
      el.style.transition = 'transform 0.48s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.32s ease, border-color 0.32s ease'
      el.style.transform = ''
      el.style.setProperty('--glare-o', '0')
      el.style.willChange = 'auto'
    }

    el.addEventListener('pointerenter', onEnter, { passive: true })
    el.addEventListener('pointermove', onMove, { passive: true })
    el.addEventListener('pointerleave', onLeave, { passive: true })

    el._tiltCleanup = () => {
      if (rafId) window.cancelAnimationFrame(rafId)
      el.removeEventListener('pointerenter', onEnter)
      el.removeEventListener('pointermove', onMove)
      el.removeEventListener('pointerleave', onLeave)
    }
  },
  unmounted(el) {
    if (el._tiltCleanup) {
      el._tiltCleanup()
      delete el._tiltCleanup
    }
  },
}

export const vMagnet = {
  mounted(el, binding) {
    if (!canUseFinePointerMotion()) return
    const opts = typeof binding.value === 'object' && binding.value ? binding.value : {}
    const strength = Number(opts.strength ?? 0.16)
    const maxShift = Number(opts.max ?? 5)
    const ripple = opts.ripple !== false

    el.classList.add('fx-magnet')
    let rafId = 0
    let targetX = 0
    let targetY = 0

    const apply = () => {
      rafId = 0
      el.style.transform = `translate3d(${targetX.toFixed(2)}px, ${targetY.toFixed(2)}px, 0)`
    }

    const onMove = (e) => {
      if (el.disabled) return
      const rect = el.getBoundingClientRect()
      const dx = (e.clientX - (rect.left + rect.width / 2)) * strength
      const dy = (e.clientY - (rect.top + rect.height / 2)) * strength
      targetX = Math.max(-maxShift, Math.min(maxShift, dx))
      targetY = Math.max(-maxShift, Math.min(maxShift, dy))
      el.style.transition = 'transform 0.14s cubic-bezier(0.22, 1, 0.36, 1)'
      if (!rafId) rafId = window.requestAnimationFrame(apply)
    }

    const onLeave = () => {
      if (rafId) {
        window.cancelAnimationFrame(rafId)
        rafId = 0
      }
      el.style.transition = 'transform 0.42s cubic-bezier(0.22, 1, 0.36, 1)'
      el.style.transform = ''
    }

    const onDown = (e) => {
      if (!ripple || el.disabled) return
      const rect = el.getBoundingClientRect()
      const size = Math.max(rect.width, rect.height) * 1.4
      const span = document.createElement('span')
      span.className = 'fx-ripple'
      span.style.width = `${size}px`
      span.style.height = `${size}px`
      span.style.left = `${e.clientX - rect.left - size / 2}px`
      span.style.top = `${e.clientY - rect.top - size / 2}px`
      el.appendChild(span)
      window.setTimeout(() => span.remove(), 520)
    }

    el.addEventListener('pointermove', onMove, { passive: true })
    el.addEventListener('pointerleave', onLeave, { passive: true })
    el.addEventListener('pointerdown', onDown, { passive: true })

    el._magnetCleanup = () => {
      if (rafId) window.cancelAnimationFrame(rafId)
      el.removeEventListener('pointermove', onMove)
      el.removeEventListener('pointerleave', onLeave)
      el.removeEventListener('pointerdown', onDown)
    }
  },
  unmounted(el) {
    if (el._magnetCleanup) {
      el._magnetCleanup()
      delete el._magnetCleanup
    }
  },
}

export function installInteractDirectives(app) {
  app.directive('tilt', vTilt)
  app.directive('magnet', vMagnet)
}

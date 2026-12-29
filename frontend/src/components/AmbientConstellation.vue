<template>
  <canvas ref="canvasEl" class="constellation-canvas" aria-hidden="true"></canvas>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'

const canvasEl = ref(null)
let rafId = 0
let cleanup = null

onMounted(() => {
  const canvas = canvasEl.value
  if (!canvas || typeof window === 'undefined') return
  const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (reduced) return

  const ctx = canvas.getContext('2d')
  if (!ctx) return

  const parent = canvas.parentElement
  let width = 0
  let height = 0
  let dpr = 1
  const nodes = []
  const pulses = []
  const pointer = { x: -9999, y: -9999, active: false }
  const NODE_COUNT = 34
  const LINK_DIST = 132
  const CURSOR_DIST = 165

  function resize() {
    if (!parent) return
    const rect = parent.getBoundingClientRect()
    width = rect.width
    height = rect.height
    if (width < 40 || height < 40) return
    dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = Math.round(width * dpr)
    canvas.height = Math.round(height * dpr)
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    if (!nodes.length) {
      for (let i = 0; i < NODE_COUNT; i++) {
        nodes.push({
          x: Math.random() * width,
          y: Math.random() * height,
          vx: (Math.random() - 0.5) * 0.28,
          vy: (Math.random() - 0.5) * 0.28,
          r: 1.3 + Math.random() * 1.4,
          phase: Math.random() * Math.PI * 2,
        })
      }
    }
  }

  function onPointerMove(e) {
    if (!parent) return
    const rect = parent.getBoundingClientRect()
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top
    if (x >= 0 && y >= 0 && x <= rect.width && y <= rect.height) {
      pointer.x = x
      pointer.y = y
      pointer.active = true
    } else {
      pointer.active = false
    }
  }

  function onPointerLeave() {
    pointer.active = false
  }

  function onPointerDown(e) {
    if (!parent) return
    const rect = parent.getBoundingClientRect()
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top
    if (x >= 0 && y >= 0 && x <= rect.width && y <= rect.height) {
      pulses.push({ x, y, r: 6, alpha: 0.42 })
      for (const n of nodes) {
        const dx = n.x - x
        const dy = n.y - y
        const dist = Math.hypot(dx, dy)
        if (dist > 4 && dist < 170) {
          const push = (1 - dist / 170) * 1.35
          n.vx += (dx / dist) * push
          n.vy += (dy / dist) * push
        }
      }
    }
  }

  function frame(ts) {
    rafId = window.requestAnimationFrame(frame)
    if (document.hidden || width < 40 || height < 40) return
    ctx.clearRect(0, 0, width, height)

    // 柔光鼠标氛围晕
    if (pointer.active) {
      const grad = ctx.createRadialGradient(pointer.x, pointer.y, 0, pointer.x, pointer.y, 190)
      grad.addColorStop(0, 'rgba(96, 165, 250, 0.14)')
      grad.addColorStop(0.5, 'rgba(59, 130, 246, 0.05)')
      grad.addColorStop(1, 'rgba(15, 23, 42, 0)')
      ctx.fillStyle = grad
      ctx.beginPath()
      ctx.arc(pointer.x, pointer.y, 190, 0, Math.PI * 2)
      ctx.fill()
    }

    // 点击声呐涟漪
    for (let i = pulses.length - 1; i >= 0; i--) {
      const p = pulses[i]
      p.r += 2.6
      p.alpha *= 0.955
      if (p.alpha < 0.015 || p.r > 220) {
        pulses.splice(i, 1)
        continue
      }
      ctx.strokeStyle = `rgba(147, 197, 253, ${p.alpha.toFixed(3)})`
      ctx.lineWidth = 1.2
      ctx.beginPath()
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2)
      ctx.stroke()
    }

    // 节点柔和漂移 + 阻尼回归
    for (const n of nodes) {
      if (pointer.active) {
        const dx = n.x - pointer.x
        const dy = n.y - pointer.y
        const d = Math.hypot(dx, dy)
        if (d > 6 && d < 120) {
          const force = (1 - d / 120) * 0.06
          n.vx += (dx / d) * force
          n.vy += (dy / d) * force
        }
      }
      n.vx *= 0.985
      n.vy *= 0.985
      const speed = Math.hypot(n.vx, n.vy)
      if (speed < 0.12) {
        n.vx += (Math.random() - 0.5) * 0.02
        n.vy += (Math.random() - 0.5) * 0.02
      }
      n.x += n.vx
      n.y += n.vy
      if (n.x < -12) n.x = width + 12
      if (n.x > width + 12) n.x = -12
      if (n.y < -12) n.y = height + 12
      if (n.y > height + 12) n.y = -12
    }

    // 节点间极细星图连线
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i]
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j]
        const dist = Math.hypot(a.x - b.x, a.y - b.y)
        if (dist < LINK_DIST) {
          const alpha = (1 - dist / LINK_DIST) * 0.14
          ctx.strokeStyle = `rgba(148, 163, 184, ${alpha.toFixed(3)})`
          ctx.lineWidth = 0.8
          ctx.beginPath()
          ctx.moveTo(a.x, a.y)
          ctx.lineTo(b.x, b.y)
          ctx.stroke()
        }
      }

      // 鼠标牵引微光线
      let glowBoost = 0
      if (pointer.active) {
        const cd = Math.hypot(a.x - pointer.x, a.y - pointer.y)
        if (cd < CURSOR_DIST) {
          glowBoost = 1 - cd / CURSOR_DIST
          ctx.strokeStyle = `rgba(147, 197, 253, ${(glowBoost * 0.34).toFixed(3)})`
          ctx.lineWidth = 0.95
          ctx.beginPath()
          ctx.moveTo(a.x, a.y)
          ctx.lineTo(pointer.x, pointer.y)
          ctx.stroke()
        }
      }

      const breathe = 0.55 + 0.35 * Math.sin(ts * 0.0014 + a.phase)
      const alpha = Math.min(0.92, breathe * 0.45 + glowBoost * 0.5)
      const radius = a.r + glowBoost * 1.4
      ctx.fillStyle = glowBoost > 0.2 ? `rgba(191, 219, 254, ${alpha.toFixed(3)})` : `rgba(148, 163, 184, ${alpha.toFixed(3)})`
      ctx.beginPath()
      ctx.arc(a.x, a.y, radius, 0, Math.PI * 2)
      ctx.fill()
    }
  }

  resize()
  window.addEventListener('resize', resize, { passive: true })
  parent?.addEventListener('pointermove', onPointerMove, { passive: true })
  parent?.addEventListener('pointerleave', onPointerLeave, { passive: true })
  parent?.addEventListener('pointerdown', onPointerDown, { passive: true })
  rafId = window.requestAnimationFrame(frame)

  cleanup = () => {
    window.cancelAnimationFrame(rafId)
    window.removeEventListener('resize', resize)
    parent?.removeEventListener('pointermove', onPointerMove)
    parent?.removeEventListener('pointerleave', onPointerLeave)
    parent?.removeEventListener('pointerdown', onPointerDown)
  }
})

onBeforeUnmount(() => {
  if (cleanup) cleanup()
})
</script>

<style scoped>
.constellation-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
  z-index: 0;
}
</style>

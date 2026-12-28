<template>
  <div class="echart-wrap" ref="wrap" @mousemove="onWrapMouseMove" @mouseleave="hideAxisTip">
    <div ref="el" :style="{ width: '100%', height: responsiveHeight }"></div>
    <transition name="axis-tip-fade">
      <div
        v-if="axisTip.visible"
        class="axis-hover-tip"
        :style="{ left: `${axisTip.x}px`, top: `${axisTip.y}px` }"
      >
        <div class="axis-tip-title">{{ axisTip.title }}</div>
        <div v-if="axisTip.sub" class="axis-tip-sub">{{ axisTip.sub }}</div>
      </div>
    </transition>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import * as echarts from 'echarts/core'
import { BarChart, LineChart, RadarChart, ScatterChart, TreeChart } from 'echarts/charts'
import {
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  RadarComponent,
  TitleComponent,
  TooltipComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([
  BarChart,
  LineChart,
  RadarChart,
  ScatterChart,
  TreeChart,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  RadarComponent,
  TitleComponent,
  TooltipComponent,
  CanvasRenderer,
])

const props = defineProps({
  option: { type: Object, required: true },
  height: { type: String, default: '320px' },
})

const wrap = ref(null)
const el = ref(null)
const isMobile = ref(typeof window !== 'undefined' && window.innerWidth <= 640)
let chart = null
let observer = null
let axisMetaMap = { xAxis: { labels: [], meta: [] }, yAxis: { labels: [], meta: [] } }

const axisTip = reactive({
  visible: false,
  x: 0,
  y: 0,
  title: '',
  sub: '',
})

const responsiveHeight = computed(() => {
  if (!isMobile.value) return props.height
  const num = parseInt(props.height, 10)
  return Number.isFinite(num) ? `${Math.min(num, 270)}px` : props.height
})

const EDITORIAL_PALETTE = [
  '#1e293b', // 深墨石板
  '#5b7699', // 雾霭钢蓝
  '#5b8e7d', // 莫兰迪鼠尾草绿
  '#b58b5a', // 暖沙金棕
  '#9c6f78', // 灰调豆沙红
  '#7c8696', // 静谧灰蓝
]

function stripAxisMeta(axisCfg) {
  if (!axisCfg || Array.isArray(axisCfg)) return { clean: axisCfg, labels: [], meta: [] }
  const { _fullLabels, ...rest } = axisCfg
  return {
    clean: rest,
    labels: Array.isArray(rest.data) ? rest.data : [],
    meta: Array.isArray(_fullLabels) ? _fullLabels : [],
  }
}

function buildOption(raw) {
  if (!raw) return {}
  const xParsed = stripAxisMeta(raw.xAxis)
  const yParsed = stripAxisMeta(raw.yAxis)
  axisMetaMap = {
    xAxis: { labels: xParsed.labels, meta: xParsed.meta },
    yAxis: { labels: yParsed.labels, meta: yParsed.meta },
  }

  return {
    color: EDITORIAL_PALETTE,
    animationDuration: 460,
    animationEasing: 'cubicOut',
    textStyle: {
      fontFamily: '"Inter", -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif',
      color: '#64748b',
    },
    ...raw,
    ...(raw.xAxis !== undefined ? { xAxis: xParsed.clean } : {}),
    ...(raw.yAxis !== undefined ? { yAxis: yParsed.clean } : {}),
    tooltip: {
      confine: true,
      backgroundColor: 'rgba(255, 255, 255, 0.96)',
      borderColor: 'rgba(15, 23, 42, 0.09)',
      borderWidth: 1,
      padding: [10, 14],
      textStyle: { color: '#0f172a', fontSize: 12.5 },
      extraCssText: 'border-radius: 10px; box-shadow: 0 10px 28px -8px rgba(15, 23, 42, 0.14);',
      ...(raw.tooltip || {}),
    },
  }
}

function positionAxisTip(clientX, clientY) {
  if (!wrap.value) return
  const rect = wrap.value.getBoundingClientRect()
  const rawX = clientX - rect.left
  const rawY = clientY - rect.top
  axisTip.x = Math.max(80, Math.min(rect.width - 80, rawX))
  axisTip.y = Math.max(36, rawY - 14)
}

function onWrapMouseMove(e) {
  if (axisTip.visible) {
    positionAxisTip(e.clientX, e.clientY)
  }
}

function hideAxisTip() {
  axisTip.visible = false
}

function onResize() {
  isMobile.value = window.innerWidth <= 640
  if (chart) chart.resize()
}

onMounted(() => {
  chart = echarts.init(el.value)
  chart.setOption(buildOption(props.option), true)

  chart.on('mouseover', (params) => {
    if (params.componentType !== 'xAxis' && params.componentType !== 'yAxis') return
    const entry = axisMetaMap[params.componentType]
    if (!entry?.meta?.length) return
    const idx =
      typeof params.dataIndex === 'number' && params.dataIndex >= 0
        ? params.dataIndex
        : typeof params.tickIndex === 'number' && params.tickIndex >= 0
          ? params.tickIndex
          : entry.labels.indexOf(params.value)
    const item = idx >= 0 ? entry.meta[idx] : null
    const title = typeof item === 'string' ? item : item?.title || params.value || ''
    const sub = typeof item === 'object' ? item?.sub || '' : ''
    if (!title) return
    axisTip.title = title
    axisTip.sub = sub
    axisTip.visible = true
    const ev = params.event?.event
    if (ev && typeof ev.clientX === 'number') {
      positionAxisTip(ev.clientX, ev.clientY)
    }
  })

  chart.on('mouseout', (params) => {
    if (params.componentType === 'xAxis' || params.componentType === 'yAxis') {
      hideAxisTip()
    }
  })

  observer = new ResizeObserver(() => chart && chart.resize())
  observer.observe(el.value)
  window.addEventListener('resize', onResize)
})

watch(
  () => props.option,
  (opt) => {
    hideAxisTip()
    if (chart && opt) chart.setOption(buildOption(opt), true)
  },
  { deep: true }
)

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  if (observer) {
    observer.disconnect()
    observer = null
  }
  if (chart) {
    chart.dispose()
    chart = null
  }
})
</script>

<style scoped>
.echart-wrap {
  position: relative;
  width: 100%;
}
.axis-hover-tip {
  position: absolute;
  transform: translate(-50%, -100%);
  z-index: 30;
  pointer-events: none;
  background: rgba(15, 23, 42, 0.92);
  backdrop-filter: blur(8px);
  color: #f8fafc;
  padding: 6px 11px;
  border-radius: 8px;
  box-shadow: 0 8px 24px -6px rgba(15, 23, 42, 0.28);
  white-space: nowrap;
  max-width: 280px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.axis-tip-title {
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.35;
}
.axis-tip-sub {
  font-size: 11px;
  color: #cbd5e1;
  margin-top: 1px;
}
.axis-tip-fade-enter-active,
.axis-tip-fade-leave-active {
  transition: opacity 0.16s cubic-bezier(0.22, 1, 0.36, 1), transform 0.16s cubic-bezier(0.22, 1, 0.36, 1);
}
.axis-tip-fade-enter-from,
.axis-tip-fade-leave-to {
  opacity: 0;
  transform: translate(-50%, calc(-100% + 4px));
}
</style>

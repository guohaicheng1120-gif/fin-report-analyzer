<template>
  <div ref="el" :style="{ width: '100%', height: responsiveHeight }"></div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts/core'
import { BarChart, LineChart, RadarChart, TreeChart } from 'echarts/charts'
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

const el = ref(null)
const isMobile = ref(typeof window !== 'undefined' && window.innerWidth <= 640)
let chart = null
let observer = null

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

function buildOption(raw) {
  if (!raw) return {}
  return {
    color: EDITORIAL_PALETTE,
    animationDuration: 460,
    animationEasing: 'cubicOut',
    textStyle: {
      fontFamily: '"Inter", -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif',
      color: '#64748b',
    },
    ...raw,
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

function onResize() {
  isMobile.value = window.innerWidth <= 640
  if (chart) chart.resize()
}

onMounted(() => {
  chart = echarts.init(el.value)
  chart.setOption(buildOption(props.option), true)
  observer = new ResizeObserver(() => chart && chart.resize())
  observer.observe(el.value)
  window.addEventListener('resize', onResize)
})

watch(
  () => props.option,
  (opt) => {
    if (chart && opt) chart.setOption(buildOption(opt), true)
  },
  { deep: true }
)

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  if (observer) observer.disconnect()
  if (chart) chart.dispose()
})
</script>

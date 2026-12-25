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

function buildOption(raw) {
  if (!raw) return {}
  return {
    ...raw,
    tooltip: {
      confine: true,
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

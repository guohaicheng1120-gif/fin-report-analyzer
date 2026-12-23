<template>
  <div>
    <div v-if="error" class="alert alert-error">{{ error }}</div>

    <div class="card">
      <div class="card-title">
        <span>多年度财务对比分析</span>
        <select v-model="selectedCode" class="select" @change="loadTrend" :disabled="!companies.length">
          <option v-for="c in companies" :key="c.stock_code" :value="c.stock_code">
            {{ c.company_name || c.stock_code }}（{{ c.stock_code }} · {{ c.years.join('/') }}）
          </option>
        </select>
      </div>
      <div v-if="!companies.length" class="muted">
        暂无已解析完成的公司财报，请先在“财报管理”页面上传至少一份年报（每份年报包含本期与上期两年度数据，上传多年年报可自动拼接更长趋势）。
      </div>
    </div>

    <template v-if="trend">
      <div class="grid-2">
        <div class="card">
          <div class="card-title">营业收入与净利润趋势（亿元）</div>
          <EChartBox :option="revenueOption" height="320px" />
        </div>
        <div class="card">
          <div class="card-title">盈利能力趋势（毛利率 / 净利率 / ROE）</div>
          <EChartBox :option="marginOption" height="320px" />
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-title">资产负债结构（亿元）</div>
          <EChartBox :option="balanceOption" height="320px" />
        </div>
        <div class="card">
          <div class="card-title">资产负债率与流动比率</div>
          <EChartBox :option="solvencyOption" height="320px" />
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { getCompanyTrend, listCompanies } from '../api/client'
import EChartBox from '../components/EChartBox.vue'

const route = useRoute()
const companies = ref([])
const selectedCode = ref('')
const trend = ref(null)
const error = ref('')

const toYi = (arr) => (arr || []).map((v) => (v == null ? null : Number((v / 1e8).toFixed(2))))

const revenueOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['营业收入', '净利润', '经营现金流净额'] },
  xAxis: { type: 'category', data: trend.value?.years || [] },
  yAxis: { type: 'value', name: '亿元' },
  series: [
    { name: '营业收入', type: 'bar', data: toYi(trend.value?.financials?.revenue?.values) },
    { name: '净利润', type: 'bar', data: toYi(trend.value?.financials?.net_profit?.values) },
    { name: '经营现金流净额', type: 'line', smooth: true, data: toYi(trend.value?.financials?.operating_cash_flow?.values) },
  ],
}))

const marginOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['毛利率', '销售净利率', 'ROE'] },
  xAxis: { type: 'category', data: trend.value?.years || [] },
  yAxis: { type: 'value', axisLabel: { formatter: '{value}%' } },
  series: [
    { name: '毛利率', type: 'line', smooth: true, data: trend.value?.indicators?.gross_margin?.values || [] },
    { name: '销售净利率', type: 'line', smooth: true, data: trend.value?.indicators?.net_margin?.values || [] },
    { name: 'ROE', type: 'line', smooth: true, data: trend.value?.indicators?.roe?.values || [] },
  ],
}))

const balanceOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['资产总计', '负债合计', '所有者权益合计'] },
  xAxis: { type: 'category', data: trend.value?.years || [] },
  yAxis: { type: 'value', name: '亿元' },
  series: [
    { name: '资产总计', type: 'bar', data: toYi(trend.value?.financials?.total_assets?.values) },
    { name: '负债合计', type: 'bar', data: toYi(trend.value?.financials?.total_liabilities?.values) },
    { name: '所有者权益合计', type: 'bar', data: toYi(trend.value?.financials?.total_equity?.values) },
  ],
}))

const solvencyOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['资产负债率(%)', '流动比率(倍)'] },
  xAxis: { type: 'category', data: trend.value?.years || [] },
  yAxis: [
    { type: 'value', name: '%' },
    { type: 'value', name: '倍' },
  ],
  series: [
    { name: '资产负债率(%)', type: 'line', yAxisIndex: 0, data: trend.value?.indicators?.debt_ratio?.values || [] },
    { name: '流动比率(倍)', type: 'bar', yAxisIndex: 1, data: trend.value?.indicators?.current_ratio?.values || [] },
  ],
}))

async function loadTrend() {
  if (!selectedCode.value) return
  error.value = ''
  try {
    trend.value = await getCompanyTrend(selectedCode.value)
  } catch (e) {
    error.value = e.message
  }
}

onMounted(async () => {
  try {
    companies.value = await listCompanies()
    if (companies.value.length) {
      const q = route.query.code
      selectedCode.value = companies.value.some((c) => c.stock_code === q) ? q : companies.value[0].stock_code
      await loadTrend()
    }
  } catch (e) {
    error.value = e.message
  }
})
</script>

<style scoped>
.select {
  padding: 6px 12px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 14px;
  background: #fff;
}
</style>

<template>
  <div>
    <div v-if="error" class="alert alert-error">{{ error }}</div>

    <!-- 模式切换 -->
    <div class="tabs">
      <button class="tab-btn" :class="{ active: mode === 'trend' }" @click="mode = 'trend'">单公司多年度趋势</button>
      <button class="tab-btn" :class="{ active: mode === 'peer' }" @click="mode = 'peer'">多公司横向对比</button>
    </div>

    <!-- 模式一：单公司多年度纵向趋势 -->
    <template v-if="mode === 'trend'">
      <div class="card">
        <div class="card-title">
          <span>多年度财务趋势分析</span>
          <select v-model="selectedCode" class="select" @change="loadTrend" :disabled="!companies.length">
            <option v-for="c in companies" :key="c.stock_code" :value="c.stock_code">
              {{ c.company_name || c.stock_code }}（{{ c.stock_code }} · {{ c.years.join('/') }}）
            </option>
          </select>
        </div>
        <div v-if="!companies.length" class="muted">
          暂无已解析完成的公司财报，请先在“财报管理”页面上传至少一份财报（每份财报包含本期与上期两期数据，上传多年可自动拼接更长趋势）。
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
    </template>

    <!-- 模式二：多公司横向对比 -->
    <template v-else>
      <div class="card">
        <div class="card-title" style="flex-wrap:wrap">
          <div>
            <span>选择 2～5 份已完成财报进行横向对比</span>
            <span class="muted" style="margin-left:8px;font-weight:400">按公司分行，点击年份即可勾选</span>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            <button
              v-if="latestCrossCompanyIds.length >= 2"
              class="btn btn-sm"
              @click="pickLatestPerCompany"
            >
              一键选各公司最新年报
            </button>
            <select v-if="allYears.length" v-model="quickYear" class="select select-sm" @change="pickByYear">
              <option value="">按年份一键勾选…</option>
              <option v-for="y in allYears" :key="y" :value="y">选中各公司 {{ y }} 年</option>
            </select>
            <button v-if="pickedIds.length" class="btn btn-sm" @click="pickedIds = []">清空</button>
            <button
              class="btn btn-primary btn-sm"
              :disabled="pickedIds.length < 2 || pickedIds.length > 5 || peerLoading"
              @click="runPeerCompare"
            >
              {{ peerLoading ? '对比中…' : `开始对比（已选 ${pickedIds.length}/5）` }}
            </button>
          </div>
        </div>

        <div v-if="doneReports.length < 2" class="muted">
          当前已完成的财报不足 2 份，请先上传至少 2 家公司（或 2 个报告期）的财报再进行横向对比。
        </div>
        <div v-else class="peer-groups">
          <div v-for="g in peerCompanyGroups" :key="g.key" class="peer-row">
            <div class="peer-company">
              <strong>{{ g.name }}</strong>
              <code v-if="g.code" class="muted" style="font-size:12px">{{ g.code }}</code>
            </div>
            <div class="peer-years">
              <button
                v-for="r in g.items"
                :key="r.id"
                type="button"
                class="year-pill"
                :class="{ checked: pickedIds.includes(r.id) }"
                :disabled="!pickedIds.includes(r.id) && pickedIds.length >= 5"
                @click="togglePick(r.id)"
              >
                <span v-if="pickedIds.includes(r.id)">✓ </span>{{ r.year || '未识别' }} 年
              </button>
            </div>
          </div>
        </div>
      </div>

      <template v-if="peerData && peerData.items.length >= 2">
        <div class="grid-2">
          <div class="card">
            <div class="card-title">五维综合能力雷达对比</div>
            <EChartBox :option="peerRadarOption" height="340px" />
          </div>
          <div class="card">
            <div class="card-title">营收与净利润规模对比（亿元）</div>
            <EChartBox :option="peerScaleOption" height="340px" />
          </div>
        </div>

        <div class="card">
          <div class="card-title">核心财务指标横向对比表</div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>指标</th>
                  <th v-for="item in peerData.items" :key="item.report_id" class="num">{{ item.label }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in peerTableRows" :key="row.label">
                  <td><strong>{{ row.label }}</strong></td>
                  <td v-for="item in peerData.items" :key="item.report_id" class="num">
                    {{ row.format(item) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </template>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { compareReports, getCompanyTrend, listCompanies, listReports } from '../api/client'
import EChartBox from '../components/EChartBox.vue'
import { fmtAmount, fmtNum } from '../utils/format'

const route = useRoute()
const mode = ref('trend')
const companies = ref([])
const selectedCode = ref('')
const trend = ref(null)
const doneReports = ref([])
const pickedIds = ref([])
const quickYear = ref('')
const peerData = ref(null)
const peerLoading = ref(false)
const error = ref('')

const peerCompanyGroups = computed(() => {
  const map = new Map()
  for (const r of doneReports.value) {
    const key = r.stock_code || r.company_name || String(r.id)
    if (!map.has(key)) {
      map.set(key, { key, code: r.stock_code || '', name: r.company_name || r.filename, items: [] })
    }
    map.get(key).items.push(r)
  }
  return Array.from(map.values())
    .map((g) => ({
      ...g,
      items: g.items.sort((a, b) => (b.year || 0) - (a.year || 0) || b.id - a.id),
    }))
    .sort((a, b) => (a.code || 'zzzzzz').localeCompare(b.code || 'zzzzzz'))
})

const allYears = computed(() => {
  const set = new Set(doneReports.value.map((r) => r.year).filter(Boolean))
  return Array.from(set).sort((a, b) => b - a)
})

const latestCrossCompanyIds = computed(() =>
  peerCompanyGroups.value.slice(0, 5).map((g) => g.items[0].id)
)

function togglePick(id) {
  if (pickedIds.value.includes(id)) {
    pickedIds.value = pickedIds.value.filter((x) => x !== id)
  } else if (pickedIds.value.length < 5) {
    pickedIds.value = [...pickedIds.value, id]
  }
}

function pickLatestPerCompany() {
  pickedIds.value = [...latestCrossCompanyIds.value]
  if (pickedIds.value.length >= 2) runPeerCompare()
}

function pickByYear() {
  const y = Number(quickYear.value)
  if (!y) return
  const matched = peerCompanyGroups.value
    .map((g) => g.items.find((r) => r.year === y))
    .filter(Boolean)
    .slice(0, 5)
    .map((r) => r.id)
  if (matched.length >= 2) {
    pickedIds.value = matched
    runPeerCompare()
  } else {
    error.value = `${y} 年仅有 ${matched.length} 家公司财报，至少需要 2 份才能对比`
  }
  quickYear.value = ''
}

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

const peerRadarOption = computed(() => ({
  tooltip: {},
  legend: { data: (peerData.value?.items || []).map((i) => i.label), bottom: 0 },
  radar: {
    center: ['50%', '45%'],
    radius: '62%',
    indicator: [
      { name: '偿债能力', max: 100 },
      { name: '盈利能力', max: 100 },
      { name: '营运能力', max: 100 },
      { name: '成长能力', max: 100 },
      { name: '现金流量', max: 100 },
    ],
  },
  series: [
    {
      type: 'radar',
      data: (peerData.value?.items || []).map((i) => ({
        name: i.label,
        value: [
          i.scores.solvency ?? 0,
          i.scores.profitability ?? 0,
          i.scores.operation ?? 0,
          i.scores.growth ?? 0,
          i.scores.cashflow ?? 0,
        ],
      })),
    },
  ],
}))

const peerScaleOption = computed(() => {
  const items = peerData.value?.items || []
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: ['营业收入', '净利润', '经营现金流'] },
    xAxis: { type: 'category', data: items.map((i) => i.label) },
    yAxis: { type: 'value', name: '亿元' },
    series: [
      { name: '营业收入', type: 'bar', data: toYi(items.map((i) => i.financials.revenue)) },
      { name: '净利润', type: 'bar', data: toYi(items.map((i) => i.financials.net_profit)) },
      { name: '经营现金流', type: 'bar', data: toYi(items.map((i) => i.financials.operating_cash_flow)) },
    ],
  }
})

const peerTableRows = [
  { label: '营业收入', format: (i) => fmtAmount(i.financials.revenue) },
  { label: '净利润', format: (i) => fmtAmount(i.financials.net_profit) },
  { label: '经营现金流净额', format: (i) => fmtAmount(i.financials.operating_cash_flow) },
  { label: '资产总计', format: (i) => fmtAmount(i.financials.total_assets) },
  { label: '毛利率', format: (i) => fmtNum(i.indicators.gross_margin, '%') },
  { label: '销售净利率', format: (i) => fmtNum(i.indicators.net_margin, '%') },
  { label: '净资产收益率 (ROE)', format: (i) => fmtNum(i.indicators.roe, '%') },
  { label: '总资产收益率 (ROA)', format: (i) => fmtNum(i.indicators.roa, '%') },
  { label: '资产负债率', format: (i) => fmtNum(i.indicators.debt_ratio, '%') },
  { label: '流动比率', format: (i) => fmtNum(i.indicators.current_ratio, ' 倍') },
  { label: '营业收入增长率', format: (i) => fmtNum(i.indicators.revenue_growth, '%') },
  { label: '净利润增长率', format: (i) => fmtNum(i.indicators.net_profit_growth, '%') },
  { label: '净利润现金含量', format: (i) => fmtNum(i.indicators.cash_to_profit, ' 倍') },
  { label: '风险信号数', format: (i) => `${i.risk_count} 条` },
]

async function loadTrend() {
  if (!selectedCode.value) return
  error.value = ''
  try {
    trend.value = await getCompanyTrend(selectedCode.value)
  } catch (e) {
    error.value = e.message
  }
}

async function runPeerCompare() {
  error.value = ''
  peerLoading.value = true
  try {
    peerData.value = await compareReports(pickedIds.value)
  } catch (e) {
    error.value = e.message
  } finally {
    peerLoading.value = false
  }
}

onMounted(async () => {
  try {
    const [comps, reps] = await Promise.all([listCompanies(), listReports({ status: 'done' })])
    companies.value = comps
    doneReports.value = reps
    if (companies.value.length) {
      const q = route.query.code
      selectedCode.value = companies.value.some((c) => c.stock_code === q) ? q : companies.value[0].stock_code
      await loadTrend()
    }
    if (doneReports.value.length >= 2) {
      if (route.query.ids) {
        const wanted = String(route.query.ids)
          .split(',')
          .map((x) => Number(x))
          .filter((id) => doneReports.value.some((r) => r.id === id))
        if (wanted.length >= 2) {
          mode.value = 'peer'
          pickedIds.value = wanted.slice(0, 5)
          await runPeerCompare()
          return
        }
      }
      // 默认智能勾选不同公司的最新一份财报，若只有一家公司则取最新 2~3 年
      pickedIds.value =
        latestCrossCompanyIds.value.length >= 2
          ? [...latestCrossCompanyIds.value]
          : doneReports.value.slice(0, Math.min(3, doneReports.value.length)).map((r) => r.id)
      await runPeerCompare()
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
.select-sm {
  padding: 4px 10px;
  font-size: 12px;
}
.peer-groups {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
}
.peer-row {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--border);
  background: #fff;
  flex-wrap: wrap;
}
.peer-row:last-child {
  border-bottom: none;
}
.peer-row:nth-child(even) {
  background: #fafbfd;
}
.peer-company {
  min-width: 170px;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
}
.peer-years {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  flex: 1;
}
.year-pill {
  padding: 5px 12px;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: #fff;
  color: var(--text);
  font-size: 13px;
  cursor: pointer;
  transition: all 0.15s;
}
.year-pill:hover:not(:disabled) {
  border-color: var(--primary);
  color: var(--primary);
}
.year-pill.checked {
  background: var(--primary);
  border-color: var(--primary);
  color: #fff;
  font-weight: 500;
}
.year-pill:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
@media (max-width: 640px) {
  .peer-row {
    flex-direction: column;
    align-items: flex-start;
    gap: 8px;
  }
  .peer-company {
    min-width: 0;
  }
  .select {
    width: 100%;
  }
}
</style>

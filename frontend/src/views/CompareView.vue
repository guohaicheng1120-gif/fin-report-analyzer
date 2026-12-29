<template>
  <div>
    <div v-if="error" class="alert alert-error">{{ error }}</div>

    <!-- 模式切换 -->
    <div class="tabs">
      <button class="tab-btn" :class="{ active: mode === 'trend' }" @click="mode = 'trend'">单公司多年度趋势</button>
      <button class="tab-btn" :class="{ active: mode === 'peer' }" @click="mode = 'peer'">多公司横向对比</button>
    </div>

    <Transition name="tab-soft" mode="out-in">
    <!-- 模式一：单公司多年度纵向趋势 -->
    <div v-if="mode === 'trend'" key="trend">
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
        <div class="grid-4" style="margin-bottom:20px" v-if="trendHighlights.length">
          <div class="kpi-card" v-for="h in trendHighlights" :key="h.label" v-tilt="{ max: 3.6, lift: 2 }">
            <div class="kpi-label">{{ h.label }}</div>
            <div class="kpi-value">{{ h.value }}</div>
            <div class="kpi-sub">{{ h.sub }}</div>
          </div>
        </div>
        <div class="grid-2">
          <div class="card">
            <div class="card-title">营业收入与净利润趋势（{{ trendYiUnit }}）</div>
            <EChartBox :option="revenueOption" height="320px" />
          </div>
          <div class="card">
            <div class="card-title">盈利能力趋势（毛利率 / 净利率 / ROE）</div>
            <EChartBox :option="marginOption" height="320px" />
          </div>
        </div>

        <div class="grid-2">
          <div class="card">
            <div class="card-title">资产负债结构（{{ trendYiUnit }}）</div>
            <EChartBox :option="balanceOption" height="320px" />
          </div>
          <div class="card">
            <div class="card-title">资产负债率与流动比率</div>
            <EChartBox :option="solvencyOption" height="320px" />
          </div>
        </div>
      </template>
    </div>

    <!-- 模式二：多公司横向对比 -->
    <div v-else key="peer">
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
              v-magnet="{ strength: 0.15, max: 4 }"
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
        <!-- 多公司对比 PK 决策裁判结论卡（随 专业 / 小白 / 尽调 / 风控 自动切换话术） -->
        <div v-if="peerVerdict" class="card peer-verdict-card">
          <div class="card-title" style="flex-wrap:wrap;margin-bottom:8px">
            <span>{{ peerVerdict.title }}</span>
            <span class="badge badge-done">已对比 {{ peerData.items.length }} 份财报</span>
          </div>
          <p class="pv-headline">{{ peerVerdict.headline }}</p>
          <div v-if="peerVerdict.awards.length" class="pv-awards">
            <div v-for="a in peerVerdict.awards" :key="a.tag" v-tilt="{ max: 4.5, lift: 2.5 }" class="pv-award-box">
              <div class="muted" style="font-size:11.5px">{{ a.tag }}</div>
              <div class="pv-award-winner">{{ a.winner }}</div>
              <div class="pv-award-val">{{ a.value }}</div>
            </div>
          </div>
          <ul v-if="peerVerdict.guides.length" class="pv-guides">
            <li v-for="(g, i) in peerVerdict.guides" :key="i">{{ g }}</li>
          </ul>
          <div class="muted" style="font-size:11.5px;margin-top:8px">
            以上对比裁判基于已解析年报量化数据生成，仅作决策参考，不构成直接投资建议。
          </div>
        </div>

        <div v-if="peerHasMixedCurrency" class="alert alert-info">
          提示：所选财报包含不同报告币种（{{ peerCurrencies.join(' / ') }}），下表金额已按各自原币种标注，比率类指标（毛利率、ROE、负债率等）可直接跨市场横向对比。
        </div>
        <div class="grid-2">
          <div class="card">
            <div class="card-title">五维综合能力雷达对比</div>
            <EChartBox :option="peerRadarOption" height="340px" />
          </div>
          <div class="card">
            <div class="card-title">营收与净利润规模对比（{{ peerHasMixedCurrency ? '各自原币种·亿' : peerSingleYiUnit }}）</div>
            <EChartBox :option="peerScaleOption" height="340px" />
          </div>
        </div>

        <div class="card" v-if="peerDupontOption">
          <div class="card-title">
            <span>同业盈利效率与杜邦三因子横向对比（ROE / 销售净利率 / 资产周转率 / 权益乘数）</span>
            <span class="muted">跨币种比率指标可直接横向比较</span>
          </div>
          <EChartBox :option="peerDupontOption" height="300px" />
        </div>

        <div class="card">
          <div class="card-title" style="flex-wrap:wrap">
            <div>
              <span>核心财务指标横向对比表</span>
              <span class="muted" style="margin-left:8px;font-weight:400;font-size:12px">绿色标注该行横向最优值</span>
            </div>
            <button class="btn btn-sm" :disabled="activePeerIds.length < 2" @click="onExportCompareXlsx">导出对比表 (.xlsx)</button>
          </div>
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
                  <td
                    v-for="item in peerData.items"
                    :key="item.report_id"
                    class="num"
                    :class="{ 'best-cell': isBestPeerCell(row, item) }"
                  >
                    {{ row.format(item) }}
                    <span v-if="isBestPeerCell(row, item)" class="best-dot" title="该行最优">★</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- 多财报联合 RAG 问答 -->
        <div class="card">
          <div class="card-title" style="flex-wrap:wrap">
            <span>多财报联合 AI 问答（跨公司 / 跨年度混合 RAG）</span>
            <button v-if="cmpMessages.length" class="btn btn-sm" @click="clearCmpChat">清空对话</button>
          </div>
          <div class="mobile-scroll-row" style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">
            <button
              v-for="q in cmpPresets"
              :key="q"
              class="btn btn-sm"
              :disabled="cmpChatLoading || activePeerIds.length < 2"
              @click="askCompare(q)"
            >
              {{ q }}
            </button>
          </div>
          <div ref="cmpChatEl" class="cmp-chat-box">
            <div v-if="!cmpMessages.length" class="muted" style="text-align:center;padding:24px 0">
              针对上方已选的 {{ peerData.items.length }} 份财报联合提问，AI 将同时检索多份年报原文并附带公司、年份与页码溯源。
            </div>
            <div v-for="(m, idx) in cmpMessages" :key="idx" class="cmp-msg" :class="m.role">
              <div class="cmp-bubble">
                <div v-if="m.role === 'user'" class="chat-user-text">{{ m.content }}</div>
                <div v-else-if="m.content" class="markdown-body" v-html="renderMd(m.content)"></div>
                <div v-else-if="m.streaming" class="muted">正在跨财报检索并生成对比回答…</div>
                <div v-if="m.sources?.length" class="cmp-sources">
                  <span class="muted" style="font-size:12px;margin-right:6px">点击页码核验原文：</span>
                  <button
                    v-for="(s, si) in m.sources"
                    :key="si"
                    type="button"
                    class="cite-chip"
                    @click="openCite(s.report_id, s.page, m.query || cmpLastQuery, `${s.company_name || ''} ${s.year || ''}年`)"
                  >
                    {{ s.company_name || '财报' }} {{ s.year || '' }} · 第{{ s.page }}页
                  </button>
                </div>
              </div>
            </div>
          </div>
          <form @submit.prevent="askCompare(cmpQuestion)" style="display:flex;gap:10px;margin-top:12px">
            <input
              v-model="cmpQuestion"
              type="text"
              class="cmp-chat-input"
              placeholder="例如：对比这几份财报的盈利质量、现金流与主要经营风险差异…"
              :disabled="cmpChatLoading || activePeerIds.length < 2"
            />
            <button type="submit" class="btn btn-primary" :disabled="cmpChatLoading || activePeerIds.length < 2 || !cmpQuestion.trim()">
              {{ cmpChatLoading ? '对比回答中…' : '联合提问' }}
            </button>
          </form>
        </div>
      </template>
    </div>
    </Transition>

    <PdfCitationDrawer
      :visible="citeDrawer.visible"
      :report-id="citeDrawer.reportId"
      :page="citeDrawer.page"
      :query="citeDrawer.query"
      :title="citeDrawer.title"
      @close="citeDrawer.visible = false"
    />
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { compareReports, downloadCompareXlsx, getCompanyTrend, listCompanies, listReports, streamCompareChat } from '../api/client'
import EChartBox from '../components/EChartBox.vue'
import PdfCitationDrawer from '../components/PdfCitationDrawer.vue'
import { currencyYiUnit, fmtAmount, fmtNum } from '../utils/format'
import { escapeHtml, renderSafeMarkdown } from '../utils/sanitize'
import { useViewMode } from '../composables/useViewMode'
import { evaluatePeerComparisonVerdict } from '../utils/decisionEngine'

const route = useRoute()
const { viewMode, isInvestor } = useViewMode()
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
const trendYiUnit = computed(() => currencyYiUnit(trend.value?.currency || 'CNY'))
const peerCurrencies = computed(() => Array.from(new Set((peerData.value?.items || []).map((i) => i.currency || 'CNY'))))
const peerHasMixedCurrency = computed(() => peerCurrencies.value.length > 1)
const peerSingleYiUnit = computed(() => currencyYiUnit(peerCurrencies.value[0] || 'CNY'))
const activePeerIds = computed(() => (peerData.value?.items || []).map((i) => i.report_id))
const peerVerdict = computed(() => evaluatePeerComparisonVerdict(peerData.value?.items || [], viewMode.value))

let trendSeq = 0
let peerSeq = 0
let cmpChatAbort = null
let initialized = false

function peerLegendLabel(i) {
  const base = shortLabel(i.company_name || i.label, 12)
  return i.year ? `${base} (${i.year})` : base
}

function peerAxisLabel(i) {
  const base = shortLabel(i.company_name || i.label, 8)
  return i.year ? `${base}\n${i.year}` : base
}

const shortLabel = (str, maxLen = 11) => {
  if (!str) return ''
  let s = String(str)
    .replace(/,?\s*(Inc\.?|Corp\.?|Corporation|Ltd\.?|Limited|PLC|N\.V\.)/gi, '')
    .replace(/\s+(Technology|Technologies|Holdings?|Group|Semiconductor)/gi, '')
    .trim()
  return s.length <= maxLen ? s : `${s.slice(0, maxLen - 1)}…`
}

const cleanXAxis = (data, extra = {}) => ({
  type: 'category',
  data,
  axisLine: { lineStyle: { color: '#e2e8f0' } },
  axisTick: { show: false },
  axisLabel: { color: '#475569', fontSize: 12, ...(extra.axisLabel || {}) },
  ...extra,
})

const cleanYAxis = (extra = {}) => ({
  type: 'value',
  axisLine: { show: false },
  axisTick: { show: false },
  nameTextStyle: { color: '#94a3b8', fontSize: 11 },
  axisLabel: { color: '#64748b', fontSize: 11, ...(extra.axisLabel || {}) },
  splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } },
  ...extra,
})

const cleanLegend = (data, extra = {}) => ({
  data,
  icon: 'roundRect',
  itemWidth: 10,
  itemHeight: 10,
  itemGap: 16,
  textStyle: { color: '#64748b', fontSize: 12 },
  ...extra,
})

const revenueOption = computed(() => ({
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(15,23,42,0.035)' } } },
  legend: cleanLegend(['营业收入', '净利润', '经营现金流净额']),
  grid: { left: 14, right: 16, top: 42, bottom: 16, containLabel: true },
  xAxis: cleanXAxis(trend.value?.years || []),
  yAxis: cleanYAxis({ name: trendYiUnit.value }),
  series: [
    { name: '营业收入', type: 'bar', barMaxWidth: 24, data: toYi(trend.value?.financials?.revenue?.values), itemStyle: { color: '#334155', borderRadius: [5, 5, 0, 0] } },
    { name: '净利润', type: 'bar', barMaxWidth: 24, data: toYi(trend.value?.financials?.net_profit?.values), itemStyle: { color: '#6b9080', borderRadius: [5, 5, 0, 0] } },
    { name: '经营现金流净额', type: 'line', smooth: true, symbolSize: 6, data: toYi(trend.value?.financials?.operating_cash_flow?.values), lineStyle: { width: 2.2, color: '#b58b5a' }, itemStyle: { color: '#b58b5a' } },
  ],
}))

const marginOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: cleanLegend(['毛利率', '销售净利率', 'ROE']),
  grid: { left: 14, right: 16, top: 42, bottom: 16, containLabel: true },
  xAxis: cleanXAxis(trend.value?.years || []),
  yAxis: cleanYAxis({ axisLabel: { color: '#64748b', fontSize: 11, formatter: '{value}%' } }),
  series: [
    { name: '毛利率', type: 'line', smooth: true, symbolSize: 6, data: trend.value?.indicators?.gross_margin?.values || [], lineStyle: { width: 2.2, color: '#1e293b' }, itemStyle: { color: '#1e293b' } },
    { name: '销售净利率', type: 'line', smooth: true, symbolSize: 6, data: trend.value?.indicators?.net_margin?.values || [], lineStyle: { width: 2.2, color: '#5b7699' }, itemStyle: { color: '#5b7699' } },
    { name: 'ROE', type: 'line', smooth: true, symbolSize: 6, data: trend.value?.indicators?.roe?.values || [], lineStyle: { width: 2.2, color: '#6b9080' }, itemStyle: { color: '#6b9080' } },
  ],
}))

const balanceOption = computed(() => ({
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(15,23,42,0.035)' } } },
  legend: cleanLegend(['资产总计', '负债合计', '所有者权益合计']),
  grid: { left: 14, right: 16, top: 42, bottom: 16, containLabel: true },
  xAxis: cleanXAxis(trend.value?.years || []),
  yAxis: cleanYAxis({ name: trendYiUnit.value }),
  series: [
    { name: '资产总计', type: 'bar', barMaxWidth: 22, data: toYi(trend.value?.financials?.total_assets?.values), itemStyle: { color: '#334155', borderRadius: [5, 5, 0, 0] } },
    { name: '负债合计', type: 'bar', barMaxWidth: 22, data: toYi(trend.value?.financials?.total_liabilities?.values), itemStyle: { color: '#9c6f78', borderRadius: [5, 5, 0, 0] } },
    { name: '所有者权益合计', type: 'bar', barMaxWidth: 22, data: toYi(trend.value?.financials?.total_equity?.values), itemStyle: { color: '#6b9080', borderRadius: [5, 5, 0, 0] } },
  ],
}))

const solvencyOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: cleanLegend(['资产负债率(%)', '流动比率(倍)']),
  grid: { left: 14, right: 16, top: 42, bottom: 16, containLabel: true },
  xAxis: cleanXAxis(trend.value?.years || []),
  yAxis: [
    cleanYAxis({ name: '%' }),
    cleanYAxis({ name: '倍', splitLine: { show: false } }),
  ],
  series: [
    { name: '资产负债率(%)', type: 'line', smooth: true, symbolSize: 6, yAxisIndex: 0, data: trend.value?.indicators?.debt_ratio?.values || [], lineStyle: { width: 2.2, color: '#9c6f78' }, itemStyle: { color: '#9c6f78' } },
    { name: '流动比率(倍)', type: 'bar', barMaxWidth: 24, yAxisIndex: 1, data: trend.value?.indicators?.current_ratio?.values || [], itemStyle: { color: '#5b7699', borderRadius: [5, 5, 0, 0] } },
  ],
}))

const peerRadarOption = computed(() => {
  const palette = ['#1e293b', '#5b7699', '#6b9080', '#b58b5a', '#9c6f78']
  const items = peerData.value?.items || []
  return {
    tooltip: {},
    legend: cleanLegend(items.map((i) => peerLegendLabel(i)), { bottom: 0 }),
    radar: {
      center: ['50%', '45%'],
      radius: '60%',
      axisName: { color: '#475569', fontSize: 12 },
      splitLine: { lineStyle: { color: '#e2e8f0' } },
      axisLine: { lineStyle: { color: '#e2e8f0' } },
      splitArea: { areaStyle: { color: ['#ffffff', '#f8fafc'] } },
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
        data: items.map((i, idx) => ({
          name: peerLegendLabel(i),
          value: [
            i.scores.solvency ?? 0,
            i.scores.profitability ?? 0,
            i.scores.operation ?? 0,
            i.scores.growth ?? 0,
            i.scores.cashflow ?? 0,
          ],
          lineStyle: { width: 2, color: palette[idx % palette.length] },
          itemStyle: { color: palette[idx % palette.length] },
          areaStyle: { opacity: 0.08, color: palette[idx % palette.length] },
        })),
      },
    ],
  }
})

const peerScaleOption = computed(() => {
  const items = peerData.value?.items || []
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(15,23,42,0.035)' } },
      formatter: (params) => {
        if (!params?.length) return ''
        const item = items[params[0].dataIndex]
        const title = escapeHtml(item?.label || params[0].axisValue || '')
        const unit = escapeHtml(currencyYiUnit(item?.currency || 'CNY'))
        const lines = params.map(
          (p) => `<div style="display:flex;align-items:center;gap:6px;margin-top:3px"><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${escapeHtml(p.color)}"></span><span style="color:#475569">${escapeHtml(p.seriesName)}：</span><strong style="color:#0f172a">${escapeHtml(p.value ?? '—')} ${unit}</strong></div>`
        )
        return `<div style="font-weight:600;margin-bottom:4px;color:#0f172a">${title}</div>${lines.join('')}`
      },
    },
    legend: cleanLegend(['营业收入', '净利润', '经营现金流']),
    grid: { left: 14, right: 16, top: 42, bottom: 16, containLabel: true },
    xAxis: {
      ...cleanXAxis(items.map((i) => peerAxisLabel(i)), {
        axisLabel: { color: '#334155', fontSize: 12, fontWeight: 500, interval: 0, rotate: 0, margin: 12, lineHeight: 16 },
      }),
      triggerEvent: true,
      _fullLabels: items.map((i) => ({ title: i.label })),
    },
    yAxis: cleanYAxis({ name: peerHasMixedCurrency.value ? '原币种(亿)' : peerSingleYiUnit.value }),
    series: [
      { name: '营业收入', type: 'bar', barMaxWidth: 22, barMinHeight: 4, data: toYi(items.map((i) => i.financials.revenue)), itemStyle: { color: '#334155', borderRadius: [5, 5, 0, 0] } },
      { name: '净利润', type: 'bar', barMaxWidth: 22, barMinHeight: 4, data: toYi(items.map((i) => i.financials.net_profit)), itemStyle: { color: '#6b9080', borderRadius: [5, 5, 0, 0] } },
      { name: '经营现金流', type: 'bar', barMaxWidth: 22, barMinHeight: 4, data: toYi(items.map((i) => i.financials.operating_cash_flow)), itemStyle: { color: '#b58b5a', borderRadius: [5, 5, 0, 0] } },
    ],
  }
})

const trendHighlights = computed(() => {
  const t = trend.value
  if (!t || !t.years?.length) return []
  const lastIdx = t.years.length - 1
  const lastYear = t.years[lastIdx]
  const revCagr = t.indicators?.revenue_cagr_3y?.values?.[lastIdx]
  const npCagr = t.indicators?.net_profit_cagr_3y?.values?.[lastIdx]
  const lastRoe = t.indicators?.roe?.values?.[lastIdx]
  const lastFcf = t.indicators?.free_cash_flow?.values?.[lastIdx]
  const fcfUnit = t.indicators?.free_cash_flow?.unit || trendYiUnit.value
  return [
    {
      label: '覆盖财报区间',
      value: t.years.length > 1 ? `${t.years[0]}–${lastYear}` : `${lastYear} 年`,
      sub: `共 ${t.years.length} 个连续年度数据点`,
    },
    {
      label: '营收 3 年复合增速 (CAGR)',
      value: fmtNum(revCagr, '%'),
      sub: revCagr != null ? `${lastYear - 3}→${lastYear} 年化增速` : '补齐 4 年数据自动计算',
    },
    {
      label: '净利润 3 年复合增速 (CAGR)',
      value: fmtNum(npCagr, '%'),
      sub: npCagr != null ? `${lastYear - 3}→${lastYear} 年化增速` : '补齐 4 年数据自动计算',
    },
    {
      label: `最新 ROE / 自由现金流 (${lastYear})`,
      value: `${fmtNum(lastRoe, '%')} / ${fmtNum(lastFcf, ` ${fcfUnit}`)}`,
      sub: `期间费用率 ${fmtNum(t.indicators?.expense_ratio?.values?.[lastIdx] ?? t.indicators?.period_expense_ratio?.values?.[lastIdx], '%')}`,
    },
  ]
})

const peerDupontOption = computed(() => {
  const items = peerData.value?.items || []
  if (items.length < 2) return null
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(15,23,42,0.035)' } } },
    legend: cleanLegend(['ROE (%)', '销售净利率 (%)', '资产周转率 (次)', '权益乘数 (倍)']),
    grid: { left: 14, right: 16, top: 42, bottom: 16, containLabel: true },
    xAxis: {
      ...cleanXAxis(items.map((i) => peerAxisLabel(i)), {
        axisLabel: { color: '#334155', fontSize: 12, fontWeight: 500, interval: 0, rotate: 0, margin: 12, lineHeight: 16 },
      }),
      triggerEvent: true,
      _fullLabels: items.map((i) => ({ title: i.label })),
    },
    yAxis: [
      cleanYAxis({ name: '%' }),
      cleanYAxis({ name: '次 / 倍', splitLine: { show: false } }),
    ],
    series: [
      { name: 'ROE (%)', type: 'bar', barMaxWidth: 20, yAxisIndex: 0, data: items.map((i) => i.dupont?.roe ?? i.indicators?.roe ?? null), itemStyle: { color: '#1e293b', borderRadius: [5, 5, 0, 0] } },
      { name: '销售净利率 (%)', type: 'bar', barMaxWidth: 20, yAxisIndex: 0, data: items.map((i) => i.dupont?.net_margin ?? i.indicators?.net_margin ?? null), itemStyle: { color: '#5b7699', borderRadius: [5, 5, 0, 0] } },
      { name: '资产周转率 (次)', type: 'line', smooth: true, symbolSize: 6, yAxisIndex: 1, data: items.map((i) => i.dupont?.asset_turnover ?? null), lineStyle: { width: 2.2, color: '#6b9080' }, itemStyle: { color: '#6b9080' } },
      { name: '权益乘数 (倍)', type: 'line', smooth: true, symbolSize: 6, yAxisIndex: 1, data: items.map((i) => i.dupont?.equity_multiplier ?? null), lineStyle: { width: 2.2, type: 'dashed', color: '#b58b5a' }, itemStyle: { color: '#b58b5a' } },
    ],
  }
})

const peerTableRows = [
  { label: '营业收入', dir: 'high', sameCurrencyOnly: true, val: (i) => i.financials.revenue, format: (i) => fmtAmount(i.financials.revenue, i.currency) },
  { label: '净利润', dir: 'high', sameCurrencyOnly: true, val: (i) => i.financials.net_profit, format: (i) => fmtAmount(i.financials.net_profit, i.currency) },
  { label: '经营现金流净额', dir: 'high', sameCurrencyOnly: true, val: (i) => i.financials.operating_cash_flow, format: (i) => fmtAmount(i.financials.operating_cash_flow, i.currency) },
  { label: '自由现金流', dir: 'high', sameCurrencyOnly: true, val: (i) => i.indicators.free_cash_flow, format: (i) => fmtNum(i.indicators.free_cash_flow, ` ${currencyYiUnit(i.currency)}`) },
  { label: '资产总计', dir: null, val: (i) => i.financials.total_assets, format: (i) => fmtAmount(i.financials.total_assets, i.currency) },
  { label: '毛利率', dir: 'high', val: (i) => i.indicators.gross_margin, format: (i) => fmtNum(i.indicators.gross_margin, '%') },
  { label: '销售净利率', dir: 'high', val: (i) => i.indicators.net_margin, format: (i) => fmtNum(i.indicators.net_margin, '%') },
  { label: '期间费用率', dir: 'low', val: (i) => i.indicators.expense_ratio ?? i.indicators.period_expense_ratio, format: (i) => fmtNum(i.indicators.expense_ratio ?? i.indicators.period_expense_ratio, '%') },
  { label: '净资产收益率 (ROE)', dir: 'high', val: (i) => i.indicators.roe, format: (i) => fmtNum(i.indicators.roe, '%') },
  { label: '总资产收益率 (ROA)', dir: 'high', val: (i) => i.indicators.roa, format: (i) => fmtNum(i.indicators.roa, '%') },
  { label: '资产负债率', dir: 'low', val: (i) => i.is_financial_company ? null : i.indicators.debt_ratio, format: (i) => fmtNum(i.indicators.debt_ratio, '%') },
  { label: '流动比率', dir: 'high', val: (i) => i.indicators.current_ratio, format: (i) => fmtNum(i.indicators.current_ratio, ' 倍') },
  { label: '利息保障倍数', dir: 'high', val: (i) => i.indicators.interest_coverage, format: (i) => fmtNum(i.indicators.interest_coverage, ' 倍') },
  { label: '营业收入增长率', dir: 'high', val: (i) => i.indicators.revenue_growth, format: (i) => fmtNum(i.indicators.revenue_growth, '%') },
  { label: '净利润增长率', dir: 'high', val: (i) => i.indicators.net_profit_growth, format: (i) => fmtNum(i.indicators.net_profit_growth, '%') },
  { label: '净利润现金含量', dir: 'high', val: (i) => i.indicators.cash_to_profit, format: (i) => fmtNum(i.indicators.cash_to_profit, ' 倍') },
  { label: '风险信号数', dir: 'low', val: (i) => i.risk_count, format: (i) => `${i.risk_count} 条` },
]

function isBestPeerCell(row, item) {
  if (!row.dir) return false
  if (row.sameCurrencyOnly && peerHasMixedCurrency.value) return false
  const items = peerData.value?.items || []
  const vals = items.map((x) => row.val(x)).filter((v) => typeof v === 'number' && Number.isFinite(v))
  if (vals.length < 2) return false
  const cur = row.val(item)
  if (typeof cur !== 'number' || !Number.isFinite(cur)) return false
  const target = row.dir === 'high' ? Math.max(...vals) : Math.min(...vals)
  // 若全部相等则不高亮，避免无意义全绿
  if (Math.max(...vals) === Math.min(...vals)) return false
  return cur === target
}

async function loadTrend() {
  if (!selectedCode.value) return
  const seq = ++trendSeq
  error.value = ''
  try {
    const res = await getCompanyTrend(selectedCode.value)
    if (seq !== trendSeq) return
    trend.value = res
  } catch (e) {
    if (seq === trendSeq) error.value = e.message
  }
}

async function runPeerCompare() {
  if (pickedIds.value.length < 2) return
  const seq = ++peerSeq
  if (cmpChatAbort) {
    cmpChatAbort.abort()
    cmpChatAbort = null
  }
  error.value = ''
  peerLoading.value = true
  cmpMessages.value = []
  try {
    const res = await compareReports(pickedIds.value)
    if (seq !== peerSeq) return
    peerData.value = res
  } catch (e) {
    if (seq === peerSeq) error.value = e.message
  } finally {
    if (seq === peerSeq) peerLoading.value = false
  }
}

async function onExportCompareXlsx() {
  if (activePeerIds.value.length < 2) return
  error.value = ''
  try {
    await downloadCompareXlsx(activePeerIds.value)
  } catch (e) {
    error.value = e.message
  }
}

// 多财报联合 RAG 问答
const cmpQuestion = ref('')
const cmpLastQuery = ref('')
const cmpMessages = ref([])
const cmpChatLoading = ref(false)
const cmpChatEl = ref(null)
const cmpPresets = [
  '对比所选财报的盈利能力（毛利率、净利率、ROE）及核心原因差异',
  '对比现金流质量与分红/偿债安全边际，哪份表现更稳健？',
  '对比各份财报中管理层提示的主要风险与业务变化',
]
const citeDrawer = ref({ visible: false, reportId: null, page: 1, query: '', title: '' })

function openCite(reportId, page, query = '', title = '') {
  if (!reportId || !page) return
  citeDrawer.value = { visible: true, reportId, page: Number(page), query, title }
}

function renderMd(md) {
  return renderSafeMarkdown(md || '')
}

function clearCmpChat() {
  if (cmpChatAbort) {
    cmpChatAbort.abort()
    cmpChatAbort = null
  }
  cmpChatLoading.value = false
  cmpMessages.value = []
}

function scrollCmpBottom() {
  nextTick(() => {
    if (cmpChatEl.value) cmpChatEl.value.scrollTop = cmpChatEl.value.scrollHeight
  })
}

async function askCompare(q) {
  const text = (q || '').trim()
  if (!text || cmpChatLoading.value || activePeerIds.value.length < 2) return
  cmpQuestion.value = ''
  cmpLastQuery.value = text
  error.value = ''
  const history = cmpMessages.value.filter((m) => m.content).map((m) => ({ role: m.role, content: m.content }))
  cmpMessages.value.push({ role: 'user', content: text })
  const assistantMsg = reactive({ role: 'assistant', content: '', sources: [], streaming: true, query: text })
  cmpMessages.value.push(assistantMsg)
  scrollCmpBottom()
  cmpChatLoading.value = true
  const controller = new AbortController()
  cmpChatAbort = controller
  try {
    await streamCompareChat(activePeerIds.value, text, history, {
      signal: controller.signal,
      onSources: (srcs) => {
        assistantMsg.sources = srcs
        scrollCmpBottom()
      },
      onDelta: (chunk) => {
        assistantMsg.content += chunk
        scrollCmpBottom()
      },
      onDone: () => {
        assistantMsg.streaming = false
      },
    })
  } catch (e) {
    if (e?.name !== 'AbortError') {
      error.value = e.message
    }
    if (!assistantMsg.content) {
      const idx = cmpMessages.value.indexOf(assistantMsg)
      if (idx !== -1) cmpMessages.value.splice(idx, 1)
    }
  } finally {
    assistantMsg.streaming = false
    if (cmpChatAbort === controller) {
      cmpChatAbort = null
      cmpChatLoading.value = false
    }
  }
}

async function applyRouteQuery() {
  if (route.query.code && companies.value.some((c) => c.stock_code === route.query.code)) {
    mode.value = 'trend'
    if (selectedCode.value !== route.query.code) {
      selectedCode.value = route.query.code
      await loadTrend()
    }
  }
  if (route.query.ids) {
    mode.value = 'peer'
    if (doneReports.value.length < 2) return true
    const wanted = Array.from(
      new Set(
        String(route.query.ids)
          .split(',')
          .map((x) => Number(x))
          .filter((id) => doneReports.value.some((r) => r.id === id))
      )
    )
    if (wanted.length >= 2) {
      mode.value = 'peer'
      pickedIds.value = wanted.slice(0, 5)
      await runPeerCompare()
      return true
    }
    if (wanted.length === 1) {
      mode.value = 'peer'
      const anchor = doneReports.value.find((r) => r.id === wanted[0])
      const peers = latestCrossCompanyIds.value.filter((id) => {
        const rep = doneReports.value.find((r) => r.id === id)
        return id !== wanted[0] && (!anchor?.stock_code || rep?.stock_code !== anchor.stock_code)
      })
      const fallback = doneReports.value.map((r) => r.id).filter((id) => id !== wanted[0])
      const merged = [wanted[0], ...(peers.length ? peers : fallback)].slice(0, 4)
      pickedIds.value = merged
      if (pickedIds.value.length >= 2) await runPeerCompare()
      return true
    }
  }
  return false
}

watch(
  () => [route.query.code, route.query.ids],
  () => {
    if (initialized) applyRouteQuery()
  }
)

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
      const handled = await applyRouteQuery()
      if (!handled) {
        if (isInvestor.value && !route.query.code) {
          mode.value = 'peer'
        }
        // 默认智能勾选不同公司的最新一份财报，若只有一家公司则取最新 2~3 年
        pickedIds.value =
          latestCrossCompanyIds.value.length >= 2
            ? [...latestCrossCompanyIds.value]
            : doneReports.value.slice(0, Math.min(3, doneReports.value.length)).map((r) => r.id)
        await runPeerCompare()
      }
    }
    initialized = true
  } catch (e) {
    error.value = e.message
  }
})

onBeforeUnmount(() => {
  if (cmpChatAbort) {
    cmpChatAbort.abort()
    cmpChatAbort = null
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
  border-radius: 8px;
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--text);
  font-size: 13px;
  cursor: pointer;
  transition: all 0.15s var(--ease);
}
.year-pill:hover:not(:disabled) {
  border-color: var(--ink);
  color: var(--ink);
}
.year-pill.checked {
  background: var(--ink);
  border-color: var(--ink);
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
.cmp-chat-box {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px;
  min-height: 180px;
  max-height: 460px;
  overflow-y: auto;
  background: #f9fafb;
}
.cmp-msg {
  display: flex;
  margin-bottom: 12px;
}
.cmp-msg.user {
  justify-content: flex-end;
}
.cmp-bubble {
  max-width: 86%;
  padding: 10px 14px;
  border-radius: 10px;
  background: #fff;
  border: 1px solid var(--border);
  font-size: 14px;
}
.cmp-msg.user .cmp-bubble {
  background: var(--ink);
  color: #fff;
  border-color: var(--ink);
}
.chat-user-text {
  color: #ffffff;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.6;
}
.cmp-chat-input {
  flex: 1;
  min-width: 0;
  height: 42px;
  padding: 0 14px;
  border: 1px solid var(--border-strong);
  border-radius: 10px;
  font-size: 14px;
}
.cmp-sources {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--border);
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
.cite-chip {
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 12px;
  cursor: pointer;
}
.cite-chip:hover {
  background: #dbeafe;
}
.best-cell {
  background: rgba(5, 150, 105, 0.06);
  color: #047857;
  font-weight: 600;
}
.best-dot {
  margin-left: 3px;
  font-size: 10px;
  color: #059669;
  vertical-align: 1px;
}
.peer-verdict-card {
  border-color: var(--border-strong);
  background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
}
.pv-headline {
  margin: 0 0 12px;
  font-size: 14.5px;
  font-weight: 600;
  color: var(--text);
  line-height: 1.6;
}
.pv-awards {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}
.pv-award-box {
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 12px;
}
.pv-award-winner {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text);
  margin-top: 3px;
}
.pv-award-val {
  font-size: 12.5px;
  font-weight: 600;
  color: #047857;
  margin-top: 2px;
  font-variant-numeric: tabular-nums;
}
.pv-guides {
  margin: 0;
  padding-left: 18px;
  font-size: 13px;
  line-height: 1.7;
  color: var(--text-secondary);
}
@media (max-width: 900px) {
  .pv-awards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 560px) {
  .pv-awards {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 768px) {
  .cmp-bubble {
    max-width: 94%;
    font-size: 13.5px;
  }
  .year-pill {
    min-height: 34px;
    padding: 6px 12px;
  }
}
</style>

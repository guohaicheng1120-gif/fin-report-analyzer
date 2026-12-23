<template>
  <div>
    <div style="margin-bottom:14px" class="no-print">
      <router-link to="/">← 返回财报列表</router-link>
    </div>

    <div v-if="error" class="alert alert-error">{{ error }}</div>
    <div v-if="!report" class="card muted">加载中…</div>

    <template v-else>
      <!-- 头部摘要 -->
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap">
          <div>
            <h1 style="margin:0;font-size:22px">
              {{ report.company_name || report.filename }}
              <span v-if="report.stock_code" class="muted" style="font-weight:400">({{ report.stock_code }})</span>
              <span v-if="report.year" class="badge badge-done" style="margin-left:8px;vertical-align:middle">{{ report.year }} 财报</span>
            </h1>
            <div class="muted" style="margin-top:6px">
              {{ report.full_name || report.filename }}
              <span v-if="report.page_count"> · {{ report.page_count }} 页</span>
              <span v-if="report.unit"> · 原文单位：{{ report.unit }}</span>
              <span v-if="report.parse_seconds != null"> · 解析耗时：{{ report.parse_seconds }}s</span>
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap" class="no-print">
            <router-link v-if="report.stock_code" :to="{ path: '/compare', query: { code: report.stock_code } }" class="btn">
              多年度对比
            </router-link>
            <button v-if="report.status === 'done'" class="btn" @click="onExportCsv">导出 Excel(CSV)</button>
            <button v-if="report.status === 'done'" class="btn" @click="onExportMd">导出报告(.md)</button>
            <button v-if="report.status === 'done'" class="btn" @click="onPrint">打印 / PDF</button>
            <button class="btn btn-primary" :disabled="report.status !== 'done'" @click="onReanalyze">
              重新生成分析报告
            </button>
          </div>
        </div>
      </div>

      <div v-if="report.status !== 'done'" class="alert alert-info">
        当前状态：<strong>{{ report.progress }}</strong>（{{ report.status }}），页面将自动刷新…
      </div>

      <template v-else>
        <!-- 标签栏 -->
        <div class="tabs no-print">
          <button
            v-for="t in tabs"
            :key="t.key"
            class="tab-btn"
            :class="{ active: activeTab === t.key }"
            @click="activeTab = t.key"
          >
            {{ t.label }}
          </button>
        </div>

        <!-- Tab 1: 概览与风险 -->
        <div v-if="activeTab === 'overview'">
          <div class="grid-4" style="margin-bottom:20px">
            <div class="kpi-card" v-for="k in kpis" :key="k.label">
              <div class="kpi-label">{{ k.label }}</div>
              <div class="kpi-value">{{ k.value }}</div>
              <div class="kpi-sub">{{ k.sub }}</div>
            </div>
          </div>

          <div class="grid-2">
            <div class="card">
              <div class="card-title">五维综合能力雷达图</div>
              <EChartBox :option="radarOption" height="320px" />
            </div>

            <div class="card">
              <div class="card-title">风险信号与数据校验</div>
              <div style="margin-bottom:14px">
                <div class="muted" style="margin-bottom:6px">会计恒等式校验</div>
                <div v-for="c in checks" :key="c.name" style="margin-bottom:4px;font-size:13px">
                  <span v-if="c.passed === true" style="color:var(--success)">✔</span>
                  <span v-else-if="c.passed === false" style="color:var(--danger)">✘</span>
                  <span v-else class="muted">—</span>
                  {{ c.name }}
                </div>
              </div>
              <div class="muted" style="margin-bottom:8px">风险提示（{{ risks.length }}）</div>
              <div v-if="!risks.length" class="muted">未识别出明显财务风险信号。</div>
              <div v-for="(r, idx) in risks" :key="idx" style="padding:8px 0;border-top:1px solid var(--border)">
                <span class="badge" :class="`badge-${r.level}`" style="margin-right:6px">
                  {{ levelMap[r.level] || r.level }}
                </span>
                <strong>{{ r.title }}</strong>
                <div class="muted" style="margin-top:2px">{{ r.detail }}</div>
              </div>
            </div>
          </div>
        </div>

        <!-- Tab 2: 财务数据 -->
        <div v-if="activeTab === 'financials'">
          <div class="card" v-for="st in statements" :key="st.key">
            <div class="card-title">
              <span>{{ st.label }}</span>
              <span class="muted" v-if="sections[st.key]?.length">原文第 {{ sections[st.key].join(', ') }} 页</span>
            </div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>科目名称</th>
                    <th class="num">本期金额</th>
                    <th class="num">上期金额</th>
                    <th class="num">同比变化</th>
                    <th>提取来源</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in st.items" :key="item.key">
                    <td>{{ item.name }}</td>
                    <td class="num">{{ fmtAmount(item.current) }}</td>
                    <td class="num">{{ fmtAmount(item.previous) }}</td>
                    <td class="num" :class="yoyClass(item.current, item.previous)">{{ fmtYoY(item.current, item.previous) }}</td>
                    <td class="muted">{{ sourceMap[item.source] || item.source || '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <!-- Tab 3: 财务指标 -->
        <div v-if="activeTab === 'indicators'">
          <div class="card">
            <div class="card-title">核心盈利与偿债指标对比（本期 vs 上期）</div>
            <EChartBox :option="indicatorBarOption" height="300px" />
          </div>
          <div class="card">
            <div class="card-title" style="flex-wrap:wrap">
              <span>全部财务指标（{{ filteredIndicators.length }} 项）</span>
              <div class="pill-group">
                <button
                  v-for="c in categoryFilters"
                  :key="c.key"
                  class="pill-btn"
                  :class="{ active: categoryFilter === c.key }"
                  @click="categoryFilter = c.key"
                >
                  {{ c.label }}
                </button>
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>类别</th>
                    <th>指标名称</th>
                    <th class="num">本期</th>
                    <th class="num">上期</th>
                    <th>计算公式</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in filteredIndicators" :key="row.key">
                    <td><span class="badge badge-low">{{ row.category_name }}</span></td>
                    <td><strong>{{ row.name }}</strong></td>
                    <td class="num">{{ fmtNum(row.value, row.unit) }}</td>
                    <td class="num">{{ fmtNum(row.previous, row.unit) }}</td>
                    <td class="muted">{{ row.formula }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <!-- Tab 4: 智能分析报告 -->
        <div v-if="activeTab === 'analysis'" class="card">
          <div class="markdown-body" v-html="analysisHtml"></div>
        </div>

        <!-- Tab 5: 财报问答 (RAG 流式) -->
        <div v-if="activeTab === 'chat'" class="card">
          <div class="card-title">
            <span>财报智能问答（BM25 检索增强 + SSE 流式输出）</span>
            <button v-if="messages.length" class="btn btn-sm" @click="messages = []">清空对话</button>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px">
            <button
              v-for="q in presetQuestions"
              :key="q"
              class="btn btn-sm"
              @click="askQuestion(q)"
              :disabled="chatLoading"
            >
              {{ q }}
            </button>
          </div>
          <div ref="chatBoxEl" class="chat-box">
            <div v-if="!messages.length" class="muted" style="text-align:center;padding:36px 0">
              可以针对年报中的主营业务、研发投入、风险因素、现金流变化等进行提问。
            </div>
            <div v-for="(m, idx) in messages" :key="idx" class="chat-msg" :class="m.role">
              <div class="chat-bubble">
                <div v-if="m.content" class="markdown-body" v-html="renderMd(m.content)"></div>
                <div v-else-if="m.streaming" class="muted">正在检索年报并生成回答…</div>
                <details v-if="m.sources && m.sources.length" style="margin-top:8px;font-size:12px">
                  <summary class="muted" style="cursor:pointer">查看引用原文（{{ m.sources.length }} 条）</summary>
                  <div v-for="(s, si) in m.sources" :key="si" class="source-item">
                    <strong>第 {{ s.page }} 页</strong>（相关度 {{ s.score }}）：{{ s.content }}
                  </div>
                </details>
              </div>
            </div>
          </div>
          <form @submit.prevent="askQuestion(question)" style="display:flex;gap:10px;margin-top:12px">
            <input
              v-model="question"
              type="text"
              placeholder="输入关于该财报的问题，按回车发送…"
              class="chat-input"
              :disabled="chatLoading"
            />
            <button type="submit" class="btn btn-primary" :disabled="chatLoading || !question.trim()">
              {{ chatLoading ? '生成中…' : '发送' }}
            </button>
          </form>
        </div>
      </template>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { marked } from 'marked'
import { downloadExport, getReport, reanalyzeReport, streamChatWithReport } from '../api/client'
import EChartBox from '../components/EChartBox.vue'
import { fmtAmount, fmtNum, fmtYoY } from '../utils/format'

const route = useRoute()
const report = ref(null)
const error = ref('')
const activeTab = ref('overview')
const categoryFilter = ref('all')
const chatBoxEl = ref(null)
let timer = null

const tabs = [
  { key: 'overview', label: '概览与风险' },
  { key: 'financials', label: '财务数据' },
  { key: 'indicators', label: '财务指标' },
  { key: 'analysis', label: '智能分析报告' },
  { key: 'chat', label: '财报问答 (RAG)' },
]

const categoryFilters = [
  { key: 'all', label: '全部' },
  { key: 'solvency', label: '偿债能力' },
  { key: 'profitability', label: '盈利能力' },
  { key: 'operation', label: '营运能力' },
  { key: 'growth', label: '成长能力' },
  { key: 'cashflow', label: '现金流量' },
]

const levelMap = { high: '高风险', medium: '中风险', low: '提示' }
const sourceMap = {
  text: '文本行解析',
  table: '表格解析',
  derived: '公式推导',
  llm: '大模型补全',
}

const finItems = computed(() => report.value?.financials?.items || {})
const sections = computed(() => report.value?.financials?.sections || {})
const checks = computed(() => report.value?.financials?.checks || [])
const indicatorRows = computed(() => report.value?.indicators?.items || [])
const filteredIndicators = computed(() =>
  categoryFilter.value === 'all'
    ? indicatorRows.value
    : indicatorRows.value.filter((r) => r.category === categoryFilter.value)
)
const scores = computed(() => report.value?.indicators?.scores || {})
const risks = computed(() => report.value?.risks || [])

function yoyClass(cur, prev) {
  if (cur == null || prev == null || prev === 0) return ''
  return cur >= prev ? 'trend-up' : 'trend-down'
}

const kpis = computed(() => {
  const f = finItems.value
  const byKey = Object.fromEntries(indicatorRows.value.map((r) => [r.key, r]))
  return [
    {
      label: '营业收入',
      value: fmtAmount(f.revenue?.current),
      sub: `同比 ${fmtYoY(f.revenue?.current, f.revenue?.previous)}`,
    },
    {
      label: '归母净利润',
      value: fmtAmount(f.parent_net_profit?.current ?? f.net_profit?.current),
      sub: `同比 ${fmtYoY(f.parent_net_profit?.current ?? f.net_profit?.current, f.parent_net_profit?.previous ?? f.net_profit?.previous)}`,
    },
    {
      label: '经营现金流净额',
      value: fmtAmount(f.operating_cash_flow?.current),
      sub: `净利润现金含量 ${fmtNum(byKey.cash_to_profit?.value, '倍')}`,
    },
    {
      label: 'ROE / 资产负债率',
      value: `${fmtNum(byKey.roe?.value, '%')} / ${fmtNum(byKey.debt_ratio?.value, '%')}`,
      sub: `毛利率 ${fmtNum(byKey.gross_margin?.value, '%')}`,
    },
  ]
})

const statements = computed(() => {
  const all = Object.entries(finItems.value).map(([key, val]) => ({ key, ...val }))
  return [
    { key: 'balance', label: '合并资产负债表', items: all.filter((i) => i.statement === 'balance') },
    { key: 'income', label: '合并利润表', items: all.filter((i) => i.statement === 'income') },
    { key: 'cashflow', label: '合并现金流量表', items: all.filter((i) => i.statement === 'cashflow') },
  ]
})

const radarOption = computed(() => ({
  tooltip: {},
  radar: {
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
      data: [
        {
          name: report.value?.company_name || '综合评分',
          value: [
            scores.value.solvency ?? 0,
            scores.value.profitability ?? 0,
            scores.value.operation ?? 0,
            scores.value.growth ?? 0,
            scores.value.cashflow ?? 0,
          ],
          areaStyle: { color: 'rgba(37, 99, 235, 0.2)' },
          lineStyle: { color: '#2563eb' },
        },
      ],
    },
  ],
}))

const indicatorBarOption = computed(() => {
  const keys = ['gross_margin', 'net_margin', 'roe', 'roa', 'debt_ratio']
  const byKey = Object.fromEntries(indicatorRows.value.map((r) => [r.key, r]))
  const picked = keys.map((k) => byKey[k]).filter(Boolean)
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: ['本期 (%)', '上期 (%)'] },
    xAxis: { type: 'category', data: picked.map((r) => r.name) },
    yAxis: { type: 'value', axisLabel: { formatter: '{value}%' } },
    series: [
      { name: '本期 (%)', type: 'bar', data: picked.map((r) => r.value), itemStyle: { color: '#2563eb', borderRadius: [4, 4, 0, 0] } },
      { name: '上期 (%)', type: 'bar', data: picked.map((r) => r.previous), itemStyle: { color: '#93c5fd', borderRadius: [4, 4, 0, 0] } },
    ],
  }
})

function renderMd(md) {
  return marked.parse(md || '')
}

const analysisHtml = computed(() => renderMd(report.value?.analysis))

// RAG 流式问答
const question = ref('')
const messages = ref([])
const chatLoading = ref(false)
const presetQuestions = [
  '公司的主营业务和核心产品是什么？',
  '本期营业收入和净利润变化的主要原因是什么？',
  '公司研发投入和未来发展战略如何？',
  '年报中提示了哪些主要经营风险？',
]

function scrollChatBottom() {
  nextTick(() => {
    if (chatBoxEl.value) {
      chatBoxEl.value.scrollTop = chatBoxEl.value.scrollHeight
    }
  })
}

async function askQuestion(q) {
  const text = (q || '').trim()
  if (!text || chatLoading.value) return
  question.value = ''
  error.value = ''
  const history = messages.value.filter((m) => m.content).map((m) => ({ role: m.role, content: m.content }))
  messages.value.push({ role: 'user', content: text })
  const assistantMsg = { role: 'assistant', content: '', sources: [], streaming: true }
  messages.value.push(assistantMsg)
  scrollChatBottom()
  chatLoading.value = true
  try {
    await streamChatWithReport(route.params.id, text, history, {
      onSources: (srcs) => {
        assistantMsg.sources = srcs
        scrollChatBottom()
      },
      onDelta: (chunk) => {
        assistantMsg.content += chunk
        scrollChatBottom()
      },
      onDone: () => {
        assistantMsg.streaming = false
      },
    })
  } catch (e) {
    error.value = e.message
    if (!assistantMsg.content) messages.value.pop()
  } finally {
    assistantMsg.streaming = false
    chatLoading.value = false
  }
}

async function onExportMd() {
  error.value = ''
  try {
    const name = `${report.value.company_name || '财报'}_${report.value.year || ''}_智能分析报告.md`
    await downloadExport(route.params.id, 'markdown', name)
  } catch (e) {
    error.value = e.message
  }
}

async function onExportCsv() {
  error.value = ''
  try {
    const name = `${report.value.company_name || '财报'}_${report.value.year || ''}_财务数据与指标.csv`
    await downloadExport(route.params.id, 'csv', name)
  } catch (e) {
    error.value = e.message
  }
}

function onPrint() {
  window.print()
}

async function load() {
  try {
    report.value = await getReport(route.params.id)
    const busy = report.value.status === 'pending' || report.value.status === 'processing'
    if (busy && !timer) {
      timer = setInterval(load, 2500)
    } else if (!busy && timer) {
      clearInterval(timer)
      timer = null
    }
  } catch (e) {
    error.value = e.message
  }
}

async function onReanalyze() {
  error.value = ''
  try {
    await reanalyzeReport(route.params.id)
    await load()
  } catch (e) {
    error.value = e.message
  }
}

onMounted(load)
onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})
</script>

<style scoped>
.chat-box {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px;
  min-height: 280px;
  max-height: 540px;
  overflow-y: auto;
  background: #f9fafb;
}
.chat-msg {
  display: flex;
  margin-bottom: 12px;
}
.chat-msg.user {
  justify-content: flex-end;
}
.chat-bubble {
  max-width: 82%;
  padding: 10px 14px;
  border-radius: 10px;
  background: #fff;
  border: 1px solid var(--border);
  font-size: 14px;
}
.chat-msg.user .chat-bubble {
  background: var(--primary);
  color: #fff;
  border-color: var(--primary);
}
.chat-input {
  flex: 1;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 14px;
}
.source-item {
  margin-top: 6px;
  padding: 6px 8px;
  background: #f8fafc;
  border-left: 2px solid #cbd5e1;
  color: var(--muted);
}
</style>

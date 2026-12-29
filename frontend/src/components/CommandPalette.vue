<template>
  <Transition name="modal-soft">
    <div v-if="open" class="cmd-mask" @click.self="close" role="dialog" aria-modal="true" aria-label="快捷指令面板">
      <div class="cmd-dialog modal-card">
        <div class="cmd-search-bar">
          <svg class="cmd-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="11" cy="11" r="7" />
            <path d="m20 20-3.5-3.5" />
          </svg>
          <input
            ref="inputEl"
            v-model.trim="query"
            type="text"
            class="cmd-input"
            placeholder="搜索已上传公司 / 代码 / 年份，或切换模式与页面…"
            @keydown.down.prevent="move(1)"
            @keydown.up.prevent="move(-1)"
            @keydown.enter.prevent="runActive"
            @keydown.esc.prevent="close"
          />
          <kbd class="cmd-kbd">ESC</kbd>
        </div>

        <div class="cmd-list" ref="listEl">
          <div v-if="!flatItems.length" class="cmd-empty">
            未找到匹配「{{ query }}」的财报或指令，可尝试输入公司简称、股票代码或模式名。
          </div>

          <template v-for="group in groupedItems" :key="group.title">
            <div class="cmd-group-title">{{ group.title }}</div>
            <button
              v-for="item in group.items"
              :key="item.id"
              type="button"
              class="cmd-item"
              :class="{ active: item._idx === activeIdx }"
              @mouseenter="activeIdx = item._idx"
              @click="execute(item)"
            >
              <span class="cmd-item-dot" :class="item.dotClass || 'dot-slate'"></span>
              <span class="cmd-item-main">
                <span class="cmd-item-label">{{ item.label }}</span>
                <span v-if="item.sub" class="cmd-item-sub">{{ item.sub }}</span>
              </span>
              <span v-if="item.badge" class="cmd-item-badge">{{ item.badge }}</span>
            </button>
          </template>
        </div>

        <div class="cmd-footer">
          <span><kbd>↑</kbd> <kbd>↓</kbd> 选择</span>
          <span><kbd>Enter</kbd> 直达</span>
          <span><kbd>Ctrl</kbd>+<kbd>K</kbd> 随时唤起</span>
        </div>
      </div>
    </div>
  </Transition>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { listReports } from '../api/client'
import { useViewMode } from '../composables/useViewMode'

const props = defineProps({
  open: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'open-profile', 'mode-changed'])

const router = useRouter()
const { viewMode, viewModes, setViewMode } = useViewMode()
const inputEl = ref(null)
const listEl = ref(null)
const query = ref('')
const activeIdx = ref(0)
const reportsCache = ref([])
let lastLoadedAt = 0

async function ensureReports() {
  try {
    const res = await listReports({ status: 'done' })
    reportsCache.value = Array.isArray(res) ? res : res?.items || []
    lastLoadedAt = Date.now()
  } catch {
    // 静默忽略网络异常，仍可使用导航和模式切换
  }
}

watch(
  () => props.open,
  async (val) => {
    if (val) {
      query.value = ''
      activeIdx.value = 0
      ensureReports()
      await nextTick()
      inputEl.value?.focus()
    }
  }
)

const modeDotMap = {
  pro: 'dot-slate',
  retail: 'dot-green',
  investor: 'dot-blue',
  risk: 'dot-red',
}

const groupedItems = computed(() => {
  const q = query.value.toLowerCase()
  const match = (text) => !q || String(text || '').toLowerCase().includes(q)
  const groups = []
  let idx = 0

  // 1. 已解析财报直达
  const doneReports = reportsCache.value
    .filter((r) => r.status === 'done')
    .filter((r) => match(`${r.company_name || ''} ${r.stock_code || ''} ${r.year || ''} ${r.filename || ''}`))
    .slice(0, q ? 12 : 6)
    .map((r) => ({
      id: `rep-${r.id}`,
      label: `${r.company_name || r.filename}${r.year ? ` (${r.year}年报)` : ''}`,
      sub: `${r.stock_code || '未识别代码'} · 点击进入财报深度工作台`,
      badge: '直达研报',
      dotClass: 'dot-blue',
      action: () => router.push(`/reports/${r.id}`),
      _idx: idx++,
    }))
  if (doneReports.length) {
    groups.push({ title: '已解析财报直达', items: doneReports })
  }

  // 2. 多角色分析视角切换
  const modeItems = viewModes
    .filter((m) => match(`${m.short} ${m.label} ${m.audience} ${m.tagline}`))
    .map((m) => ({
      id: `mode-${m.key}`,
      label: `切换至「${m.label}」`,
      sub: m.audience,
      badge: viewMode.value === m.key ? '当前' : m.short,
      dotClass: modeDotMap[m.key] || 'dot-slate',
      action: () => {
        setViewMode(m.key)
        emit('mode-changed', m)
      },
      _idx: idx++,
    }))
  if (modeItems.length) {
    groups.push({ title: '切换决策视角模式', items: modeItems })
  }

  // 3. 页面与功能导航
  const navBase = [
    { id: 'nav-home', label: '财报管理与导入中心', sub: '巨潮 A 股 / 美股 SEC / 本地 PDF 上传', badge: '首页', action: () => router.push('/') },
    { id: 'nav-dash', label: '总览数据大屏', sub: '四象限决策矩阵、ROE 排行与任务日志', badge: '大屏', action: () => router.push('/dashboard') },
    { id: 'nav-cmp', label: '趋势与同业横向对比', sub: '多年度走势 + 2~5 家公司 PK 裁判 + 联合 RAG', badge: '对比', action: () => router.push('/compare') },
    { id: 'nav-prof', label: '打开个人中心', sub: '查看用户 ID、更换头像或修改密码', badge: '账号', action: () => emit('open-profile') },
  ]
  const navItems = navBase
    .filter((n) => match(`${n.label} ${n.sub} ${n.badge}`))
    .map((n) => ({ ...n, dotClass: 'dot-slate', _idx: idx++ }))
  if (navItems.length) {
    groups.push({ title: '工作台导航', items: navItems })
  }

  return groups
})

const flatItems = computed(() => groupedItems.value.flatMap((g) => g.items))

watch(query, () => {
  activeIdx.value = 0
})

function move(delta) {
  const len = flatItems.value.length
  if (!len) return
  activeIdx.value = (activeIdx.value + delta + len) % len
  nextTick(() => {
    const activeEl = listEl.value?.querySelector('.cmd-item.active')
    activeEl?.scrollIntoView({ block: 'nearest' })
  })
}

function execute(item) {
  emit('close')
  item.action()
}

function runActive() {
  const item = flatItems.value[activeIdx.value]
  if (item) execute(item)
}

function close() {
  emit('close')
}
</script>

<style scoped>
.cmd-mask {
  position: fixed;
  inset: 0;
  z-index: 1300;
  background: rgba(9, 13, 22, 0.44);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: min(14vh, 110px) 16px 24px;
}

.cmd-dialog {
  width: 100%;
  max-width: 560px;
  background: rgba(255, 255, 255, 0.94);
  backdrop-filter: blur(22px) saturate(180%);
  -webkit-backdrop-filter: blur(22px) saturate(180%);
  border: 1px solid rgba(15, 23, 42, 0.12);
  border-radius: 18px;
  box-shadow: 0 28px 60px -16px rgba(15, 23, 42, 0.28), 0 0 0 1px rgba(255, 255, 255, 0.6) inset;
  overflow: hidden;
}

.cmd-search-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--border);
}

.cmd-icon {
  color: var(--muted);
  flex-shrink: 0;
}

.cmd-input {
  flex: 1;
  border: none !important;
  outline: none !important;
  box-shadow: none !important;
  background: transparent !important;
  font-size: 14.5px;
  color: var(--text);
  padding: 0;
}

.cmd-kbd {
  font-family: "JetBrains Mono", monospace;
  font-size: 10.5px;
  color: var(--muted);
  background: var(--surface-subtle);
  border: 1px solid var(--border-strong);
  border-radius: 5px;
  padding: 2px 6px;
}

.cmd-list {
  max-height: 360px;
  overflow-y: auto;
  padding: 8px;
}

.cmd-group-title {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--muted);
  padding: 8px 10px 4px;
}

.cmd-item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 9px 11px;
  border: none;
  border-radius: 10px;
  background: transparent;
  color: var(--text);
  cursor: pointer;
  text-align: left;
  transition: background 0.14s var(--ease), transform 0.14s var(--ease);
}

.cmd-item.active {
  background: rgba(15, 23, 42, 0.06);
}

.cmd-item-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}
.dot-slate { background: #334155; }
.dot-blue { background: #2563eb; }
.dot-green { background: #059669; }
.dot-red { background: #dc2626; }

.cmd-item-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.cmd-item-label {
  font-size: 13.5px;
  font-weight: 500;
  color: var(--text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.cmd-item-sub {
  font-size: 11.5px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.cmd-item-badge {
  font-size: 11px;
  color: var(--text-secondary);
  background: rgba(15, 23, 42, 0.05);
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 2px 7px;
  white-space: nowrap;
}

.cmd-empty {
  text-align: center;
  color: var(--muted);
  font-size: 13px;
  padding: 28px 14px;
}

.cmd-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 14px;
  padding: 9px 16px;
  border-top: 1px solid var(--border);
  background: var(--surface-subtle);
  font-size: 11.5px;
  color: var(--muted);
}

.cmd-footer kbd {
  font-family: "JetBrains Mono", monospace;
  font-size: 10.5px;
  background: #ffffff;
  border: 1px solid var(--border-strong);
  border-radius: 4px;
  padding: 1px 5px;
  color: var(--text-secondary);
}
</style>

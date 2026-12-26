import { computed, ref } from 'vue'

export const VIEW_MODES = [
  {
    key: 'pro',
    short: '专业',
    label: '专业投研模式',
    badge: '默认 · 答辩全量',
    tagline: '全量三大表、18项指标、杜邦树、Altman Z″、DCF 建模与原文溯源（默认核心视图）',
    defaultTab: 'overview',
    perspective: 'investor',
  },
  {
    key: 'retail',
    short: '通俗',
    label: '大众选股模式',
    badge: '白话筛选',
    tagline: '白话三问速读 + 基本面条件筛选与红绿灯排雷（基于公开财报量化，不构成投资建议）',
    defaultTab: 'overview',
    perspective: 'investor',
  },
  {
    key: 'investor',
    short: '尽调',
    label: '机构尽调模式',
    badge: '战略寻标',
    tagline: '聚焦商业模式护城河、产业链上下游、盈利可持续性与多标的横向优选',
    defaultTab: 'business',
    perspective: 'growth',
  },
  {
    key: 'risk',
    short: '风控',
    label: '风控信贷模式',
    badge: '信用排雷',
    tagline: '聚焦 Altman Z″ 破产预警、偿债安全垫、现金流造血与关联交易核查',
    defaultTab: 'overview',
    perspective: 'credit',
  },
]

const STORAGE_KEY = 'chengsight_view_mode'
const validKeys = new Set(VIEW_MODES.map((m) => m.key))

function loadInitialMode() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved && validKeys.has(saved)) return saved
  } catch {
    // 忽略隐私模式存储限制
  }
  return 'pro'
}

const currentMode = ref(loadInitialMode())

export function useViewMode() {
  const modeInfo = computed(
    () => VIEW_MODES.find((m) => m.key === currentMode.value) || VIEW_MODES[0]
  )

  function setViewMode(key) {
    if (!validKeys.has(key)) return
    currentMode.value = key
    try {
      localStorage.setItem(STORAGE_KEY, key)
    } catch {
      // 忽略存储异常
    }
  }

  return {
    viewMode: currentMode,
    modeInfo,
    viewModes: VIEW_MODES,
    setViewMode,
    isPro: computed(() => currentMode.value === 'pro'),
    isRetail: computed(() => currentMode.value === 'retail'),
    isInvestor: computed(() => currentMode.value === 'investor'),
    isRisk: computed(() => currentMode.value === 'risk'),
  }
}

import { computed, ref } from 'vue'

export const VIEW_MODES = [
  {
    key: 'pro',
    short: '专业',
    label: '专业投研模式',
    audience: '财经师生 · 专业研究员',
    badge: '默认 · 答辩全量',
    tagline: '完整三大表、30 项实算核验、杜邦树、Altman Z″、DCF 建模与原文溯源（默认核心视图）',
    defaultTab: 'overview',
    perspective: 'investor',
  },
  {
    key: 'retail',
    short: '小白',
    label: '小白选股决策模式',
    audience: '普通散户 · 理财新手',
    badge: '决策直达',
    tagline: '把复杂财报翻译成「红绿灯建议 + 投 10 万大白话账本 + 买前加分/避坑项」，帮你看懂值不值得关注',
    defaultTab: 'overview',
    perspective: 'plain',
  },
  {
    key: 'investor',
    short: '尽调',
    label: '机构尽调寻标模式',
    audience: '产业投资人 · 商业合作方',
    badge: '立项寻标',
    tagline: '聚焦「立项推进建议 + 盈利护城河 × 成长矩阵 + 产业链与关联方治理」，快速筛出优质合作/投资标的',
    defaultTab: 'business',
    perspective: 'growth',
  },
  {
    key: 'risk',
    short: '风控',
    label: '信贷风控排雷模式',
    audience: '银行信贷 · 供应链授信',
    badge: '授信审查',
    tagline: '聚焦「授信准入结论 + 五道偿债安全底线 + 杠杆/现金流排雷矩阵」，提前识别暴雷与违约隐患',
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

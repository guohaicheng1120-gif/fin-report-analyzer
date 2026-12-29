<template>
  <Teleport to="body">
    <Transition name="drawer-soft">
      <div v-if="visible" class="pdf-drawer-backdrop" @click.self="close">
        <aside class="pdf-drawer" role="dialog" aria-label="PDF 原文溯源预览">
        <div class="pdf-drawer-header">
          <div>
            <div class="pdf-drawer-title">
              原文溯源核验
              <span v-if="title" class="muted" style="font-weight:400;font-size:13px"> · {{ title }}</span>
            </div>
            <div class="muted" style="font-size:12px;margin-top:2px">
              第 <strong>{{ currentPage }}</strong> 页<span v-if="pageCount"> / 共 {{ pageCount }} 页</span>
              <span v-if="preview?.match_count > 0" class="hl-badge">
                荧光标注 {{ preview.match_count }} 处
              </span>
            </div>
          </div>
          <button type="button" class="btn btn-sm" @click="close">关闭 ✕</button>
        </div>

        <div class="pdf-drawer-toolbar">
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
            <button type="button" class="btn btn-sm" :disabled="loading || currentPage <= 1" @click="goPage(currentPage - 1)">
              ‹ 上一页
            </button>
            <input
              v-model.number="jumpInput"
              type="number"
              min="1"
              :max="pageCount || 9999"
              class="page-jump-input"
              @keyup.enter="goPage(jumpInput)"
            />
            <button type="button" class="btn btn-sm" :disabled="loading || (pageCount && currentPage >= pageCount)" @click="goPage(currentPage + 1)">
              下一页 ›
            </button>
          </div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
            <div v-if="!preview?.is_text_only" class="pill-group">
              <button type="button" class="pill-btn" :class="{ active: viewMode === 'image' }" @click="viewMode = 'image'">
                原件扫描图
              </button>
              <button type="button" class="pill-btn" :class="{ active: viewMode === 'text' }" @click="viewMode = 'text'">
                提取文本
              </button>
            </div>
            <a
              v-if="preview?.sec_url"
              :href="preview.sec_url"
              target="_blank"
              rel="noopener noreferrer"
              class="btn btn-sm"
            >
              SEC 官网原文 ↗
            </a>
            <button v-else type="button" class="btn btn-sm" @click="onOpenOriginal">打开原 PDF</button>
          </div>
        </div>

        <div class="pdf-drawer-search">
          <input
            v-model="kwInput"
            type="text"
            class="search-input"
            style="flex:1;padding:6px 10px;font-size:13px"
            placeholder="输入页内高亮关键词（如：营业收入、关联交易）…"
            @keyup.enter="loadPage"
          />
          <button type="button" class="btn btn-sm btn-primary" :disabled="loading" @click="loadPage">高亮定位</button>
        </div>

        <div class="pdf-drawer-body">
          <div v-if="loading" class="pdf-loading">
            正在高清渲染第 {{ currentPage }} 页原文影像…
          </div>
          <div v-else-if="err" class="alert alert-error">{{ err }}</div>
          <template v-else-if="preview">
            <div
              v-if="viewMode === 'image' && preview.image_data_url"
              class="pdf-img-wrap"
              :class="{ zoomed: imgZoomed }"
              :title="imgZoomed ? '点击还原默认尺寸' : '点击放大高清查看细节'"
              @click="imgZoomed = !imgZoomed"
            >
              <img :src="preview.image_data_url" :alt="`第 ${currentPage} 页`" class="pdf-page-img" />
            </div>
            <pre v-else class="pdf-text-box" v-html="highlightedTextHtml"></pre>
          </template>
        </div>
      </aside>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getReportPagePreview, openReportPdf } from '../api/client'
import { escapeHtml } from '../utils/sanitize'

const props = defineProps({
  visible: { type: Boolean, default: false },
  reportId: { type: [Number, String], default: null },
  page: { type: Number, default: 1 },
  query: { type: String, default: '' },
  title: { type: String, default: '' },
})
const emit = defineEmits(['close'])

const currentPage = ref(1)
const jumpInput = ref(1)
const pageCount = ref(0)
const kwInput = ref('')
const viewMode = ref('image')
const loading = ref(false)
const err = ref('')
const preview = ref(null)
const imgZoomed = ref(false)
let loadSeq = 0
let lastReportId = null

const highlightedTextHtml = computed(() => {
  const raw = preview.value?.text || '（该页未提取到纯文本，请切换原件扫描图查看）'
  const rawList = []
  const kw = (kwInput.value || '').trim()
  if (kw && kw.length >= 2) {
    kw.split(/[\s,，、/]+/).forEach((t) => {
      const s = t.trim()
      if (s.length >= 2) rawList.push(s)
    })
  }
  // 合并后端双语扩展关键词（如中文搜英文 SEC 10-K 时高亮对应英文词条）
  if (Array.isArray(preview.value?.keywords)) {
    preview.value.keywords.forEach((t) => {
      const s = String(t || '').trim()
      if (s.length >= 2 && !rawList.includes(s)) rawList.push(s)
    })
  }
  const terms = rawList.slice(0, 10)
  if (!terms.length) return escapeHtml(raw)
  const pat = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')
  try {
    // 先对原始文本分词匹配，再逐段 HTML 转义，彻底修复 R&D / AT&T / &amp; 实体错位问题
    const re = new RegExp(`(${pat})`, 'gi')
    const parts = raw.split(re)
    return parts
      .map((seg, idx) => (idx % 2 === 1 ? `<mark class="text-hl">${escapeHtml(seg)}</mark>` : escapeHtml(seg)))
      .join('')
  } catch {
    return escapeHtml(raw)
  }
})

function close() {
  emit('close')
}

async function loadPage() {
  if (!props.reportId || !currentPage.value) return
  const seq = ++loadSeq
  loading.value = true
  err.value = ''
  try {
    const data = await getReportPagePreview(props.reportId, currentPage.value, kwInput.value)
    if (seq !== loadSeq) return
    preview.value = data
    viewMode.value = data.is_text_only ? 'text' : viewMode.value === 'text' ? 'text' : 'image'
    pageCount.value = data.page_count || pageCount.value
    jumpInput.value = data.page
  } catch (e) {
    if (seq !== loadSeq) return
    err.value = e.message || '加载失败'
    preview.value = null
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function goPage(p) {
  let n = Math.floor(Number(p))
  if (!Number.isFinite(n)) {
    jumpInput.value = currentPage.value
    return
  }
  if (n < 1) n = 1
  if (pageCount.value && n > pageCount.value) n = pageCount.value
  imgZoomed.value = false
  currentPage.value = n
  jumpInput.value = n
  loadPage()
}

async function onOpenOriginal() {
  if (!props.reportId) return
  try {
    await openReportPdf(props.reportId, `${props.title || 'report'}.pdf`)
  } catch (e) {
    err.value = e.message
  }
}

watch(
  () => [props.visible, props.reportId, props.page, props.query],
  ([vis, rid, pg, q]) => {
    if (vis && rid) {
      if (String(rid) !== String(lastReportId)) {
        lastReportId = rid
        viewMode.value = 'image'
        pageCount.value = 0
        preview.value = null
      }
      currentPage.value = Math.max(1, Math.floor(Number(pg) || 1))
      jumpInput.value = currentPage.value
      kwInput.value = q || ''
      loadPage()
    }
  },
  { immediate: true }
)

function onKeydown(e) {
  if (!props.visible) return
  if (e.key === 'Escape') {
    close()
    return
  }
  const tag = (e.target?.tagName || '').toLowerCase()
  if (tag === 'input' || tag === 'textarea') return
  if (e.key === 'ArrowLeft' && !loading.value && currentPage.value > 1) {
    goPage(currentPage.value - 1)
  } else if (e.key === 'ArrowRight' && !loading.value && (!pageCount.value || currentPage.value < pageCount.value)) {
    goPage(currentPage.value + 1)
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<style scoped>
.pdf-drawer-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(9, 13, 22, 0.42);
  backdrop-filter: blur(5px);
  -webkit-backdrop-filter: blur(5px);
  z-index: 1200;
  display: flex;
  justify-content: flex-end;
}
.drawer-soft-enter-active,
.drawer-soft-leave-active {
  transition: opacity 0.28s cubic-bezier(0.22, 1, 0.36, 1);
}
.drawer-soft-enter-active .pdf-drawer,
.drawer-soft-leave-active .pdf-drawer {
  transition: transform 0.34s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.28s cubic-bezier(0.22, 1, 0.36, 1);
}
.drawer-soft-enter-from,
.drawer-soft-leave-to {
  opacity: 0;
}
.drawer-soft-enter-from .pdf-drawer,
.drawer-soft-leave-to .pdf-drawer {
  transform: translateX(36px);
  opacity: 0.6;
}
@media (max-width: 768px) {
  .drawer-soft-enter-from .pdf-drawer,
  .drawer-soft-leave-to .pdf-drawer {
    transform: translateY(36px);
    opacity: 0.6;
  }
}
.pdf-drawer {
  width: min(680px, 100vw);
  height: 100vh;
  background: #fff;
  display: flex;
  flex-direction: column;
  box-shadow: -8px 0 32px rgba(15, 23, 42, 0.22);
}
.pdf-drawer-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--border);
}
.pdf-drawer-title {
  font-size: 15px;
  font-weight: 700;
}
:deep(.text-hl) {
  background: #fde047;
  color: #111827;
  padding: 0 2px;
  border-radius: 3px;
}
.hl-badge {
  display: inline-block;
  margin-left: 8px;
  padding: 1px 8px;
  border-radius: 999px;
  background: #fef3c7;
  color: #b45309;
  font-weight: 600;
}
.pdf-drawer-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 10px 18px;
  background: #f8fafc;
  border-bottom: 1px solid var(--border);
}
.pdf-drawer-search {
  display: flex;
  gap: 8px;
  padding: 8px 18px;
  border-bottom: 1px solid var(--border);
}
.page-jump-input {
  width: 64px;
  padding: 4px 8px;
  border: 1px solid var(--border);
  border-radius: 6px;
  text-align: center;
  font-size: 13px;
}
.pdf-drawer-body {
  flex: 1;
  overflow: auto;
  padding: 16px;
  background: #f1f5f9;
}
.pdf-loading {
  text-align: center;
  padding: 60px 16px;
  color: var(--muted);
  font-size: 14px;
}
.pdf-img-wrap {
  background: #fff;
  border-radius: 8px;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.08);
  overflow: auto;
  cursor: zoom-in;
}
.pdf-img-wrap.zoomed {
  cursor: zoom-out;
}
.pdf-page-img {
  display: block;
  width: 100%;
  height: auto;
  transition: width 0.28s cubic-bezier(0.22, 1, 0.36, 1);
}
.pdf-img-wrap.zoomed .pdf-page-img {
  width: 155%;
  max-width: none;
}
.pdf-text-box {
  margin: 0;
  padding: 16px;
  background: #fff;
  border-radius: 8px;
  border: 1px solid var(--border);
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13px;
  line-height: 1.7;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
@media (max-width: 768px) {
  .pdf-drawer-backdrop {
    align-items: flex-end;
    justify-content: center;
  }
  .pdf-drawer {
    width: 100vw;
    height: 92dvh;
    border-radius: 16px 16px 0 0;
    overflow: hidden;
  }
  .pdf-drawer-header {
    padding: 12px 14px;
  }
  .pdf-drawer-toolbar {
    padding: 8px 14px;
  }
  .pdf-drawer-search {
    padding: 8px 14px;
  }
  .pdf-drawer-body {
    padding: 10px;
    padding-bottom: calc(16px + env(safe-area-inset-bottom, 0px));
  }
}
</style>

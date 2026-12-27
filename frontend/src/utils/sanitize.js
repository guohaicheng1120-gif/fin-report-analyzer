import DOMPurify from 'dompurify'
import { marked } from 'marked'

/** 转义纯文本用于安全拼接进 HTML（如 ECharts tooltip formatter 或高亮文本片段）。 */
export function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

/**
 * 将 Markdown 安全渲染为净化的 HTML：
 * - 通过 DOMPurify 彻底清除 <script>、onerror/onload 事件、javascript: 链接等 XSS 向量；
 * - 可选 linkifyPages=true 时，在纯文本节点级别将“第 X 页”转换为安全的按钮/链接（不破坏 HTML 属性）。
 */
export function renderSafeMarkdown(md, { linkifyPages = false } = {}) {
  if (!md) return ''
  const rawHtml = marked.parse(String(md))
  const cleanHtml = DOMPurify.sanitize(rawHtml, {
    FORBID_TAGS: ['style', 'script', 'iframe', 'object', 'embed', 'form'],
    FORBID_ATTR: ['style', 'onerror', 'onload', 'onclick', 'onmouseover'],
    ALLOW_UNKNOWN_PROTOCOLS: false,
  })
  if (!linkifyPages) return cleanHtml

  // 在 DOM 文本节点层级替换“第 X 页”，避免正则破坏标签属性或注入未净化 HTML
  if (typeof document !== 'undefined') {
    const template = document.createElement('template')
    template.innerHTML = cleanHtml
    const walker = document.createTreeWalker(template.content, NodeFilter.SHOW_TEXT)
    const nodes = []
    let cur = walker.nextNode()
    while (cur) {
      const parent = cur.parentElement
      if (
        (!parent || !parent.closest('a, button, code, pre')) &&
        /第\s*\d{1,4}\s*页/.test(cur.nodeValue || '')
      ) {
        nodes.push(cur)
      }
      cur = walker.nextNode()
    }
    const pageRe = /第\s*(\d{1,4})\s*页/g
    for (const node of nodes) {
      const text = node.nodeValue || ''
      const frag = document.createDocumentFragment()
      let lastIdx = 0
      let m
      pageRe.lastIndex = 0
      while ((m = pageRe.exec(text)) !== null) {
        if (m.index > lastIdx) {
          frag.appendChild(document.createTextNode(text.slice(lastIdx, m.index)))
        }
        const btn = document.createElement('button')
        btn.type = 'button'
        btn.className = 'page-cite-link'
        btn.dataset.page = m[1]
        btn.title = `点击查看原件第 ${m[1]} 页`
        btn.textContent = `第 ${m[1]} 页`
        frag.appendChild(btn)
        lastIdx = m.index + m[0].length
      }
      if (lastIdx < text.length) {
        frag.appendChild(document.createTextNode(text.slice(lastIdx)))
      }
      node.parentNode?.replaceChild(frag, node)
    }
    return template.innerHTML
  }
  return cleanHtml
}

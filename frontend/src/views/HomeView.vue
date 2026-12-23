<template>
  <div>
    <div v-if="error" class="alert alert-error">{{ error }}</div>

    <!-- 上传区 -->
    <div class="card">
      <div class="card-title">
        <span>上传上市公司年度报告（PDF）</span>
        <span class="muted">支持上交所 / 深交所 A 股年报，单文件不超过 50MB</span>
      </div>
      <div
        class="dropzone"
        :class="{ active: dragging }"
        @dragover.prevent="dragging = true"
        @dragleave.prevent="dragging = false"
        @drop.prevent="onDrop"
        @click="fileInput && fileInput.click()"
      >
        <input ref="fileInput" type="file" accept=".pdf" multiple hidden @change="onFileSelect" />
        <div style="font-size:28px;margin-bottom:6px">📄</div>
        <div v-if="!uploading">
          <strong>点击选择或拖拽 PDF 财报到此处</strong>
          <div class="muted" style="margin-top:4px">上传后系统将在后台异步解析三大报表、计算 23 项财务指标并生成分析报告</div>
        </div>
        <div v-else>
          <strong>正在上传：{{ uploadName }} ({{ uploadPct }}%)</strong>
        </div>
      </div>
    </div>

    <!-- 列表区 -->
    <div class="card">
      <div class="card-title">
        <span>已上传财报（{{ reports.length }}）</span>
        <button class="btn btn-sm" @click="load">刷新</button>
      </div>
      <div v-if="!reports.length" class="muted" style="text-align:center;padding:32px 0">
        暂无财报记录，请先上传一份 A 股上市公司年度报告 PDF。
      </div>
      <div v-else class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>公司</th>
              <th>代码</th>
              <th>年度</th>
              <th>文件名 / 大小</th>
              <th>状态 / 进度</th>
              <th class="num">解析耗时</th>
              <th>上传时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in reports" :key="r.id">
              <td>
                <router-link v-if="r.status === 'done'" :to="`/reports/${r.id}`" style="font-weight:600">
                  {{ r.company_name || '未识别公司' }}
                </router-link>
                <span v-else>{{ r.company_name || '解析中…' }}</span>
              </td>
              <td>{{ r.stock_code || '—' }}</td>
              <td>{{ r.year || '—' }}</td>
              <td>
                <div>{{ r.filename }}</div>
                <div class="muted">{{ fmtFileSize(r.file_size) }}<span v-if="r.page_count"> · {{ r.page_count }}页</span></div>
              </td>
              <td>
                <span class="badge" :class="`badge-${r.status}`">{{ statusLabel[r.status] || r.status }}</span>
                <div class="muted" style="margin-top:2px">{{ r.error || r.progress }}</div>
              </td>
              <td class="num">{{ r.parse_seconds != null ? `${r.parse_seconds}s` : '—' }}</td>
              <td class="muted">{{ fmtTime(r.created_at) }}</td>
              <td style="white-space:nowrap">
                <router-link v-if="r.status === 'done'" :to="`/reports/${r.id}`" class="btn btn-primary btn-sm" style="margin-right:6px">
                  查看分析
                </router-link>
                <button
                  v-if="r.status !== 'processing'"
                  class="btn btn-sm"
                  style="margin-right:6px"
                  @click="onReprocess(r.id)"
                >
                  重跑
                </button>
                <button class="btn btn-danger btn-sm" @click="onDelete(r.id)">删除</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { deleteReport, listReports, reprocessReport, uploadReport } from '../api/client'
import { fmtFileSize, fmtTime } from '../utils/format'

const reports = ref([])
const error = ref('')
const dragging = ref(false)
const uploading = ref(false)
const uploadName = ref('')
const uploadPct = ref(0)
const fileInput = ref(null)
let timer = null

const statusLabel = {
  pending: '排队中',
  processing: '解析中',
  done: '已完成',
  failed: '失败',
}

async function load() {
  try {
    reports.value = await listReports()
    const busy = reports.value.some((r) => r.status === 'pending' || r.status === 'processing')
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

async function handleFiles(fileList) {
  error.value = ''
  const files = Array.from(fileList || []).filter((f) => f.name.toLowerCase().endsWith('.pdf'))
  if (!files.length) {
    error.value = '请选择 PDF 格式的财报文件'
    return
  }
  uploading.value = true
  try {
    for (const file of files) {
      uploadName.value = file.name
      uploadPct.value = 0
      await uploadReport(file, (pct) => {
        uploadPct.value = pct
      })
    }
    await load()
  } catch (e) {
    error.value = e.message
  } finally {
    uploading.value = false
    if (fileInput.value) fileInput.value.value = ''
  }
}

function onFileSelect(e) {
  handleFiles(e.target.files)
}

function onDrop(e) {
  dragging.value = false
  handleFiles(e.dataTransfer.files)
}

async function onReprocess(id) {
  error.value = ''
  try {
    await reprocessReport(id)
    await load()
  } catch (e) {
    error.value = e.message
  }
}

async function onDelete(id) {
  if (!confirm('确定删除这份财报及分析结果吗？')) return
  error.value = ''
  try {
    await deleteReport(id)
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
.dropzone {
  border: 2px dashed #cbd5e1;
  border-radius: 10px;
  padding: 36px 20px;
  text-align: center;
  cursor: pointer;
  transition: all 0.15s;
  background: #fafcff;
}
.dropzone:hover,
.dropzone.active {
  border-color: var(--primary);
  background: var(--primary-soft);
}
</style>

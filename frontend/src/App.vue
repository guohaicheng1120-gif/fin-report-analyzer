<template>
  <div>
    <header class="navbar">
      <router-link to="/" class="navbar-brand">
        <span>📊</span>
        <span>智能财报分析系统</span>
      </router-link>
      <nav class="navbar-links">
        <router-link to="/" class="nav-link" exact-active-class="router-link-active">财报管理</router-link>
        <router-link to="/compare" class="nav-link">多年度对比</router-link>
      </nav>
      <div v-if="sysInfo" class="muted" style="display:flex;gap:10px;align-items:center;font-size:12px">
        <span class="badge" :class="sysInfo.llm_configured ? 'badge-done' : 'badge-medium'">
          {{ sysInfo.llm_configured ? `LLM: ${sysInfo.llm_model}` : 'LLM 未配置(规则模式)' }}
        </span>
        <span>队列: {{ sysInfo.task_mode }}</span>
        <span>存储: {{ sysInfo.storage_backend.toUpperCase() }}</span>
      </div>
    </header>
    <main class="container">
      <router-view />
    </main>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { getSystemInfo } from './api/client'

const sysInfo = ref(null)

onMounted(async () => {
  try {
    sysInfo.value = await getSystemInfo()
  } catch {
    // 忽略启动时短暂不可达
  }
})
</script>

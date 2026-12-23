<template>
  <div>
    <header class="navbar">
      <router-link to="/" class="navbar-brand">
        <span>📊</span>
        <span>智能财报分析系统</span>
      </router-link>
      <nav v-if="currentUser" class="navbar-links">
        <router-link to="/" class="nav-link" exact-active-class="router-link-active">财报管理</router-link>
        <router-link to="/compare" class="nav-link">趋势与横向对比</router-link>
      </nav>
      <div v-else style="flex:1"></div>
      <div style="display:flex;gap:10px;align-items:center;font-size:12px">
        <template v-if="sysInfo">
          <span class="badge" :class="sysInfo.llm_configured ? 'badge-done' : 'badge-medium'">
            {{ sysInfo.llm_configured ? `LLM: ${sysInfo.llm_model}` : 'LLM 未配置(规则模式)' }}
          </span>
          <span class="muted">队列: {{ sysInfo.task_mode }}</span>
          <span class="muted">存储: {{ sysInfo.storage_backend.toUpperCase() }}</span>
        </template>
        <template v-if="currentUser">
          <span class="badge badge-low">👤 {{ currentUser.username }}</span>
          <button class="btn btn-sm" @click="onLogout">退出</button>
        </template>
      </div>
    </header>
    <main class="container">
      <router-view />
    </main>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { getMe, getSystemInfo } from './api/client'
import { authToken, clearAuth, currentUser } from './utils/auth'

const router = useRouter()
const sysInfo = ref(null)

function onLogout() {
  clearAuth()
  router.replace('/login')
}

onMounted(async () => {
  try {
    sysInfo.value = await getSystemInfo()
  } catch {
    // 忽略启动时短暂不可达
  }
  if (authToken.value && !currentUser.value) {
    try {
      currentUser.value = await getMe()
    } catch {
      clearAuth()
    }
  }
})
</script>

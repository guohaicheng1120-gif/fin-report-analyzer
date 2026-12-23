<template>
  <div class="auth-page">
    <div class="card auth-card">
      <div style="text-align:center;margin-bottom:20px">
        <div style="font-size:32px;margin-bottom:6px">📊</div>
        <h2 style="margin:0;font-size:20px">智能财报分析系统</h2>
        <div class="muted" style="margin-top:4px">不同账号的财报数据相互隔离，请登录或注册使用</div>
      </div>

      <div class="tabs" style="justify-content:center;margin-bottom:20px">
        <button class="tab-btn" :class="{ active: mode === 'login' }" @click="switchMode('login')">登录</button>
        <button class="tab-btn" :class="{ active: mode === 'register' }" @click="switchMode('register')">注册新账号</button>
      </div>

      <div v-if="error" class="alert alert-error">{{ error }}</div>

      <form @submit.prevent="onSubmit">
        <div class="field">
          <label>用户名</label>
          <input
            v-model.trim="username"
            type="text"
            placeholder="3~32 位中英文、数字或下划线"
            autocomplete="username"
            required
          />
        </div>
        <div class="field">
          <label>密码</label>
          <input
            v-model="password"
            type="password"
            placeholder="至少 6 位密码"
            :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
            required
          />
        </div>
        <div v-if="mode === 'register'" class="field">
          <label>确认密码</label>
          <input
            v-model="confirmPassword"
            type="password"
            placeholder="请再次输入密码"
            autocomplete="new-password"
            required
          />
        </div>
        <button type="submit" class="btn btn-primary" style="width:100%;padding:10px;margin-top:6px" :disabled="loading">
          {{ loading ? '提交中…' : mode === 'login' ? '登 录' : '注册并登录' }}
        </button>
      </form>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { login, register } from '../api/client'
import { setAuth } from '../utils/auth'

const router = useRouter()
const mode = ref('login')
const username = ref('')
const password = ref('')
const confirmPassword = ref('')
const error = ref('')
const loading = ref(false)

function switchMode(m) {
  mode.value = m
  error.value = ''
}

async function onSubmit() {
  error.value = ''
  if (username.value.length < 3) {
    error.value = '用户名至少 3 个字符'
    return
  }
  if (password.value.length < 6) {
    error.value = '密码至少 6 位'
    return
  }
  if (mode.value === 'register' && password.value !== confirmPassword.value) {
    error.value = '两次输入的密码不一致'
    return
  }
  loading.value = true
  try {
    const res =
      mode.value === 'login'
        ? await login(username.value, password.value)
        : await register(username.value, password.value)
    setAuth(res.access_token, res.user)
    router.replace('/')
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.auth-page {
  min-height: calc(100vh - 120px);
  display: flex;
  align-items: center;
  justify-content: center;
}
.auth-card {
  width: 100%;
  max-width: 400px;
  padding: 28px;
}
.field {
  margin-bottom: 14px;
}
.field label {
  display: block;
  font-size: 13px;
  font-weight: 500;
  margin-bottom: 6px;
}
.field input {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 14px;
}
.field input:focus {
  outline: none;
  border-color: var(--primary);
}
</style>

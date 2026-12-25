<template>
  <div>
    <header class="navbar">
      <router-link to="/" class="navbar-brand">
        <span>📊</span>
        <span class="brand-full">智能财报分析系统</span>
        <span class="brand-short">智能财报</span>
      </router-link>
      <nav v-if="currentUser" class="navbar-links">
        <router-link to="/" class="nav-link" exact-active-class="router-link-active">财报管理</router-link>
        <router-link to="/dashboard" class="nav-link">数据大屏</router-link>
        <router-link to="/compare" class="nav-link">趋势与对比</router-link>
      </nav>
      <div v-else style="flex:1"></div>

      <div class="nav-right">
        <template v-if="sysInfo">
          <span class="badge desktop-only" :class="sysInfo.llm_configured ? 'badge-done' : 'badge-medium'">
            {{ sysInfo.llm_configured ? `LLM: ${sysInfo.llm_model}` : 'LLM 未配置' }}
          </span>
          <span class="muted desktop-only">队列: {{ sysInfo.task_mode }}</span>
          <span class="muted desktop-only">存储: {{ sysInfo.storage_backend.toUpperCase() }}</span>
        </template>

        <template v-if="currentUser">
          <button class="user-pill" @click="openProfile" title="点击查看 ID 与更换头像">
            <img v-if="currentUser.avatar_url" :src="currentUser.avatar_url" alt="头像" class="avatar-sm" />
            <span v-else class="avatar-sm avatar-fallback">{{ avatarInitial }}</span>
            <span class="user-name">{{ currentUser.username }}</span>
            <span class="uid-tag desktop-only">ID #{{ currentUser.id }}</span>
          </button>
          <button class="btn btn-sm desktop-only" @click="onLogout">退出</button>
        </template>
      </div>
    </header>

    <!-- 个人中心弹窗：基本资料/头像 + 修改密码 -->
    <div v-if="showProfile && currentUser" class="modal-mask" @click.self="showProfile = false">
      <div class="card modal-card">
        <div class="card-title">
          <span>个人中心</span>
          <button class="btn btn-sm" @click="showProfile = false">关闭</button>
        </div>

        <div class="tabs" style="margin-bottom:14px">
          <button class="tab-btn" :class="{ active: profileTab === 'info' }" @click="profileTab = 'info'">资料与头像</button>
          <button class="tab-btn" :class="{ active: profileTab === 'password' }" @click="profileTab = 'password'">修改密码</button>
        </div>

        <template v-if="profileTab === 'info'">
          <div v-if="avatarError" class="alert alert-error">{{ avatarError }}</div>
          <div v-if="avatarSuccess" class="alert alert-info">{{ avatarSuccess }}</div>

          <div class="profile-head">
            <div class="avatar-wrap" @click="avatarInput && avatarInput.click()" title="点击上传或更换头像">
              <img v-if="currentUser.avatar_url" :src="currentUser.avatar_url" alt="用户头像" class="avatar-lg" />
              <div v-else class="avatar-lg avatar-fallback" style="font-size:30px">{{ avatarInitial }}</div>
              <div class="avatar-edit-hint">{{ avatarUploading ? '上传中…' : '更换头像' }}</div>
            </div>
            <input ref="avatarInput" type="file" accept="image/png,image/jpeg,image/webp,image/gif" hidden @change="onAvatarSelect" />

            <div style="flex:1">
              <div style="font-size:18px;font-weight:700">{{ currentUser.username }}</div>
              <div class="muted" style="margin-top:4px">
                用户 ID：<code class="uid-code">#{{ currentUser.id }}</code>
              </div>
              <div class="muted" style="margin-top:2px">
                注册时间：{{ fmtTime(currentUser.created_at) }}
              </div>
              <button
                class="btn btn-primary btn-sm"
                style="margin-top:10px"
                :disabled="avatarUploading"
                @click="avatarInput && avatarInput.click()"
              >
                {{ avatarUploading ? '正在上传…' : '上传 / 更换头像' }}
              </button>
              <div class="muted" style="font-size:11px;margin-top:4px">支持 PNG / JPG / WEBP / GIF，不超过 2MB</div>
            </div>
          </div>

          <div v-if="sysInfo" class="sys-meta-box">
            <div>模型：<strong>{{ sysInfo.llm_configured ? sysInfo.llm_model : '规则模式' }}</strong></div>
            <div>队列：<strong>{{ sysInfo.task_mode }}</strong></div>
            <div>存储：<strong>{{ sysInfo.storage_backend.toUpperCase() }}</strong></div>
          </div>
          <button class="btn btn-danger" style="width:100%;margin-top:16px" @click="onLogout">退出登录</button>
        </template>

        <template v-else>
          <div v-if="pwdError" class="alert alert-error">{{ pwdError }}</div>
          <div v-if="pwdSuccess" class="alert alert-info">{{ pwdSuccess }}</div>
          <form @submit.prevent="onChangePassword">
            <div class="pwd-field">
              <label>当前密码</label>
              <input v-model="pwdForm.old" type="password" required autocomplete="current-password" />
            </div>
            <div class="pwd-field">
              <label>新密码（至少 6 位）</label>
              <input v-model="pwdForm.next" type="password" required minlength="6" autocomplete="new-password" />
            </div>
            <div class="pwd-field">
              <label>确认新密码</label>
              <input v-model="pwdForm.confirm" type="password" required minlength="6" autocomplete="new-password" />
            </div>
            <button type="submit" class="btn btn-primary" style="width:100%" :disabled="pwdSaving">
              {{ pwdSaving ? '提交中…' : '确认修改密码' }}
            </button>
          </form>
        </template>
      </div>
    </div>

    <main class="container">
      <router-view />
    </main>

    <!-- 移动端原生风格底部 TabBar -->
    <nav v-if="currentUser" class="mobile-tabbar mobile-only no-print" aria-label="底部导航">
      <router-link to="/" class="mtab-item" exact-active-class="mtab-active">
        <span class="mtab-icon">📁</span>
        <span class="mtab-label">财报</span>
      </router-link>
      <router-link to="/dashboard" class="mtab-item" active-class="mtab-active">
        <span class="mtab-icon">📊</span>
        <span class="mtab-label">大屏</span>
      </router-link>
      <router-link to="/compare" class="mtab-item" active-class="mtab-active">
        <span class="mtab-icon">⚖️</span>
        <span class="mtab-label">对比</span>
      </router-link>
      <button type="button" class="mtab-item" :class="{ 'mtab-active': showProfile }" @click="openProfile">
        <span class="mtab-icon">👤</span>
        <span class="mtab-label">我的</span>
      </button>
    </nav>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { changePassword, getMe, getSystemInfo, uploadAvatar } from './api/client'
import { authToken, clearAuth, currentUser, updateUser } from './utils/auth'
import { fmtTime } from './utils/format'

const router = useRouter()
const sysInfo = ref(null)
const showProfile = ref(false)
const profileTab = ref('info')
const avatarInput = ref(null)
const avatarUploading = ref(false)
const avatarError = ref('')
const avatarSuccess = ref('')
const pwdForm = ref({ old: '', next: '', confirm: '' })
const pwdSaving = ref(false)
const pwdError = ref('')
const pwdSuccess = ref('')

const avatarInitial = computed(() => (currentUser.value?.username || 'U').slice(0, 1).toUpperCase())

function openProfile() {
  profileTab.value = 'info'
  avatarError.value = ''
  avatarSuccess.value = ''
  pwdError.value = ''
  pwdSuccess.value = ''
  pwdForm.value = { old: '', next: '', confirm: '' }
  showProfile.value = true
}

async function onChangePassword() {
  pwdError.value = ''
  pwdSuccess.value = ''
  if (pwdForm.value.next.length < 6) {
    pwdError.value = '新密码至少需要 6 位'
    return
  }
  if (pwdForm.value.next !== pwdForm.value.confirm) {
    pwdError.value = '两次输入的新密码不一致'
    return
  }
  pwdSaving.value = true
  try {
    await changePassword(pwdForm.value.old, pwdForm.value.next)
    pwdSuccess.value = '密码修改成功，下次登录请使用新密码！'
    pwdForm.value = { old: '', next: '', confirm: '' }
  } catch (err) {
    pwdError.value = err.message
  } finally {
    pwdSaving.value = false
  }
}

async function onAvatarSelect(e) {
  const file = e.target.files?.[0]
  if (!file) return
  avatarError.value = ''
  avatarSuccess.value = ''
  if (file.size > 2 * 1024 * 1024) {
    avatarError.value = '头像图片不能超过 2MB'
    return
  }
  avatarUploading.value = true
  try {
    const updated = await uploadAvatar(file)
    updateUser(updated)
    avatarSuccess.value = '头像更新成功！'
  } catch (err) {
    avatarError.value = err.message
  } finally {
    avatarUploading.value = false
    if (avatarInput.value) avatarInput.value.value = ''
  }
}

function onLogout() {
  showProfile.value = false
  clearAuth()
  router.replace('/login')
}

onMounted(async () => {
  try {
    sysInfo.value = await getSystemInfo()
  } catch {
    // 忽略启动时短暂不可达
  }
  if (authToken.value) {
    try {
      const me = await getMe()
      updateUser(me)
    } catch {
      clearAuth()
    }
  }
})
</script>

<style scoped>
.user-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 3px 10px 3px 4px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: #f8fafc;
  color: var(--text);
  cursor: pointer;
  font-size: 13px;
  transition: all 0.15s;
}
.user-pill:hover {
  border-color: var(--primary);
  background: var(--primary-soft);
}
.avatar-sm {
  width: 26px;
  height: 26px;
  border-radius: 50%;
  object-fit: cover;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
}
.avatar-lg {
  width: 84px;
  height: 84px;
  border-radius: 50%;
  object-fit: cover;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  border: 2px solid var(--border);
}
.avatar-fallback {
  background: linear-gradient(135deg, #2563eb, #0d9488);
  color: #fff;
}
.user-name {
  font-weight: 600;
}
.uid-tag {
  font-size: 11px;
  color: var(--primary);
  background: var(--primary-soft);
  padding: 1px 6px;
  border-radius: 999px;
  font-weight: 600;
}
.uid-code {
  background: var(--primary-soft);
  color: var(--primary);
  padding: 1px 6px;
  border-radius: 4px;
  font-weight: 600;
}
.modal-mask {
  position: fixed;
  inset: 0;
  z-index: 50;
  background: rgba(15, 23, 42, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}
.modal-card {
  width: 100%;
  max-width: 440px;
  margin: 0;
}
.profile-head {
  display: flex;
  align-items: center;
  gap: 20px;
}
.avatar-wrap {
  position: relative;
  cursor: pointer;
  flex-shrink: 0;
}
.avatar-edit-hint {
  position: absolute;
  inset: auto 0 0 0;
  background: rgba(15, 23, 42, 0.65);
  color: #fff;
  font-size: 11px;
  text-align: center;
  padding: 2px 0;
  border-radius: 0 0 42px 42px;
}
.nav-right {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 12px;
  margin-left: auto;
}
.sys-meta-box {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--muted);
}
.pwd-field {
  margin-bottom: 12px;
}
.pwd-field label {
  display: block;
  font-size: 13px;
  font-weight: 500;
  margin-bottom: 5px;
}
.pwd-field input {
  width: 100%;
  padding: 9px 12px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 14px;
}
.brand-short {
  display: none;
}
.mobile-tabbar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 40;
  height: calc(58px + env(safe-area-inset-bottom, 0px));
  padding-bottom: env(safe-area-inset-bottom, 0px);
  background: rgba(255, 255, 255, 0.96);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-top: 1px solid var(--border);
  box-shadow: 0 -2px 10px rgba(15, 23, 42, 0.05);
  justify-content: space-around;
  align-items: center;
}
.mtab-item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  height: 54px;
  border: none;
  background: transparent;
  color: var(--muted);
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  text-decoration: none;
}
.mtab-icon {
  font-size: 18px;
  line-height: 1;
}
.mtab-active {
  color: var(--primary);
  font-weight: 700;
}
@media (max-width: 960px) {
  .desktop-only {
    display: none !important;
  }
}
@media (max-width: 768px) {
  .brand-full {
    display: none;
  }
  .brand-short {
    display: inline;
  }
  .modal-mask {
    align-items: flex-end;
    padding: 0;
  }
  .modal-card {
    max-width: 100%;
    border-radius: 16px 16px 0 0;
    padding: 18px 16px calc(20px + env(safe-area-inset-bottom, 0px));
    max-height: 88vh;
    overflow-y: auto;
  }
}
@media (max-width: 600px) {
  .user-name {
    max-width: 76px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .profile-head {
    flex-direction: column;
    text-align: center;
  }
}
</style>

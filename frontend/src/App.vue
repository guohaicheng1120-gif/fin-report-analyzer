<template>
  <Transition name="page-soft" mode="out-in">
    <div v-if="isAuthPage" key="auth-shell">
      <router-view />
    </div>
    <div v-else key="app-shell">
      <header class="navbar">
      <div class="scroll-progress-line" :style="{ transform: `scaleX(${scrollProgress})` }" aria-hidden="true"></div>
      <router-link to="/" class="navbar-brand" v-magnet="{ strength: 0.12, max: 3, ripple: false }">
        <span class="nav-brand-mark" aria-hidden="true">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 19h16" />
            <path class="bar-1" d="M7 15v-4" />
            <path class="bar-2" d="M12 15V7" />
            <path class="bar-3" d="M17 15v-6" />
          </svg>
        </span>
        <span class="brand-full">ChengSight <span class="brand-sub">海城智能财报</span></span>
        <span class="brand-short">ChengSight</span>
      </router-link>

      <nav v-if="currentUser" class="navbar-links">
        <router-link to="/" class="nav-link" exact-active-class="router-link-active">财报管理</router-link>
        <router-link to="/dashboard" class="nav-link">数据大屏</router-link>
        <router-link to="/compare" class="nav-link">趋势与对比</router-link>
      </nav>
      <div v-else style="flex:1"></div>

      <div class="nav-right">
        <!-- 桌面端快捷指令入口（Ctrl+K / ⌘K） -->
        <button
          v-if="currentUser"
          type="button"
          class="cmd-trigger desktop-only"
          v-magnet="{ strength: 0.14, max: 3 }"
          title="快捷搜索财报或切换视角 (Ctrl+K)"
          @click="showCmd = true"
        >
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="11" cy="11" r="7" />
            <path d="m20 20-3.5-3.5" />
          </svg>
          <kbd>{{ isMac ? '⌘K' : 'Ctrl K' }}</kbd>
        </button>

        <!-- 多角色自适应模式切换器（弹簧滑动胶囊，默认：专业投研） -->
        <div v-if="currentUser" class="mode-switcher" role="tablist" aria-label="系统视角模式">
          <span class="mode-thumb" :class="`thumb-${viewMode}`" :style="modeThumbStyle" aria-hidden="true"></span>
          <button
            v-for="m in viewModes"
            :key="m.key"
            type="button"
            role="tab"
            :aria-selected="viewMode === m.key"
            class="mode-pill"
            :class="{ active: viewMode === m.key }"
            :title="`${m.label}：${m.tagline}`"
            @click="onPickMode(m)"
          >
            {{ m.short }}
          </button>
        </div>

        <span v-if="sysInfo" class="status-pill desktop-only" :title="`队列: ${sysInfo.task_mode} · 存储: ${sysInfo.storage_backend.toUpperCase()}`">
          <i class="status-dot" :class="sysInfo.llm_configured ? 'dot-ok' : 'dot-warn'"></i>
          <span>{{ sysInfo.llm_configured ? sysInfo.llm_model : '规则模式' }}</span>
        </span>

        <template v-if="currentUser">
          <button class="user-pill" @click="openProfile" title="个人中心 · ID 与头像">
            <img v-if="currentUser.avatar_url" :src="currentUser.avatar_url" alt="头像" class="avatar-sm" />
            <span v-else class="avatar-sm avatar-fallback">{{ avatarInitial }}</span>
            <span class="user-name">{{ currentUser.username }}</span>
            <span class="uid-tag desktop-only">#{{ currentUser.id }}</span>
          </button>
          <button class="btn btn-sm desktop-only" @click="onLogout">退出</button>
        </template>
      </div>
    </header>

    <!-- 个人中心弹窗 -->
    <Transition name="modal-soft">
      <div v-if="showProfile && currentUser" class="modal-mask" @click.self="showProfile = false">
        <div class="card modal-card">
        <div class="card-title">
          <span>个人中心</span>
          <button class="btn btn-sm" @click="showProfile = false">关闭</button>
        </div>

        <div class="tabs" style="margin-bottom:16px">
          <button class="tab-btn" :class="{ active: profileTab === 'info' }" @click="profileTab = 'info'">资料与头像</button>
          <button class="tab-btn" :class="{ active: profileTab === 'password' }" @click="profileTab = 'password'">安全与密码</button>
        </div>

        <template v-if="profileTab === 'info'">
          <div v-if="avatarError" class="alert alert-error">{{ avatarError }}</div>
          <div v-if="avatarSuccess" class="alert alert-info">{{ avatarSuccess }}</div>

          <div class="profile-head">
            <div class="avatar-wrap" @click="avatarInput && avatarInput.click()" title="点击上传或更换头像">
              <img v-if="currentUser.avatar_url" :src="currentUser.avatar_url" alt="用户头像" class="avatar-lg" />
              <div v-else class="avatar-lg avatar-fallback" style="font-size:28px">{{ avatarInitial }}</div>
              <div class="avatar-edit-hint">{{ avatarUploading ? '上传中…' : '更换' }}</div>
            </div>
            <input ref="avatarInput" type="file" accept="image/png,image/jpeg,image/webp,image/gif" hidden @change="onAvatarSelect" />

            <div style="flex:1">
              <div style="font-size:18px;font-weight:600;letter-spacing:-0.02em">{{ currentUser.username }}</div>
              <div class="muted" style="margin-top:4px">
                用户 ID：<code class="uid-code">#{{ currentUser.id }}</code>
              </div>
              <div class="muted" style="margin-top:2px">
                注册时间：{{ fmtTime(currentUser.created_at) }}
              </div>
              <button
                class="btn btn-primary btn-sm"
                style="margin-top:12px"
                :disabled="avatarUploading"
                @click="avatarInput && avatarInput.click()"
              >
                {{ avatarUploading ? '正在上传…' : '上传 / 更换头像' }}
              </button>
              <div class="muted" style="font-size:11.5px;margin-top:5px">支持 PNG / JPG / WEBP / GIF，不超过 2MB</div>
            </div>
          </div>

          <div v-if="sysInfo" class="sys-meta-box">
            <div>模型：<strong>{{ sysInfo.llm_configured ? sysInfo.llm_model : '规则模式' }}</strong></div>
            <div>队列：<strong>{{ sysInfo.task_mode }}</strong></div>
            <div>存储：<strong>{{ sysInfo.storage_backend.toUpperCase() }}</strong></div>
          </div>
          <button class="btn btn-danger" style="width:100%;margin-top:18px" @click="onLogout">退出登录</button>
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
            <button type="submit" class="btn btn-primary" style="width:100%;margin-top:4px" :disabled="pwdSaving">
              {{ pwdSaving ? '提交中…' : '确认修改密码' }}
            </button>
          </form>
        </template>
      </div>
      </div>
    </Transition>

    <main class="container">
      <!-- 窄屏/移动端紧凑模式切换条（与顶部 .mode-switcher 在 960px 断点无缝互补） -->
      <div v-if="currentUser" class="mobile-mode-strip no-print">
        <span class="mode-thumb mobile-thumb" :class="`thumb-${viewMode}`" :style="modeThumbStyle" aria-hidden="true"></span>
        <button
          v-for="m in viewModes"
          :key="m.key"
          type="button"
          class="mode-pill"
          :class="{ active: viewMode === m.key }"
          @click="onPickMode(m)"
        >
          {{ m.short }}
        </button>
      </div>

      <!-- 非专业模式下的轻提示条（专业模式默认纯净无干扰） -->
      <Transition name="soft-fade">
        <div v-if="currentUser && !isPro" class="mode-context-bar no-print" :class="`mode-bar-${viewMode}`">
          <div class="mode-context-left">
            <span class="mode-context-tag">{{ modeInfo.label }}</span>
            <span v-if="modeInfo.audience" class="mode-audience-pill">面向：{{ modeInfo.audience }}</span>
            <span class="mode-context-desc">{{ modeInfo.tagline }}</span>
          </div>
          <button type="button" class="mode-reset-btn" @click="onPickMode(viewModes[0])">返回专业全量模式</button>
        </div>
      </Transition>

      <router-view v-slot="{ Component }">
        <Transition name="page-soft" mode="out-in">
          <component v-if="Component" :is="Component" :key="route.path" />
        </Transition>
      </router-view>
    </main>

    <!-- 移动端毛玻璃底部导航栏（极简线性 SVG 图标） -->
    <nav v-if="currentUser" class="mobile-tabbar mobile-only no-print" aria-label="底部导航">
      <router-link to="/" class="mtab-item" exact-active-class="mtab-active">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
          <path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.7-.9L9.6 3.9A2 2 0 0 0 7.9 3H4a2 2 0 0 0-2 2v13c0 1.1.9 2 2 2Z" />
        </svg>
        <span class="mtab-label">财报</span>
      </router-link>
      <router-link to="/dashboard" class="mtab-item" active-class="mtab-active">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
          <rect x="3" y="3" width="7" height="9" rx="1.5" />
          <rect x="14" y="3" width="7" height="5" rx="1.5" />
          <rect x="14" y="12" width="7" height="9" rx="1.5" />
          <rect x="3" y="16" width="7" height="5" rx="1.5" />
        </svg>
        <span class="mtab-label">大屏</span>
      </router-link>
      <router-link to="/compare" class="mtab-item" active-class="mtab-active">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
          <path d="M3 3v18h18" />
          <path d="m19 9-5 5-4-4-3 3" />
        </svg>
        <span class="mtab-label">对比</span>
      </router-link>
      <button type="button" class="mtab-item" :class="{ 'mtab-active': showProfile }" @click="openProfile">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="12" cy="8" r="4" />
          <path d="M20 21a8 8 0 0 0-16 0" />
        </svg>
        <span class="mtab-label">我的</span>
      </button>
    </nav>

    <!-- 快捷指令面板（Ctrl+K / ⌘K） -->
    <CommandPalette
      v-if="currentUser"
      :open="showCmd"
      @close="showCmd = false"
      @open-profile="openProfile"
      @mode-changed="showModeToast"
    />

    <!-- 模式切换柔光浮窗提示 -->
    <Transition name="toast-soft">
      <div v-if="modeToast" class="mode-toast no-print" role="status" aria-live="polite">
        <span class="toast-dot" :class="`thumb-${viewMode}`"></span>
        <span>{{ modeToast }}</span>
      </div>
    </Transition>

    <!-- 磁吸返回顶部悬浮按钮 -->
    <Transition name="soft-fade">
      <button
        v-if="showBackTop"
        type="button"
        class="back-top-btn no-print"
        v-magnet="{ strength: 0.22, max: 5 }"
        aria-label="返回顶部"
        title="返回顶部"
        @click="scrollToTop"
      >
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
          <path d="m18 15-6-6-6 6" />
        </svg>
      </button>
    </Transition>
    </div>
  </Transition>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { changePassword, getMe, getSystemInfo, uploadAvatar } from './api/client'
import CommandPalette from './components/CommandPalette.vue'
import { startCursorSpotlight } from './composables/useCursorSpotlight'
import { authToken, clearAuth, currentUser, setAuth, updateUser } from './utils/auth'
import { fmtTime } from './utils/format'
import { useViewMode } from './composables/useViewMode'

const route = useRoute()
const router = useRouter()
const { viewMode, modeInfo, viewModes, setViewMode, isPro } = useViewMode()
const isAuthPage = computed(() => route.name === 'login')
const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform || navigator.userAgent || '')
const sysInfo = ref(null)
const showProfile = ref(false)
const showCmd = ref(false)
const modeToast = ref('')
const scrollProgress = ref(0)
const showBackTop = ref(false)
let toastTimer = null
let scrollRaf = 0
let stopSpotlight = null

const modeIndex = computed(() => {
  const idx = viewModes.findIndex((m) => m.key === viewMode.value)
  return idx >= 0 ? idx : 0
})
const modeThumbStyle = computed(() => ({
  width: `calc((100% - 6px) / ${viewModes.length})`,
  transform: `translateX(${modeIndex.value * 100}%)`,
}))

function showModeToast(m) {
  if (!m) return
  modeToast.value = `已切换至「${m.label}」· ${m.audience}`
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => {
    modeToast.value = ''
  }, 2200)
}

function onPickMode(m) {
  if (m.key === viewMode.value) return
  setViewMode(m.key)
  showModeToast(m)
}

function updateScroll() {
  scrollRaf = 0
  const doc = document.documentElement
  const maxScroll = Math.max(0, doc.scrollHeight - window.innerHeight)
  scrollProgress.value = maxScroll > 40 ? Math.min(1, Math.max(0, window.scrollY / maxScroll)) : 0
  showBackTop.value = window.scrollY > 420
}

function onScroll() {
  if (!scrollRaf) scrollRaf = window.requestAnimationFrame(updateScroll)
}

function scrollToTop() {
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

watch(
  () => route.fullPath,
  () => {
    scrollProgress.value = 0
    showBackTop.value = false
    window.requestAnimationFrame(updateScroll)
  }
)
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
    const res = await changePassword(pwdForm.value.old, pwdForm.value.next)
    if (res?.access_token && currentUser.value) {
      setAuth(res.access_token, currentUser.value)
    }
    pwdSuccess.value = '密码修改成功，旧设备凭证已自动失效。'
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
    avatarSuccess.value = '头像更新成功。'
  } catch (err) {
    avatarError.value = err.message
  } finally {
    avatarUploading.value = false
    if (avatarInput.value) avatarInput.value.value = ''
  }
}

function onLogout() {
  showProfile.value = false
  setViewMode('pro')
  clearAuth()
  router.replace('/login')
}

function onGlobalKeydown(e) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    if (!currentUser.value || isAuthPage.value) return
    e.preventDefault()
    showCmd.value = !showCmd.value
    return
  }
  if (e.key === 'Escape') {
    if (showCmd.value) {
      showCmd.value = false
    } else if (showProfile.value) {
      showProfile.value = false
    }
  }
}

onMounted(async () => {
  window.addEventListener('keydown', onGlobalKeydown)
  window.addEventListener('scroll', onScroll, { passive: true })
  stopSpotlight = startCursorSpotlight()
  updateScroll()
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
      // 401 已由 Axios 拦截器统一清理并跳转登录，瞬断/5xx 不误清登录态
    }
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onGlobalKeydown)
  window.removeEventListener('scroll', onScroll)
  if (scrollRaf) window.cancelAnimationFrame(scrollRaf)
  if (toastTimer) clearTimeout(toastTimer)
  if (stopSpotlight) stopSpotlight()
})
</script>

<style scoped>
.scroll-progress-line {
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  background: linear-gradient(90deg, #0f172a 0%, #2563eb 65%, #38bdf8 100%);
  transform-origin: 0 50%;
  transition: transform 0.08s linear;
  pointer-events: none;
  opacity: 0.72;
}
.nav-brand-mark {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background: #0f172a;
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.16);
  transition: transform 0.28s var(--ease), box-shadow 0.28s var(--ease);
}
.navbar-brand:hover .nav-brand-mark {
  transform: scale(1.06);
  box-shadow: 0 6px 14px -4px rgba(15, 23, 42, 0.32);
}
.nav-brand-mark .bar-1,
.nav-brand-mark .bar-2,
.nav-brand-mark .bar-3 {
  transform-box: fill-box;
  transform-origin: bottom center;
  transition: transform 0.32s cubic-bezier(0.34, 1.56, 0.64, 1);
}
.navbar-brand:hover .nav-brand-mark .bar-1 { transform: scaleY(1.22); }
.navbar-brand:hover .nav-brand-mark .bar-2 { transform: scaleY(0.86); transition-delay: 0.04s; }
.navbar-brand:hover .nav-brand-mark .bar-3 { transform: scaleY(1.18); transition-delay: 0.08s; }

.cmd-trigger {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 8px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: rgba(248, 250, 252, 0.9);
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition: border-color 0.18s var(--ease), color 0.18s var(--ease), background 0.18s var(--ease), box-shadow 0.18s var(--ease);
}
.cmd-trigger:hover {
  color: var(--text);
  background: #ffffff;
  border-color: var(--border-strong);
  box-shadow: 0 4px 12px -4px rgba(15, 23, 42, 0.12);
}
.cmd-trigger kbd {
  font-family: "JetBrains Mono", monospace;
  font-size: 10.5px;
  padding: 1px 5px;
  border-radius: 5px;
  background: #ffffff;
  border: 1px solid var(--border-strong);
  color: var(--text-secondary);
}
.brand-sub {
  font-weight: 400;
  color: var(--muted);
  font-size: 13.5px;
  margin-left: 6px;
  padding-left: 8px;
  border-left: 1px solid var(--border-strong);
}
.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  font-size: 12px;
  color: var(--muted);
  white-space: nowrap;
  flex-shrink: 0;
}
.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}
.mode-switcher {
  position: relative;
  display: inline-grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  align-items: center;
  padding: 3px;
  border-radius: 999px;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
}
.mode-thumb {
  position: absolute;
  top: 3px;
  left: 3px;
  bottom: 3px;
  border-radius: 999px;
  background: #0f172a;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.18);
  transition: transform 0.34s cubic-bezier(0.34, 1.38, 0.64, 1), background-color 0.28s ease;
  pointer-events: none;
  z-index: 0;
}
.mode-thumb.thumb-retail { background: #047857; box-shadow: 0 2px 8px rgba(4, 120, 87, 0.25); }
.mode-thumb.thumb-investor { background: #1e40af; box-shadow: 0 2px 8px rgba(30, 64, 175, 0.25); }
.mode-thumb.thumb-risk { background: #991b1b; box-shadow: 0 2px 8px rgba(153, 27, 27, 0.25); }

.mode-pill {
  position: relative;
  z-index: 1;
  border: none;
  background: transparent;
  color: var(--muted);
  font-size: 12px;
  font-weight: 500;
  padding: 4px 11px;
  border-radius: 999px;
  cursor: pointer;
  white-space: nowrap;
  text-align: center;
  transition: color 0.22s var(--ease);
}
.mode-pill:hover {
  color: var(--text);
}
.mode-pill.active,
.mode-pill.active:hover {
  color: #ffffff;
  font-weight: 600;
}
.mobile-mode-strip {
  position: relative;
  display: none;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  padding: 3px;
  margin-bottom: 12px;
  border-radius: 10px;
  background: var(--surface);
  border: 1px solid var(--border);
}
.mobile-thumb {
  border-radius: 7px;
}
.mobile-mode-strip .mode-pill {
  text-align: center;
  padding: 6px 4px;
  border-radius: 7px;
}
.mode-context-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 16px;
  margin-bottom: 16px;
  border-radius: 12px;
  background: #ffffff;
  border: 1px solid var(--border);
  box-shadow: 0 2px 10px -4px rgba(15, 23, 42, 0.05);
}
.mode-context-left {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.mode-context-tag {
  font-size: 12px;
  font-weight: 600;
  padding: 3px 9px;
  border-radius: 6px;
  background: #0f172a;
  color: #ffffff;
  letter-spacing: 0.02em;
  white-space: nowrap;
}
.mode-audience-pill {
  font-size: 11.5px;
  font-weight: 500;
  color: var(--text-secondary);
  background: rgba(15, 23, 42, 0.05);
  padding: 2px 8px;
  border-radius: 999px;
  white-space: nowrap;
}
.mode-bar-retail {
  background: linear-gradient(90deg, rgba(5, 150, 105, 0.07) 0%, #ffffff 70%);
  border-color: rgba(5, 150, 105, 0.24);
}
.mode-bar-retail .mode-context-tag {
  background: #047857;
}
.mode-bar-investor {
  background: linear-gradient(90deg, rgba(29, 78, 216, 0.07) 0%, #ffffff 70%);
  border-color: rgba(29, 78, 216, 0.22);
}
.mode-bar-investor .mode-context-tag {
  background: #1e40af;
}
.mode-bar-risk {
  background: linear-gradient(90deg, rgba(185, 28, 28, 0.07) 0%, #ffffff 70%);
  border-color: rgba(185, 28, 28, 0.22);
}
.mode-bar-risk .mode-context-tag {
  background: #991b1b;
}
.mode-context-desc {
  font-size: 12.5px;
  color: var(--muted);
}
.mode-reset-btn {
  border: 1px solid var(--border-strong);
  background: var(--surface-subtle);
  color: var(--text);
  font-size: 12px;
  font-weight: 500;
  padding: 4px 11px;
  border-radius: 7px;
  cursor: pointer;
  transition: all 0.18s ease;
}
.mode-reset-btn:hover {
  background: #0f172a;
  color: #ffffff;
  border-color: #0f172a;
}
.dot-ok { background: #10b981; }
.dot-warn { background: #f59e0b; }

.user-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 3px 11px 3px 4px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  font-size: 13px;
  transition: all 0.16s var(--ease);
}
.user-pill:hover {
  border-color: var(--border-strong);
  background: var(--surface-subtle);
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
  font-weight: 600;
}
.avatar-lg {
  width: 84px;
  height: 84px;
  border-radius: 50%;
  object-fit: cover;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 600;
  border: 1px solid var(--border-strong);
}
.avatar-fallback {
  background: #0f172a;
  color: #ffffff;
}
.user-name {
  font-weight: 500;
}
.uid-tag {
  font-size: 11px;
  color: var(--muted);
  font-family: "JetBrains Mono", monospace;
}
.uid-code {
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  color: var(--text);
  padding: 1px 7px;
  border-radius: 5px;
  font-weight: 600;
}
.modal-mask {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(9, 13, 22, 0.42);
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}
.modal-card {
  width: 100%;
  max-width: 440px;
  margin: 0;
  border-radius: 18px;
  box-shadow: 0 24px 48px -12px rgba(15, 23, 42, 0.22);
}
.profile-head {
  display: flex;
  align-items: center;
  gap: 20px;
}
.avatar-wrap {
  position: relative;
  width: 84px;
  height: 84px;
  border-radius: 50%;
  overflow: hidden;
  cursor: pointer;
  flex-shrink: 0;
}
.avatar-edit-hint {
  position: absolute;
  inset: auto 0 0 0;
  background: rgba(15, 23, 42, 0.72);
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
  flex-shrink: 0;
}
.sys-meta-box {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
  display: flex;
  gap: 14px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--muted);
}
.pwd-field {
  margin-bottom: 14px;
}
.pwd-field label {
  display: block;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-secondary);
  margin-bottom: 6px;
}
.pwd-field input {
  width: 100%;
  height: 40px;
  padding: 0 12px;
  border: 1px solid var(--border-strong);
  border-radius: 9px;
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
  background: rgba(255, 255, 255, 0.88);
  backdrop-filter: blur(18px) saturate(180%);
  -webkit-backdrop-filter: blur(18px) saturate(180%);
  border-top: 1px solid var(--border);
  justify-content: space-around;
  align-items: center;
}
.mtab-item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
  height: 54px;
  border: none;
  background: transparent;
  color: var(--muted);
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  text-decoration: none;
}
.mtab-active {
  color: var(--text);
  font-weight: 600;
}
@media (max-width: 1260px) {
  .brand-sub,
  .status-pill {
    display: none !important;
  }
}
@media (max-width: 1060px) {
  .uid-tag {
    display: none !important;
  }
  .mode-pill {
    padding: 4px 8px;
  }
}
@media (max-width: 960px) {
  .desktop-only {
    display: none !important;
  }
  .mode-switcher {
    display: none;
  }
  .mobile-mode-strip {
    display: grid;
  }
}

.mode-toast {
  position: fixed;
  left: 50%;
  bottom: 26px;
  transform: translateX(-50%);
  z-index: 75;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 9px 16px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.9);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  color: #f8fafc;
  font-size: 12.5px;
  font-weight: 500;
  box-shadow: 0 14px 32px -8px rgba(15, 23, 42, 0.34);
  pointer-events: none;
  white-space: nowrap;
}
.toast-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #93c5fd;
}
.toast-dot.thumb-retail { background: #34d399; }
.toast-dot.thumb-investor { background: #60a5fa; }
.toast-dot.thumb-risk { background: #f87171; }

.toast-soft-enter-active {
  transition: opacity 0.24s var(--ease), transform 0.28s cubic-bezier(0.22, 1, 0.36, 1);
}
.toast-soft-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}
.toast-soft-enter-from,
.toast-soft-leave-to {
  opacity: 0;
  transform: translate(-50%, 10px) scale(0.96);
}

.back-top-btn {
  position: fixed;
  right: 24px;
  bottom: 28px;
  z-index: 38;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  border: 1px solid var(--border-strong);
  background: rgba(255, 255, 255, 0.9);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  color: var(--text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  box-shadow: 0 8px 24px -6px rgba(15, 23, 42, 0.16);
  transition: background 0.18s var(--ease), color 0.18s var(--ease), border-color 0.18s var(--ease), box-shadow 0.2s var(--ease);
}
.back-top-btn:hover {
  background: #0f172a;
  color: #ffffff;
  border-color: #0f172a;
  box-shadow: 0 12px 28px -6px rgba(15, 23, 42, 0.32);
}

@media (max-width: 768px) {
  .mode-toast {
    bottom: calc(70px + env(safe-area-inset-bottom, 0px));
    max-width: calc(100vw - 28px);
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .back-top-btn {
    right: 16px;
    bottom: calc(70px + env(safe-area-inset-bottom, 0px));
    width: 36px;
    height: 36px;
  }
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
    border-radius: 20px 20px 0 0;
    padding: 20px 18px calc(22px + env(safe-area-inset-bottom, 0px));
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

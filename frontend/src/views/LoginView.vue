<template>
  <div class="auth-shell">
    <!-- 左侧：深邃极简品牌画布（桌面端展示，内置柔光交互星图） -->
    <section class="auth-showcase">
      <AmbientConstellation />
      <div class="showcase-grid" aria-hidden="true"></div>
      <div class="showcase-glow" aria-hidden="true"></div>

      <div class="showcase-inner">
        <div class="brand-lockup">
          <div class="brand-mark">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4 19h16" />
              <path d="M7 15v-4" />
              <path d="M12 15V7" />
              <path d="M17 15v-6" />
            </svg>
          </div>
          <span class="brand-name">ChengSight</span>
          <span class="brand-sep">·</span>
          <span class="brand-cn">海城智能财报</span>
        </div>

        <div class="showcase-hero">
          <p class="hero-kicker">HAICHENG FINANCIAL INTELLIGENCE</p>
          <h1 class="hero-title">
            洞察财报本质，<br />
            让价值清晰可见。
          </h1>
          <p class="hero-desc">
            打通 A 股巨潮资讯与美股 SEC EDGAR 年报体系，将数百页财报提炼为可核查的财务指标、盈利可持续性判断与内在价值区间。
          </p>

          <!-- 克制的静谧预览卡片（3D 柔光微倾 + 鼠标沿曲线滑动探针） -->
          <div class="preview-glass" v-tilt="{ max: 4.8, lift: 3 }">
            <div class="pg-top">
              <div>
                <span class="pg-company">基本面全景评估</span>
                <span class="pg-code">A-Share &amp; SEC 10-K</span>
              </div>
              <span class="pg-status">
                <i class="pg-dot"></i>
                {{ activeSpark ? `${activeSpark.year} · ${activeSpark.note}` : '原文溯源已核验' }}
              </span>
            </div>
            <div class="pg-metrics">
              <div>
                <div class="pg-lbl">核心科目准确率</div>
                <div class="pg-val">100<small>%</small></div>
              </div>
              <div>
                <div class="pg-lbl">财务指标体系</div>
                <div class="pg-val">30<small> 项</small></div>
              </div>
              <div>
                <div class="pg-lbl">估值模型</div>
                <div class="pg-val">5Y &amp; DCF</div>
              </div>
            </div>
            <div class="pg-spark-wrap" @pointermove="onSparkMove" @pointerleave="activeSparkIdx = -1">
              <svg class="pg-spark" viewBox="0 0 320 48" fill="none" aria-hidden="true">
                <defs>
                  <linearGradient id="sparkFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stop-color="#60a5fa" stop-opacity="0.32" />
                    <stop offset="100%" stop-color="#60a5fa" stop-opacity="0" />
                  </linearGradient>
                </defs>
                <path d="M2 38 C42 34, 64 28, 98 30 C134 32, 162 18, 204 20 C242 22, 272 10, 318 8 L318 48 L2 48 Z" fill="url(#sparkFill)" />
                <path d="M2 38 C42 34, 64 28, 98 30 C134 32, 162 18, 204 20 C242 22, 272 10, 318 8" stroke="#93c5fd" stroke-width="1.7" stroke-linecap="round" />
                <template v-if="activeSpark">
                  <line :x1="activeSpark.x" :y1="activeSpark.y" :x2="activeSpark.x" y2="48" stroke="rgba(147,197,253,0.45)" stroke-dasharray="2 2" />
                  <circle :cx="activeSpark.x" :cy="activeSpark.y" r="6" fill="rgba(96,165,250,0.28)" />
                  <circle :cx="activeSpark.x" :cy="activeSpark.y" r="3" fill="#e0f2fe" stroke="#60a5fa" stroke-width="1.2" />
                </template>
              </svg>
              <div class="pg-spark-hint">
                <span>{{ activeSpark ? `${activeSpark.year} 年度 · ${activeSpark.metric}` : '轻滑曲线体验趋势探针 · 点击星图产生涟漪' }}</span>
              </div>
            </div>
          </div>
        </div>

        <div class="showcase-pillars">
          <div class="pillar">
            <span class="pillar-num">01</span>
            <span>中英双语年报直采与荧光高亮溯源</span>
          </div>
          <div class="pillar">
            <span class="pillar-num">02</span>
            <span>盈利可持续性与两阶段 DCF 估值</span>
          </div>
          <div class="pillar">
            <span class="pillar-num">03</span>
            <span>混合 RAG 联合问答与防幻觉核验</span>
          </div>
        </div>
      </div>
    </section>

    <!-- 右侧：纯粹留白的极简登录/注册区 -->
    <section class="auth-panel">
      <div class="auth-box">
        <!-- 移动端顶部品牌标识 -->
        <div class="mobile-brand">
          <div class="brand-mark brand-mark-dark">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4 19h16" />
              <path d="M7 15v-4" />
              <path d="M12 15V7" />
              <path d="M17 15v-6" />
            </svg>
          </div>
          <span>ChengSight · 海城智能财报</span>
        </div>

        <Transition name="soft-fade" mode="out-in">
          <div :key="mode" class="auth-head">
            <h2 class="auth-title">{{ mode === 'login' ? '欢迎回来' : '创建研究账号' }}</h2>
            <p class="auth-sub">
              {{ mode === 'login' ? '登录你的专属工作台，继续研读与对比财报' : '每位用户拥有独立隔离的财报库与分析记录' }}
            </p>
          </div>
        </Transition>

        <!-- 极简分段切换器（柔和滑动高亮块） -->
        <div class="seg-switch" role="tablist">
          <span class="seg-thumb" :class="{ right: mode === 'register' }" aria-hidden="true"></span>
          <button
            type="button"
            role="tab"
            class="seg-item"
            :class="{ active: mode === 'login' }"
            @click="switchMode('login')"
          >
            登录
          </button>
          <button
            type="button"
            role="tab"
            class="seg-item"
            :class="{ active: mode === 'register' }"
            @click="switchMode('register')"
          >
            注册账号
          </button>
        </div>

        <div v-if="error" class="alert alert-error" style="margin-bottom:18px">{{ error }}</div>

        <form class="auth-form" @submit.prevent="onSubmit">
          <div class="field">
            <label for="auth-user">用户名</label>
            <input
              id="auth-user"
              v-model.trim="username"
              type="text"
              placeholder="输入 3~32 位用户名"
              autocomplete="username"
              required
            />
          </div>

          <div class="field">
            <label for="auth-pwd">密码</label>
            <div class="pwd-wrap">
              <input
                id="auth-pwd"
                v-model="password"
                :type="showPwd ? 'text' : 'password'"
                placeholder="至少 6 位字符"
                :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
                required
              />
              <button
                type="button"
                class="pwd-eye"
                :aria-label="showPwd ? '隐藏密码' : '显示密码'"
                @click="showPwd = !showPwd"
              >
                <svg v-if="!showPwd" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" />
                  <circle cx="12" cy="12" r="3" />
                </svg>
                <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M10.7 5.1A10.6 10.6 0 0 1 12 5c6.4 0 10 7 10 7a17.4 17.4 0 0 1-3.3 4.3" />
                  <path d="M6.6 6.6A17.7 17.7 0 0 0 2 12s3.6 7 10 7a10.4 10.4 0 0 0 5.4-1.5" />
                  <path d="m2 2 20 20" />
                </svg>
              </button>
            </div>
          </div>

          <Transition name="soft-fade">
            <div v-if="mode === 'register'" class="field">
              <label for="auth-confirm">确认密码</label>
              <input
                id="auth-confirm"
                v-model="confirmPassword"
                :type="showPwd ? 'text' : 'password'"
                placeholder="再次输入密码以确认"
                autocomplete="new-password"
                required
              />
            </div>
          </Transition>

          <button type="submit" class="auth-submit" v-magnet="{ strength: 0.14, max: 4 }" :disabled="loading">
            <span v-if="loading" class="btn-spinner"></span>
            <span>{{ loading ? '请稍候…' : mode === 'login' ? '进入工作台' : '创建并进入' }}</span>
            <svg v-if="!loading" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M5 12h14" />
              <path d="m13 5 7 7-7 7" />
            </svg>
          </button>
        </form>

        <div class="auth-foot">
          <span>数据按账号严格隔离</span>
          <span>·</span>
          <span>JWT 加密会话</span>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { login, register } from '../api/client'
import AmbientConstellation from '../components/AmbientConstellation.vue'
import { setAuth } from '../utils/auth'

const router = useRouter()
const mode = ref('login')
const username = ref('')
const password = ref('')
const confirmPassword = ref('')
const showPwd = ref(false)
const error = ref('')
const loading = ref(false)

const sparkNodes = [
  { x: 18, y: 36, year: '2021', note: '基准期建档', metric: '三大报表自动化解析与勾稽校验' },
  { x: 96, y: 30, year: '2022', note: '指标实算', metric: '30 项盈利/偿债/营运指标自动回溯' },
  { x: 168, y: 21, year: '2023', note: '3Y 持续性', metric: '盈利可持续性评分 + 现金流匹配核验' },
  { x: 242, y: 18, year: '2024', note: '多视角决策', metric: '专业 / 小白 / 尽调 / 风控四维切换' },
  { x: 308, y: 9, year: '2025', note: '估值安全边际', metric: '近 5 年分位 + 同业对比 + 两阶段 DCF' },
]
const activeSparkIdx = ref(-1)
const activeSpark = computed(() => (activeSparkIdx.value >= 0 ? sparkNodes[activeSparkIdx.value] : null))

function onSparkMove(e) {
  const rect = e.currentTarget.getBoundingClientRect()
  if (!rect.width) return
  const ratio = Math.max(0, Math.min(0.999, (e.clientX - rect.left) / rect.width))
  activeSparkIdx.value = Math.min(sparkNodes.length - 1, Math.floor(ratio * sparkNodes.length))
}

function switchMode(m) {
  mode.value = m
  error.value = ''
}

async function onSubmit() {
  error.value = ''
  if (username.value.length < 3) {
    error.value = '用户名至少需要 3 个字符'
    return
  }
  if (password.value.length < 6) {
    error.value = '密码至少需要 6 位字符'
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
.auth-shell {
  min-height: 100vh;
  display: grid;
  grid-template-columns: 1.08fr 0.92fr;
  background: #ffffff;
}

/* ---------------- 左侧深邃静谧画布 ---------------- */
.auth-showcase {
  position: relative;
  overflow: hidden;
  background: #090d16;
  color: #f8fafc;
  display: flex;
  flex-direction: column;
  padding: 44px 56px;
}

.showcase-grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(255, 255, 255, 0.035) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255, 255, 255, 0.035) 1px, transparent 1px);
  background-size: 48px 48px;
  mask-image: radial-gradient(ellipse 75% 70% at 35% 40%, #000 35%, transparent 100%);
  -webkit-mask-image: radial-gradient(ellipse 75% 70% at 35% 40%, #000 35%, transparent 100%);
  pointer-events: none;
}

.showcase-glow {
  position: absolute;
  width: 540px;
  height: 540px;
  top: -140px;
  right: -120px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(37, 99, 235, 0.22) 0%, rgba(15, 23, 42, 0) 68%);
  pointer-events: none;
}

.showcase-inner {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  height: 100%;
  max-width: 520px;
}

.brand-lockup {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.brand-mark {
  width: 34px;
  height: 34px;
  border-radius: 9px;
  background: rgba(255, 255, 255, 0.09);
  border: 1px solid rgba(255, 255, 255, 0.14);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.brand-mark-dark {
  background: #0f172a;
  border-color: #0f172a;
}

.brand-name {
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: #ffffff;
}

.brand-sep {
  color: rgba(255, 255, 255, 0.28);
}

.brand-cn {
  font-size: 13.5px;
  color: rgba(248, 250, 252, 0.68);
  font-weight: 400;
}

.showcase-hero {
  margin: auto 0;
  padding: 36px 0;
}

.hero-kicker {
  margin: 0 0 14px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.16em;
  color: #93c5fd;
  text-transform: uppercase;
}

.hero-title {
  margin: 0 0 18px;
  font-size: clamp(30px, 3vw, 40px);
  font-weight: 600;
  line-height: 1.24;
  letter-spacing: -0.03em;
  color: #ffffff;
}

.hero-desc {
  margin: 0 0 32px;
  font-size: 14.5px;
  line-height: 1.75;
  color: rgba(226, 232, 240, 0.68);
  max-width: 440px;
}

.preview-glass {
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 16px;
  padding: 20px 22px 14px;
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
}

/* 暗底玻璃卡覆盖浅色全局高光，保持冷调通透不发灰 */
.preview-glass.fx-tilt-card::before {
  background: radial-gradient(
    260px circle at var(--gx, 50%) var(--gy, 50%),
    rgba(147, 197, 253, 0.16),
    rgba(59, 130, 246, 0.04) 48%,
    transparent 72%
  );
}

.pg-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-bottom: 18px;
}

.pg-company {
  font-size: 13.5px;
  font-weight: 600;
  color: #f8fafc;
}

.pg-code {
  margin-left: 8px;
  font-size: 11.5px;
  color: rgba(203, 213, 225, 0.58);
}

.pg-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  color: #6ee7b7;
  background: rgba(16, 185, 129, 0.1);
  border: 1px solid rgba(16, 185, 129, 0.22);
  padding: 3px 9px;
  border-radius: 999px;
}

.pg-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #34d399;
}

.pg-metrics {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  margin-bottom: 14px;
}

.pg-lbl {
  font-size: 11px;
  color: rgba(203, 213, 225, 0.56);
}

.pg-val {
  font-size: 20px;
  font-weight: 600;
  letter-spacing: -0.02em;
  font-variant-numeric: tabular-nums;
  color: #ffffff;
  margin-top: 3px;
}

.pg-val small {
  font-size: 12px;
  font-weight: 400;
  color: rgba(226, 232, 240, 0.65);
}

.pg-spark-wrap {
  cursor: crosshair;
}

.pg-spark {
  width: 100%;
  height: 48px;
  display: block;
}

.pg-spark-hint {
  margin-top: 4px;
  font-size: 11px;
  color: rgba(148, 163, 184, 0.72);
  text-align: right;
  min-height: 16px;
  transition: color 0.2s ease;
}

.pg-spark-wrap:hover .pg-spark-hint {
  color: rgba(191, 219, 254, 0.92);
}

.showcase-pillars {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 22px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}

.pillar {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 13px;
  color: rgba(226, 232, 240, 0.72);
  transition: transform 0.22s var(--ease), color 0.22s var(--ease);
}

.pillar:hover {
  transform: translateX(4px);
  color: #f8fafc;
}

.pillar:hover .pillar-num {
  color: #93c5fd;
}

.pillar-num {
  font-family: "JetBrains Mono", monospace;
  font-size: 11px;
  color: rgba(147, 197, 253, 0.72);
}

/* ---------------- 右侧极简表单区 ---------------- */
.auth-panel {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px 32px;
  background: #ffffff;
}

.auth-box {
  width: 100%;
  max-width: 372px;
}

.mobile-brand {
  display: none;
  align-items: center;
  gap: 10px;
  font-size: 15px;
  font-weight: 600;
  color: var(--text);
  margin-bottom: 28px;
}

.auth-head {
  margin-bottom: 24px;
}

.auth-title {
  margin: 0;
  font-size: 26px;
  font-weight: 600;
  letter-spacing: -0.03em;
  color: var(--text);
}

.auth-sub {
  margin: 6px 0 0;
  font-size: 13.5px;
  color: var(--muted);
}

.seg-switch {
  position: relative;
  display: grid;
  grid-template-columns: 1fr 1fr;
  background: #f1f5f9;
  padding: 4px;
  border-radius: 12px;
  margin-bottom: 24px;
}

.seg-thumb {
  position: absolute;
  top: 4px;
  left: 4px;
  width: calc(50% - 4px);
  height: calc(100% - 8px);
  background: #ffffff;
  border-radius: 8.5px;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08), 0 1px 1px rgba(15, 23, 42, 0.04);
  transition: transform 0.28s cubic-bezier(0.22, 1, 0.36, 1);
  pointer-events: none;
}

.seg-thumb.right {
  transform: translateX(100%);
}

.seg-item {
  position: relative;
  z-index: 1;
  border: none;
  background: transparent;
  padding: 8px 12px;
  border-radius: 8px;
  font-size: 13.5px;
  font-weight: 500;
  color: var(--muted);
  cursor: pointer;
  transition: color 0.22s var(--ease);
}

.seg-item.active {
  color: var(--text);
  font-weight: 600;
}

.field {
  margin-bottom: 18px;
}

.field label {
  display: block;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-secondary);
  margin-bottom: 7px;
}

.field input {
  width: 100%;
  height: 44px;
  padding: 0 14px;
  border: 1px solid rgba(15, 23, 42, 0.13);
  border-radius: 10px;
  font-size: 14px;
  background: #ffffff;
}

.pwd-wrap {
  position: relative;
}

.pwd-wrap input {
  padding-right: 42px;
}

.pwd-eye {
  position: absolute;
  right: 8px;
  top: 50%;
  transform: translateY(-50%);
  width: 30px;
  height: 30px;
  border: none;
  background: transparent;
  color: var(--muted);
  border-radius: 7px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.pwd-eye:hover {
  color: var(--text);
  background: rgba(15, 23, 42, 0.04);
}

.auth-submit {
  width: 100%;
  height: 45px;
  margin-top: 6px;
  border: none;
  border-radius: 10px;
  background: #0f172a;
  color: #ffffff;
  font-size: 14.5px;
  font-weight: 500;
  letter-spacing: 0.01em;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  cursor: pointer;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.16), inset 0 1px 0 rgba(255, 255, 255, 0.12);
  transition: all 0.18s var(--ease);
}

.auth-submit:hover:not(:disabled) {
  background: #1e293b;
  transform: translateY(-1px);
  box-shadow: 0 8px 20px -6px rgba(15, 23, 42, 0.28);
}

.auth-submit:active:not(:disabled) {
  transform: translateY(0);
}

.auth-submit:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.btn-spinner {
  width: 15px;
  height: 15px;
  border: 2px solid rgba(255, 255, 255, 0.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.auth-foot {
  margin-top: 28px;
  padding-top: 18px;
  border-top: 1px solid var(--border);
  display: flex;
  justify-content: center;
  gap: 8px;
  font-size: 12px;
  color: var(--muted);
}

@media (max-width: 960px) {
  .auth-shell {
    grid-template-columns: 1fr;
    background: radial-gradient(circle at 50% 0%, #eef2ff 0%, #f6f7f9 55%, #f6f7f9 100%);
  }
  .auth-showcase {
    display: none;
  }
  .auth-panel {
    background: transparent;
    padding: 28px 18px;
  }
  .auth-box {
    background: #ffffff;
    border: 1px solid var(--border);
    border-radius: 18px;
    padding: 28px 24px 24px;
    box-shadow: 0 10px 34px -12px rgba(15, 23, 42, 0.08);
    max-width: 410px;
  }
  .mobile-brand {
    display: inline-flex;
  }
  .auth-title {
    font-size: 22px;
  }
}
</style>

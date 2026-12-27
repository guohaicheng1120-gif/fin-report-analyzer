import { createRouter, createWebHistory } from 'vue-router'
import { isLoggedIn } from '../utils/auth'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) return savedPosition
    return { top: 0, behavior: 'smooth' }
  },
  routes: [
    { path: '/login', name: 'login', component: () => import('../views/LoginView.vue'), meta: { public: true } },
    { path: '/', name: 'home', component: () => import('../views/HomeView.vue') },
    { path: '/dashboard', name: 'dashboard', component: () => import('../views/DashboardView.vue') },
    { path: '/reports/:id', name: 'report-detail', component: () => import('../views/ReportDetailView.vue'), props: true },
    { path: '/compare', name: 'compare', component: () => import('../views/CompareView.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach((to) => {
  if (!to.meta.public && !isLoggedIn()) {
    return { name: 'login' }
  }
  if (to.name === 'login' && isLoggedIn()) {
    return { name: 'home' }
  }
})

// 防止发版更新静态资源哈希后，旧页面点击懒加载路由出现“点不动”：自动刷新到目标新页面（带防循环保护）
function recoverStaleChunk(targetPath) {
  const key = 'chunk_reload_ts'
  const last = Number(sessionStorage.getItem(key) || 0)
  if (Date.now() - last < 8000) return
  sessionStorage.setItem(key, String(Date.now()))
  window.location.assign(targetPath || window.location.href)
}

router.onError((err, to) => {
  const msg = String(err?.message || err || '')
  if (/Failed to fetch dynamically imported module|Importing a module script failed|Loading chunk/i.test(msg)) {
    recoverStaleChunk(to?.fullPath)
  }
})

if (typeof window !== 'undefined') {
  window.addEventListener('vite:preloadError', (event) => {
    event.preventDefault()
    recoverStaleChunk(window.location.href)
  })
}

export default router

import { createRouter, createWebHistory } from 'vue-router'
import HomeView from '../views/HomeView.vue'
import ReportDetailView from '../views/ReportDetailView.vue'
import CompareView from '../views/CompareView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: HomeView },
    { path: '/reports/:id', name: 'report-detail', component: ReportDetailView, props: true },
    { path: '/compare', name: 'compare', component: CompareView },
  ],
})

export default router

import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import { installInteractDirectives } from './directives/interact'
import './style.css'

const app = createApp(App)
installInteractDirectives(app)
app.use(router)
router.isReady().then(() => {
  app.mount('#app')
})

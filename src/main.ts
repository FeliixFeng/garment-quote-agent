import { createApp } from 'vue'
import App from './App.vue'
import { router } from './router'
import '@fontsource-variable/dm-sans/wght.css'
import '@fontsource-variable/noto-sans-sc/index.css'
import '@fontsource-variable/noto-serif-sc/index.css'
import './style.css'

createApp(App).use(router).mount('#app')

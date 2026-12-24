<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { Clock3, MessageCircle, SwatchBook } from 'lucide-vue-next'

const route = useRoute()
const health = ref<{ chat?: boolean; embedding?: boolean }>({})
onMounted(async () => {
  try {
    const response = await fetch('/api/health')
    if (response.ok) health.value = await response.json()
  } catch { /* status is informative, not required to navigate */ }
})
</script>

<template>
  <div class="app-shell">
    <header class="topbar">
      <RouterLink class="brand" to="/" aria-label="织见首页">
        <span class="brand-mark"><SwatchBook :size="21" stroke-width="1.7" /></span>
        <span class="brand-copy"><b>织见</b><small>FABRIC, WITH INSIGHT</small></span>
      </RouterLink>
      <div class="topbar-right">
        <div class="system-status"><span class="status-dot" :class="health.chat ? 'online' : 'checking'"></span>{{ health.chat ? '智能顾问在线' : '顾问连接中' }}</div>
        <nav class="main-nav" aria-label="主导航">
          <RouterLink to="/" :class="{ active: route.name === 'consult' }"><MessageCircle :size="16" />开始咨询</RouterLink>
          <RouterLink to="/history" :class="{ active: route.name !== 'consult' }"><Clock3 :size="16" />咨询档案</RouterLink>
        </nav>
      </div>
    </header>
    <RouterView />
    <footer><RouterLink class="footer-brand" to="/"><span>织见</span> — 让每一次穿着，都多一点了解。</RouterLink><span>课程演示项目 · 非检测或购买结论</span></footer>
  </div>
</template>

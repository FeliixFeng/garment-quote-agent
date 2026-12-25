<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { Clock3, MessageCircle, SwatchBook } from 'lucide-vue-next'
import { healthDetail, serviceState, type Health } from './health'

const route = useRoute()
const health = ref<Health | null>(null)
const healthFailed = ref(false)
const chatState = computed(() => serviceState(health.value, 'chat', healthFailed.value))
const chatLabel = computed(() => ({
  reachable: '智能顾问已连接',
  unreachable: '智能顾问暂不可用',
  unconfigured: '智能顾问未配置',
  checking: '正在检查服务状态',
  unknown: '服务状态未知',
}[chatState.value]))
const chatDetail = computed(() => healthDetail(health.value, 'chat', healthFailed.value))
onMounted(async () => {
  try {
    const response = await fetch('/api/health')
    if (!response.ok) throw new Error('unhealthy')
    health.value = await response.json()
  } catch { healthFailed.value = true }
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
        <div class="system-status" role="status" :title="chatDetail" :aria-label="`${chatLabel}。${chatDetail}`">
          <span class="status-dot" :class="chatState === 'reachable' ? 'online' : chatState === 'checking' ? 'checking' : chatState === 'unconfigured' ? 'unknown' : 'offline'"></span>{{ chatLabel }}
        </div>
        <nav class="main-nav" aria-label="主导航">
          <RouterLink to="/consult" :class="{ active: route.name === 'consult' }"><MessageCircle :size="16" />开始咨询</RouterLink>
          <RouterLink to="/history" :class="{ active: route.name === 'history' || route.name === 'history-detail' }"><Clock3 :size="16" />咨询档案</RouterLink>
        </nav>
      </div>
    </header>
    <RouterView />
    <footer><RouterLink class="footer-brand" to="/"><span>织见</span> — 让每一次穿着，都多一点了解。</RouterLink><span>课程演示项目 · 非检测或购买结论</span></footer>
  </div>
</template>

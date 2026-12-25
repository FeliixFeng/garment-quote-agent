<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { ClipboardList, FileCheck2, FolderArchive, ScanLine, SwatchBook } from 'lucide-vue-next'
import { getHealth } from './api'

const route = useRoute()
const healthState = ref<'checking' | 'reachable' | 'unreachable' | 'unconfigured' | 'unknown'>('checking')

const chatLabel = computed(() => ({
  reachable: '视觉服务已连接',
  unreachable: '视觉服务暂不可用',
  unconfigured: '视觉服务未配置',
  checking: '正在检查服务状态',
  unknown: '服务状态未知',
}[healthState.value]))

onMounted(async () => {
  try {
    const health = await getHealth()
    healthState.value = health.chat_status === 'reachable' ? 'reachable' : health.chat_status === 'unreachable' ? 'unreachable' : health.chat_status === 'unconfigured' ? 'unconfigured' : 'unknown'
  } catch { healthState.value = 'unreachable' }
})
</script>

<template>
  <div class="app-shell">
    <header class="topbar">
      <RouterLink class="brand" to="/" aria-label="织见质检首页">
        <span class="brand-mark"><SwatchBook :size="22" stroke-width="1.7" /></span>
        <span class="brand-copy"><b>织见</b><small>成衣外观质检 · 缝制完成后的取证与处置建议</small></span>
      </RouterLink>
      <div class="topbar-right">
        <div class="system-status" role="status" aria-live="polite">
          <span class="status-dot" :class="healthState === 'reachable' ? 'online' : healthState === 'checking' ? 'checking' : 'unknown'"></span>
          {{ chatLabel }}
        </div>
        <nav class="main-nav" aria-label="主导航">
          <RouterLink to="/" :class="{ active: route.name === 'home' }"><ScanLine :size="16" />质检工作台</RouterLink>
          <RouterLink to="/cases" :class="{ active: route.name === 'cases' }"><ClipboardList :size="16" />检验案卷</RouterLink>
          <RouterLink to="/rules" :class="{ active: route.name === 'rules' }"><FileCheck2 :size="16" />规则与边界</RouterLink>
        </nav>
      </div>
    </header>
    <RouterView />
    <footer>
      <span class="footer-brand"><span>织见</span> · 教学演示程序，仅辅助检查约定成衣的可见外观。</span>
      <span>非检测 / 认证 / 企业质量凭证 · 非正式标准</span>
      <span class="footer-mark"><FolderArchive :size="12" />本地留痕</span>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { ArrowLeft, ArrowUpRight, CalendarDays, FileImage, MessageCircle, Pencil, Search, ShieldCheck, SwatchBook, Trash2 } from 'lucide-vue-next'

type Turn = { id: number; user_text: string; assistant_text: string; image_name?: string | null; knowledge: { id: string; title: string; text: string; source: string }[]; created_at: string; turn_index: number }
type Session = { id: string; title: string; created_at: string; updated_at: string; message_count: number; image_name?: string | null }
const route = useRoute()
const router = useRouter()
const items = ref<Session[]>([])
const turns = ref<Turn[]>([])
const query = ref('')
const loading = ref(true)
const detailLoading = ref(false)
const selectedId = computed(() => typeof route.params.id === 'string' ? route.params.id : null)
const selected = computed(() => items.value.find(item => item.id === selectedId.value) || null)
const grouped = computed(() => {
  const groups = new Map<string, Session[]>()
  for (const item of items.value) {
    const date = new Date(item.updated_at.replace(' ', 'T') + (item.updated_at.includes('Z') ? '' : 'Z'))
    const key = Number.isNaN(date.getTime()) ? '更早的记录' : new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'long' }).format(date)
    groups.set(key, [...(groups.get(key) || []), item])
  }
  return [...groups.entries()]
})
function dateText(value: string) {
  const date = new Date(value.replace(' ', 'T') + (value.includes('Z') ? '' : 'Z'))
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(date)
}
async function loadSessions() {
  const response = await fetch(`/api/sessions?limit=200&q=${encodeURIComponent(query.value)}`)
  if (response.ok) items.value = (await response.json()).items
}
async function loadDetail(id: string | null) {
  turns.value = []
  if (!id) return
  detailLoading.value = true
  try {
    const response = await fetch(`/api/sessions/${encodeURIComponent(id)}`)
    if (response.ok) turns.value = (await response.json()).messages
  } finally { detailLoading.value = false }
}
let searchTimer: ReturnType<typeof setTimeout> | undefined
watch(query, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => { void loadSessions() }, 180)
})
watch(selectedId, id => { void loadDetail(id) }, { immediate: true })
onMounted(async () => {
  try { await loadSessions() } finally { loading.value = false }
})
async function rename(item: Session) {
  const title = window.prompt('为这段咨询设置名称', item.title)
  if (title === null || !title.trim()) return
  const response = await fetch(`/api/sessions/${encodeURIComponent(item.id)}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: title.trim() }) })
  if (response.ok) await loadSessions()
}
async function remove(item: Session) {
  if (!window.confirm(`删除“${item.title}”及其中的所有咨询？此操作无法撤销。`)) return
  const response = await fetch(`/api/sessions/${encodeURIComponent(item.id)}`, { method: 'DELETE' })
  if (response.ok) {
    items.value = items.value.filter(entry => entry.id !== item.id)
    if (selectedId.value === item.id) await router.push('/history')
  }
}
</script>

<template>
  <main class="history-page">
    <section class="history-intro"><div><div class="eyebrow"><span class="eyebrow-line"></span> YOUR TEXTILE JOURNAL</div><h1>咨询档案<span>。</span></h1><p>每段对话都会作为一份独立档案保存。<br>你可以回来继续，也可以整理或删除它。</p></div><div class="archive-stamp"><SwatchBook :size="27" /><span>织物<br>与日常</span><i>EST. 2026</i></div></section>
    <section class="history-toolbar"><div class="archive-count"><strong>{{ items.length }}</strong><span>段咨询会话</span><i></i><span>保存在这台设备</span></div><label class="history-search"><Search :size="16" /><input v-model="query" placeholder="搜索会话标题或问题"><kbd>⌘ K</kbd></label></section>
    <div class="archive-layout">
      <section class="archive-list" aria-label="咨询会话">
        <div v-if="loading" class="archive-empty">正在整理你的咨询档案…</div>
        <div v-else-if="!items.length" class="archive-empty"><span class="archive-empty-mark"><SwatchBook :size="22" /></span><strong>{{ query ? '没有匹配的会话' : '这里还没有咨询记录' }}</strong><p>{{ query ? '试试其他关键词。' : '开始一段咨询后，它会自动保存在这里。' }}</p><RouterLink v-if="!query" to="/consult" class="empty-cta">开始第一次咨询 <ArrowUpRight :size="15" /></RouterLink></div>
        <section v-for="([month, entries]) in grouped" :key="month" class="archive-month"><h2><CalendarDays :size="15" />{{ month }}<span>{{ entries.length }} 段会话</span></h2><div v-for="item in entries" :key="item.id" class="archive-row-wrap"><RouterLink :to="`/history/${item.id}`" class="archive-row" :class="{ selected: selectedId === item.id }"><span class="archive-row-mark"><FileImage v-if="item.image_name" :size="17" /><MessageCircle v-else :size="17" /></span><span class="archive-row-content"><strong>{{ item.title }}</strong><small>{{ item.message_count }} 轮对话{{ item.image_name ? ` · 最近图片：${item.image_name}` : '' }}</small></span><time>{{ dateText(item.updated_at) }}</time><ArrowUpRight :size="16" class="archive-row-arrow" /></RouterLink><div class="archive-row-actions"><button type="button" :aria-label="`重命名 ${item.title}`" title="重命名" @click="rename(item)"><Pencil :size="14" /></button><button type="button" :aria-label="`删除 ${item.title}`" title="删除会话" @click="remove(item)"><Trash2 :size="14" /></button></div></div></section>
      </section>
      <aside class="archive-detail">
        <template v-if="selected"><RouterLink to="/history" class="back-to-list"><ArrowLeft :size="14" /> 返回全部记录</RouterLink><div class="detail-date">{{ dateText(selected.updated_at) }} · {{ turns.length }} 轮咨询</div><h2 class="detail-question">{{ selected.title }}</h2><div v-if="detailLoading" class="archive-empty">正在载入对话…</div><template v-else><article v-for="turn in turns" :key="turn.id" class="session-turn"><div class="detail-question-label">第 {{ turn.turn_index }} 轮 · 你的问题</div><p class="turn-question">{{ turn.user_text }}</p><div v-if="turn.image_name" class="detail-image-note"><FileImage :size="15" />参考图片：{{ turn.image_name }}</div><div class="detail-answer-label"><span><SwatchBook :size="15" /> 织见的建议</span><time>{{ dateText(turn.created_at) }}</time></div><div class="detail-answer">{{ turn.assistant_text }}</div><section v-if="turn.knowledge?.length" class="detail-evidence"><h3>本轮参考知识</h3><article v-for="source in turn.knowledge" :key="source.id"><strong>{{ source.title }}</strong><p>{{ source.text }}</p><small>{{ source.id }} · {{ source.source }}</small></article></section></article><RouterLink :to="{ path: '/consult', query: { session: selected.id } }" class="empty-cta">继续这段咨询 <ArrowUpRight :size="15" /></RouterLink></template><div class="detail-safe"><ShieldCheck :size="15" /> 仅供参考，重要信息请核对标签原文。</div></template>
        <div v-else class="detail-placeholder"><span class="placeholder-icon"><SwatchBook :size="21" /></span><strong>选择一段会话</strong><p>查看完整多轮对话，或继续咨询、重命名与删除档案。</p><span class="placeholder-rule"></span><small>YOUR QUESTIONS, CAREFULLY KEPT</small></div>
      </aside>
    </div>
  </main>
</template>

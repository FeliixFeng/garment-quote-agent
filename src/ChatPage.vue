<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowUpRight, Check, CircleHelp, FileImage, Leaf, LoaderCircle,
  RotateCcw, ShieldCheck, Sparkles, SwatchBook, UploadCloud, X,
} from 'lucide-vue-next'
import { healthDetail, serviceState, type Health } from './health'
import type { ConsultResponse, Turn } from './models'
import ConversationTurn from './ConversationTurn.vue'

type PendingTurn = { key: string; text: string; imageName?: string }

const route = useRoute()
const router = useRouter()
const sessionId = ref<string | null>(typeof route.query.session === 'string' ? route.query.session : null)
const turns = ref<Turn[]>([])
const sessionTitle = ref('新咨询')
const message = ref('')
const image = ref<File | null>(null)
const previewUrl = ref('')
const busy = ref(false)
const error = ref('')
const retryHint = ref(false)
const pending = ref<PendingTurn | null>(null)
const health = ref<Health | null>(null)
const healthFailed = ref(false)
const embeddingState = computed(() => serviceState(health.value, 'embedding', healthFailed.value))
const embeddingLabel = computed(() => ({
  reachable: '知识检索已连接',
  unreachable: '知识检索暂不可用',
  unconfigured: '知识检索未配置',
  checking: '正在检查知识检索',
  unknown: '知识检索状态未知',
}[embeddingState.value]))
const embeddingDetail = computed(() => healthDetail(health.value, 'embedding', healthFailed.value))
const uploadInput = ref<HTMLInputElement | null>(null)
const thread = ref<HTMLElement | null>(null)
const question = ref<HTMLTextAreaElement | null>(null)
const canSubmit = computed(() => message.value.trim().length >= 2 && !busy.value)
const compactComposer = computed(() => turns.value.length > 0 || pending.value !== null)
const suggestions = [
  '这件衬衫夏天通勤穿会不会闷？',
  '帮我看一下这张洗护标签',
  '预算 300 元，想买一件好打理棉衬衫',
]

let mounted = true
let requestSerial = 0
let scrollFrame = 0
const reduceMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
function scrollToLatest(behavior: ScrollBehavior = 'smooth') {
  // Own the transcript's scrollTop. Short turns settle above the composer;
  // long answers start at the top of the reading pane so the reader can follow
  // them in order. The page, masthead and composer never move.
  const region = thread.value
  if (!region) return
  cancelAnimationFrame(scrollFrame)
  const apply = () => {
    if (!mounted || thread.value !== region) return
    const turn = region.querySelector<HTMLElement>('.zc-turn:last-child')
    if (!turn) return
    const box = region.getBoundingClientRect()
    const turnBox = turn.getBoundingClientRect()
    const turnTop = turnBox.top - box.top + region.scrollTop
    const turnBottom = turnBox.bottom - box.top + region.scrollTop
    const reply = turn.querySelector<HTMLElement>('.zc-answer-card')
    const replyBox = reply?.getBoundingClientRect()
    const replyTop = replyBox ? replyBox.top - box.top + region.scrollTop : turnTop
    const replyBottom = replyBox ? replyBox.bottom - box.top + region.scrollTop : turnBottom
    const inset = 14
    const room = region.clientHeight - inset * 2
    // Align the bottom of a whole exchange when it fits. If only the answer
    // fits, show the whole answer; if it is longer than the pane, begin at its
    // opening and let the user scroll through the rest inside this region.
    const target = replyBottom - replyTop > room
      ? replyTop - inset
      : Math.max(turnTop - inset, turnBottom - region.clientHeight + inset, replyTop - region.clientHeight + inset * 2)
    const scrollTop = Math.max(0, Math.min(target, region.scrollHeight - region.clientHeight))
    region.scrollTo({ top: scrollTop, behavior: reduceMotion() ? 'auto' : behavior })
  }
  if (behavior === 'smooth' && !reduceMotion()) scrollFrame = requestAnimationFrame(apply)
  else apply()
}

onMounted(async () => {
  try {
    const healthRes = await fetch('/api/health')
    if (!healthRes.ok) throw new Error('unhealthy')
    const data = await healthRes.json()
    if (mounted) health.value = data
  } catch { if (mounted) healthFailed.value = true }
  const requested = sessionId.value
  if (requested) await loadSession(requested)
})
onBeforeUnmount(() => {
  mounted = false
  cancelAnimationFrame(scrollFrame)
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
})

async function loadSession(id: string) {
  const serial = ++requestSerial
  try {
    const response = await fetch(`/api/sessions/${encodeURIComponent(id)}`)
    const data = response.ok ? await response.json() : null
    if (!mounted || serial !== requestSerial) return
    if (!data) throw new Error('没有找到这段咨询会话。')
    sessionTitle.value = data.session.title
    turns.value = data.messages ?? []
    sessionId.value = id
    error.value = ''
    retryHint.value = false
    if (turns.value.length) { await nextTick(); scrollToLatest('auto') }
  } catch (cause) {
    if (!mounted || serial !== requestSerial) return
    error.value = cause instanceof Error ? cause.message : '会话读取失败。'
    sessionId.value = null
  }
}

watch(message, () => { if (error.value && !busy.value) error.value = '' })

function chooseImage(file?: File) {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  image.value = file ?? null
  previewUrl.value = file ? URL.createObjectURL(file) : ''
  error.value = ''
}
function onFileChange(event: Event) {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0]
  if (!file) return
  if (!file.type.startsWith('image/')) { error.value = '请选择 JPG、PNG、WEBP 或 GIF 图片。'; target.value = ''; return }
  if (file.size > 8 * 1024 * 1024) { error.value = '图片不能超过 8 MB。'; target.value = ''; return }
  chooseImage(file)
}
function onDrop(event: DragEvent) {
  if (busy.value) return
  const file = event.dataTransfer?.files[0]
  if (!file) return
  if (!file.type.startsWith('image/')) { error.value = '请选择 JPG、PNG、WEBP 或 GIF 图片。'; return }
  if (file.size > 8 * 1024 * 1024) { error.value = '图片不能超过 8 MB。'; return }
  chooseImage(file)
}
async function submit() {
  if (!canSubmit.value) return
  const text = message.value.trim()
  const file = image.value
  const priorSession = sessionId.value
  const serial = ++requestSerial
  busy.value = true
  error.value = ''
  retryHint.value = false
  pending.value = { key: `pending-${serial}`, text, imageName: file?.name }
  // The user turn appears immediately above the composer. Keep the draft until
  // the request succeeds so a network/API error can be retried without retyping.
  message.value = ''
  chooseImage()
  await nextTick()
  scrollToLatest('smooth')
  const body = new FormData()
  body.append('message', text)
  if (priorSession) body.append('session_id', priorSession)
  if (file) body.append('image', file)
  try {
    const response = await fetch('/api/consult', { method: 'POST', body })
    const data = (await response.json()) as ConsultResponse
    if (!response.ok) throw new Error(data.detail || '请求未能完成，请稍后重试。')
    if (!mounted || serial !== requestSerial) return
    const nextId = data.session_id || priorSession
    if (!nextId) throw new Error('没有收到会话编号，请刷新页面确认本次回答是否已保存。')
    if (route.query.session !== nextId) await router.replace({ path: '/', query: { session: nextId } })
    if (serial !== requestSerial || !mounted) return
    const detail = await fetch(`/api/sessions/${encodeURIComponent(nextId)}`)
    const saved = detail.ok ? await detail.json() : null
    if (!mounted || serial !== requestSerial) return
    if (saved?.messages?.length) {
      // Reload the saved turn (including cards) from the same API used by history.
      turns.value = saved.messages
    } else {
      // The POST succeeded even if the readback failed. Never lose the answer
      // that the server just returned; the next successful reload restores it.
      turns.value = [...turns.value, {
        id: Date.now(), turn_index: (turns.value.at(-1)?.turn_index ?? 0) + 1,
        user_text: text, assistant_text: data.answer, image_name: data.image_name ?? file?.name ?? null,
        knowledge: data.knowledge ?? [], products: data.products ?? [],
      }]
    }
    sessionId.value = nextId
    sessionTitle.value = data.session_title || saved?.session?.title || sessionTitle.value
    pending.value = null
    await nextTick()
    scrollToLatest('smooth')
  } catch (cause) {
    if (!mounted || serial !== requestSerial) return
    pending.value = null
    if (serial === requestSerial && !message.value.trim()) message.value = text
    if (serial === requestSerial && file && !image.value) chooseImage(file)
    error.value = cause instanceof Error ? cause.message : '网络连接出现问题，请稍后重试。'
    retryHint.value = true
    await nextTick()
    scrollToLatest('auto')
  } finally {
    if (serial === requestSerial) busy.value = false
  }
}
async function startNewSession() {
  if (busy.value) return
  ++requestSerial
  pending.value = null
  sessionId.value = null
  turns.value = []
  sessionTitle.value = '新咨询'
  message.value = ''
  chooseImage()
  error.value = ''
  retryHint.value = false
  cancelAnimationFrame(scrollFrame)
  await router.replace('/')
  await nextTick()
  thread.value?.scrollTo({ top: 0 })
  question.value?.focus()
}

function startSuggestion(text: string) {
  message.value = text
  nextTick(() => {
    question.value?.focus()
    question.value?.scrollIntoView({ behavior: reduceMotion() ? 'auto' : 'smooth', block: 'nearest' })
  })
}
</script>

<template>
  <div class="chat-page">
    <main id="top" class="chat-main">
      <header class="intro">
        <div class="intro-copy">
          <span class="eyebrow">面料顾问</span>
          <h1>懂面料，也懂你的<span>选择。</span></h1>
          <p>把看不懂的服装信息，变成更笃定的选择。</p>
        </div>
        <button v-if="turns.length" type="button" class="reset-button" :disabled="busy" @click="startNewSession"><RotateCcw :size="13" aria-hidden="true" />新咨询</button>
      </header>

      <section class="chat-workspace" :class="{ 'is-active': turns.length > 0 || pending }" aria-label="面料咨询对话" @dragover.prevent @drop.prevent="onDrop">
        <div ref="thread" class="chat-transcript" role="log" aria-label="咨询消息" aria-live="polite" tabindex="0" :aria-busy="busy">
          <div v-if="!turns.length && !pending" class="chat-welcome">
            <div class="welcome-copy">
              <span class="welcome-kicker">从一件具体的事开始</span>
              <h2>今天，想了解哪件衣物？</h2>
              <p>说说你的穿着场景、预算或顾虑，也可以附一张商品图或洗护标。</p>
              <div class="suggestion-row" aria-label="试试这样问">
                <button v-for="(suggestion, index) in suggestions" :key="suggestion" type="button" class="suggestion-chip" :disabled="busy" @click="startSuggestion(suggestion)">
                  <Sparkles v-if="index === 0" :size="13" aria-hidden="true" /><Leaf v-else-if="index === 1" :size="13" aria-hidden="true" /><CircleHelp v-else :size="13" aria-hidden="true" />{{ suggestion }}
                </button>
              </div>
            </div>
            <aside class="welcome-guide" aria-label="咨询方式与边界">
              <div class="welcome-guide-title"><SwatchBook :size="16" aria-hidden="true" /><strong>不止看见，更帮你看懂。</strong></div>
              <ul>
                <li><span>01</span>读懂面料成分与商品信息</li>
                <li><span>02</span>解释洗护标识与日常打理</li>
                <li><span>03</span>结合预算与场景比较选择</li>
              </ul>
              <p class="guide-note"><span>!</span>照片不能证明纤维成分或真伪。看不清的地方会明确说明待核实。</p>
              <div class="knowledge-status" role="status" :title="embeddingDetail" :aria-label="`${embeddingLabel}。${embeddingDetail}`">
                <span class="status-orbit"><span :class="embeddingState === 'reachable' ? 'online' : embeddingState === 'checking' ? 'checking' : embeddingState === 'unconfigured' ? 'unknown' : 'offline'"></span></span>
                <strong>{{ embeddingLabel }}</strong>
                <span v-if="embeddingState === 'reachable'" class="status-check"><Check :size="13" aria-hidden="true" /></span>
              </div>
              <p v-if="healthFailed || embeddingState === 'unreachable' || embeddingState === 'unconfigured'" class="status-detail" role="alert">{{ embeddingDetail }}</p>
            </aside>
          </div>

          <div v-else class="transcript-inner">
            <div v-if="turns.length" class="transcript-head">
              <span class="transcript-title"><span>TEXTILE CONSULTATION</span><strong>{{ sessionTitle }}</strong></span>
              <span class="conversation-count">共 {{ turns.length }} 轮咨询</span>
            </div>
            <ConversationTurn v-for="(turn, index) in turns" :key="turn.id" :turn="turn" :index="index" />
            <article v-if="pending" class="zc-turn zc-pending-turn" :aria-label="`第 ${turns.length + 1} 轮对话，正在等待回复`">
              <div class="zc-user-row"><div class="zc-user-bubble"><div class="zc-user-caption"><span>你</span><small>第 {{ turns.length + 1 }} 轮</small></div><p class="zc-user-text">{{ pending.text }}</p><span v-if="pending.imageName" class="zc-image-note"><FileImage :size="14" aria-hidden="true" />随本轮上传：{{ pending.imageName }}</span></div></div>
              <div class="zc-assistant-row"><div class="zc-assistant-mark" aria-hidden="true">织</div><div class="zc-assistant-column"><div class="zc-assistant-line" aria-hidden="true"></div><section class="zc-answer-card zc-thinking" aria-live="polite"><div class="thinking-visual" aria-hidden="true"><span></span><span></span><span></span></div><div><strong>正在整理面料线索</strong><p>理解图片与描述 · 检索知识卡 · 整理建议</p></div><LoaderCircle :size="17" class="spin thinking-spin" aria-hidden="true" /></section></div></div>
            </article>
          </div>
        </div>

        <div class="chat-composer">
          <form class="composer-form" @submit.prevent="submit">
            <label class="sr-only" for="question">我想了解</label>
            <div class="textarea-wrap">
              <textarea id="question" ref="question" v-model="message" name="message" maxlength="6000" :rows="compactComposer ? 1 : 2" :placeholder="turns.length ? '继续追问，例如：那它应该怎么洗？' : '例如：想找一件夏天通勤穿的衬衫，预算 300 元以内……'" :readonly="busy" @keydown.meta.enter.prevent="submit" @keydown.ctrl.enter.prevent="submit"></textarea>
              <div class="textarea-meta"><span class="send-hint"><span class="keyboard-key">⌘</span> + Enter 发送</span><span aria-hidden="true">{{ message.length }} / 6000</span></div>
            </div>
            <div v-if="image" class="image-preview"><img :src="previewUrl" :alt="image.name"><div class="preview-info"><FileImage :size="16" aria-hidden="true" /><span><strong>{{ image.name }}</strong><small>{{ (image.size / 1024 / 1024).toFixed(2) }} MB · 图片已就绪</small></span></div><button class="remove-image" type="button" aria-label="移除图片" :disabled="busy" @click="chooseImage()"><X :size="16" aria-hidden="true" /></button></div>
            <div class="composer-actions">
              <div class="composer-attachments" aria-label="附加图片">
                <button type="button" class="attach-button" :disabled="busy" title="支持 JPG / PNG / WEBP / GIF，≤ 8 MB" @click="uploadInput?.click()"><UploadCloud :size="15" aria-hidden="true" />添加图片<span>选填</span></button>
                <input ref="uploadInput" type="file" accept="image/jpeg,image/png,image/webp,image/gif" hidden @change="onFileChange">
                <span class="local-note"><ShieldCheck :size="13" aria-hidden="true" />本地记录</span>
              </div>
              <button class="submit-button" type="submit" :disabled="!canSubmit"><span>{{ busy ? '正在整理线索…' : turns.length ? '发送追问' : '开始咨询' }}</span><LoaderCircle v-if="busy" :size="17" class="spin" aria-hidden="true" /><ArrowUpRight v-else :size="17" aria-hidden="true" /></button>
            </div>
            <div v-if="error" class="error-banner" role="alert"><CircleHelp :size="15" aria-hidden="true" /><span>{{ error }}<small v-if="retryHint && message.trim()">草稿已保留，可检查后重试。</small></span></div>
            <p class="composer-foot">图片只用于本次分析。重要成分与洗护信息，请以标签原文为准。<span>JPG / PNG / WEBP · ≤ 8 MB</span></p>
            <div class="drop-hint" aria-hidden="true">也可以把商品或洗护标图片拖到这里</div>
          </form>
        </div>
      </section>
    </main>
  </div>
</template>

<style src="./chat-workspace.css"></style>

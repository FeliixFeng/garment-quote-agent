<template>
  <div class="chat-page">
    <main id="top" class="chat-main" :class="{ 'is-conversing': isActive }">
      <header class="consult-head">
        <div class="consult-head-copy">
          <RouterLink to="/" class="back-home"><ArrowLeft :size="14" aria-hidden="true" /><span>返回首页</span></RouterLink>
          <div class="eyebrow"><span class="eyebrow-line"></span> YOUR TEXTILE CONSULTATION</div>
          <h1>面料顾问<span>。</span></h1>
          <p>把看到的、担心的都说出来，我们从一条线索开始。</p>
        </div>
        <div class="consult-head-side">
          <div class="desk-status" role="status" :title="embeddingDetail" :aria-label="`${embeddingLabel}。${embeddingDetail}`">
            <span class="status-orbit"><span :class="embeddingState === 'reachable' ? 'online' : embeddingState === 'checking' ? 'checking' : embeddingState === 'unconfigured' ? 'unknown' : 'offline'"></span></span>
            <span><strong>{{ embeddingLabel }}</strong><small>每一项建议，都尽量有据可查</small></span>
          </div>
          <div class="consult-head-actions">
            <RouterLink to="/history" class="head-text-link">咨询档案 <ArrowUpRight :size="14" aria-hidden="true" /></RouterLink>
            <button v-if="isActive" type="button" class="reset-button" :disabled="busy" @click="startNewSession"><Plus :size="14" aria-hidden="true" /> 新对话</button>
          </div>
        </div>
      </header>

      <section class="chat-workspace" :class="{ 'is-active': isActive }" aria-label="面料咨询对话" @dragover.prevent @drop.prevent="onDrop">
        <div ref="thread" class="chat-transcript" role="log" aria-label="咨询消息" aria-live="polite" tabindex="0" :aria-busy="busy">
          <section v-if="!isActive" class="chat-welcome" aria-label="开始一段新对话">
            <div class="welcome-copy">
              <div class="welcome-seal" aria-hidden="true"><span class="welcome-seal-rings"></span><span class="welcome-seal-glyph">织</span></div>
              <span class="welcome-kicker">从一件具体的事开始</span>
              <h2>今天，想了解<br><em>哪件衣物？</em></h2>
              <p>说说你的穿着场景、预算或顾虑。<br class="welcome-copy-break">也可以附上一张商品图或洗护标，让问题更具体。</p>
              <div class="starter-list" aria-label="试着这样问">
                <span class="starter-label">可以这样开始</span>
                <button v-for="(suggestion, index) in suggestions" :key="suggestion" type="button" class="starter-row" :disabled="busy" @click="startSuggestion(suggestion)">
                  <span class="starter-index">{{ String(index + 1).padStart(2, '0') }}</span>
                  <span class="starter-text">{{ suggestion }}</span>
                  <ArrowUpRight :size="17" aria-hidden="true" />
                </button>
              </div>
            </div>
            <aside class="welcome-guide" aria-label="咨询流程与边界">
              <div class="guide-art" aria-hidden="true"><span>织</span><i></i></div>
              <span class="welcome-guide-kicker">HOW WE TALK ABOUT FABRIC</span>
              <h3>先问清，<br>再说清。</h3>
              <ol class="guide-steps">
                <li><span>01</span><div><strong>说清问题</strong><p>描述衣物、穿着场景，或你的预算。</p></div></li>
                <li><span>02</span><div><strong>补全线索</strong><p>成分或洗护标签不清楚时，可以补图追问。</p></div></li>
                <li><span>03</span><div><strong>对照依据</strong><p>展开本轮知识卡，核对出处与不确定项。</p></div></li>
              </ol>
              <p class="guide-note"><ShieldCheck :size="15" aria-hidden="true" /><span>照片不能证明纤维成分或真伪。看不清的地方，我们会直说。</span></p>
            </aside>
          </section>

          <div v-else class="transcript-inner">
            <div v-if="turns.length" class="transcript-head">
              <div class="transcript-title"><span>CONVERSATION · 本次对话</span><strong>{{ sessionTitle }}</strong></div>
              <span class="conversation-count">共 {{ turns.length }} 轮</span>
            </div>
            <ConversationTurn v-for="(turn, index) in turns" :key="turn.id" :turn="turn" :index="index" />
            <article v-if="pending" class="zc-turn zc-pending-turn" :aria-label="`第 ${turns.length + 1} 轮对话，正在等待回复`">
              <div class="zc-user-row"><div class="zc-user-bubble"><div class="zc-user-caption"><span>你的提问</span><small>第 {{ turns.length + 1 }} 轮</small></div><p class="zc-user-text">{{ pending.text }}</p><span v-if="pending.imageName" class="zc-image-note"><FileImage :size="14" aria-hidden="true" />随本轮上传：{{ pending.imageName }}</span></div></div>
              <div class="zc-assistant-row"><div class="zc-assistant-mark" aria-hidden="true">织</div><div class="zc-assistant-column"><section class="zc-answer-card zc-thinking" aria-live="polite"><div class="thinking-visual" aria-hidden="true"><span></span><span></span><span></span></div><div><strong>正在整理面料线索</strong><p>理解图片与描述 · 检索知识卡 · 整理建议</p></div><LoaderCircle :size="18" class="spin thinking-spin" aria-hidden="true" /></section></div></div>
            </article>
          </div>
        </div>

        <div class="chat-composer">
          <form class="composer-form" @submit.prevent="submit">
            <div class="composer-box">
              <label class="sr-only" for="question">我想了解</label>
              <textarea id="question" ref="question" v-model="message" name="message" maxlength="6000" rows="1" placeholder="说说面料、衣物或预算…" :readonly="busy" @keydown.meta.enter.prevent="submit" @keydown.ctrl.enter.prevent="submit"></textarea>
              <div v-if="image" class="image-preview"><img :src="previewUrl" :alt="image.name"><div class="preview-info"><FileImage :size="16" aria-hidden="true" /><span><strong>{{ image.name }}</strong><small>{{ (image.size / 1024 / 1024).toFixed(2) }} MB · 图片已就绪</small></span></div><button class="remove-image" type="button" aria-label="移除图片" :disabled="busy" @click="chooseImage()"><X :size="16" aria-hidden="true" /></button></div>
              <div class="composer-toolbar">
                <div class="composer-attachments">
                  <button type="button" class="attach-button" :disabled="busy" title="支持 JPG / PNG / WEBP / GIF，≤ 8 MB" @click="uploadInput?.click()"><ImagePlus :size="17" aria-hidden="true" /><span>添加图片</span><small>选填</small></button>
                  <input ref="uploadInput" type="file" accept="image/jpeg,image/png,image/webp,image/gif" hidden @change="onFileChange">
                </div>
                <div class="composer-submit-area">
                  <span class="textarea-meta"><span class="send-hint"><span class="keyboard-key">⌘</span> + Enter</span><span aria-hidden="true">{{ message.length }} / 6000</span></span>
                  <button class="submit-button" type="submit" :disabled="!canSubmit"><span>{{ busy ? '正在整理线索…' : isActive ? '发送追问' : '开始对话' }}</span><LoaderCircle v-if="busy" :size="17" class="spin" aria-hidden="true" /><ArrowUpRight v-else :size="18" aria-hidden="true" /></button>
                </div>
              </div>
            </div>
            <div v-if="error" class="error-banner" role="alert"><CircleHelp :size="16" aria-hidden="true" /><span>{{ error }}<small v-if="retryHint && message.trim()">草稿已保留，可检查后重试。</small></span></div>
            <div class="composer-foot"><span><ShieldCheck :size="13" aria-hidden="true" /> 图片只用于本次分析，重要成分与洗护信息请以标签原文为准。</span><span>JPG / PNG / WEBP · ≤ 8 MB</span></div>
          </form>
        </div>
      </section>
    </main>
  </div>
</template>


<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import {
  ArrowLeft, ArrowUpRight, CircleHelp, FileImage, ImagePlus,
  LoaderCircle, Plus, ShieldCheck, X,
} from 'lucide-vue-next'
import { healthDetail, serviceState, type Health } from './health'
import { consultationDraft } from './draft'
import type { ConsultResponse, Turn } from './models'
import ConversationTurn from './ConversationTurn.vue'

type PendingTurn = { key: string; text: string; imageName?: string }

const route = useRoute()
const router = useRouter()
const sessionId = ref<string | null>(typeof route.query.session === 'string' ? route.query.session : null)
const turns = ref<Turn[]>([])
const sessionTitle = ref('新咨询')
const message = ref(consultationDraft.message)
const image = ref<File | null>(consultationDraft.image)
const previewUrl = ref(image.value ? URL.createObjectURL(image.value) : '')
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
const isActive = computed(() => turns.value.length > 0 || pending.value !== null)
const suggestions = [
  '这件衬衫夏天通勤穿会不会闷？',
  '帮我看一下这张洗护标签',
  '预算 300 元，想买一件好打理棉衬衫',
]

// Keep the homepage handoff alive until a request starts or a new chat opens.
watch(message, value => { consultationDraft.message = value }, { flush: 'sync' })

let mounted = true
let requestSerial = 0
let scrollFrame = 0
const reduceMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
function scrollToLatest(behavior: ScrollBehavior = 'smooth') {
  // Only the transcript scrolls. If the whole exchange fits, sit it above the
  // composer. Otherwise start at the top of the exchange, including the user's
  // new question; a long answer continues below inside the reading pane.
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
    const turnHeight = turnBox.height
    const inset = 14
    const room = region.clientHeight - inset * 2
    const target = turnHeight > room
      ? turnTop - inset
      : Math.max(0, turnBox.bottom - box.top + region.scrollTop - region.clientHeight + inset)
    region.scrollTo({ top: Math.max(0, Math.min(target, region.scrollHeight - region.clientHeight)), behavior: reduceMotion() ? 'auto' : behavior })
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

function chooseImage(file?: File | null) {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  image.value = file ?? null
  consultationDraft.image = image.value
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
  // Clear the handoff when this draft becomes a submitted turn. On failure the
  // text and file are restored to the composer (and the handoff) for retry.
  consultationDraft.message = ''
  consultationDraft.image = null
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
    if (route.query.session !== nextId) await router.replace({ path: '/consult', query: { session: nextId } })
    if (serial !== requestSerial || !mounted) return
    const detail = await fetch(`/api/sessions/${encodeURIComponent(nextId)}`)
    const saved = detail.ok ? await detail.json() : null
    if (!mounted || serial !== requestSerial) return
    if (saved?.messages?.length) {
      turns.value = saved.messages
    } else {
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
  await router.replace('/consult')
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

<style src="./chat-workspace.css"></style>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import {
  ArrowRight, ArrowUpRight, ChevronDown, Check, CircleHelp,
  FileImage, Leaf, LoaderCircle, Plus, RotateCcw, ShieldCheck,
  Sparkles, SwatchBook, UploadCloud, X,
} from 'lucide-vue-next'
import { healthDetail, serviceState, type Health } from './health'

type Knowledge = { id: string; title: string; text: string; source: string; score?: number }
type Product = { name: string; price: number; fiber: string; care: string; source: string; budget_status: "within_budget" | "over_budget" | "not_provided"; over_budget: boolean; tags: string[] }
type ConsultResponse = { answer: string; knowledge: Knowledge[]; products: Product[]; image_name?: string | null; detail?: string; session_id: string; session_title?: string; needs_clarification?: boolean }
type Turn = { id: number; user_text: string; assistant_text: string; image_name?: string | null; knowledge: Knowledge[]; created_at: string }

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
const answer = ref('')
const sources = ref<Knowledge[]>([])
const products = ref<Product[]>([])
const health = ref<Health | null>(null)
const healthFailed = ref(false)
const embeddingState = computed(() => serviceState(health.value, 'embedding', healthFailed.value))
const embeddingLabel = computed(() => ({
  reachable: 'Embedding 服务已连接',
  unreachable: 'Embedding 服务暂不可用',
  unconfigured: 'Embedding 服务未配置',
  checking: '正在检查 Embedding 状态',
  unknown: 'Embedding 状态未知',
}[embeddingState.value]))
const embeddingDetail = computed(() => healthDetail(health.value, 'embedding', healthFailed.value))
const embeddingHint = computed(() => ({
  reachable: '项目自编知识卡 · 检索服务可用',
  unreachable: '知识检索将跳过，仍可尝试基于文字与图片咨询',
  unconfigured: '请配置 Embedding 地址与模型，当前无法检索知识卡',
  checking: '仅表示检索服务状态，不代表回答准确率',
  unknown: '未能获取服务状态；仍可提交咨询，失败时检查后端',
}[embeddingState.value]))
const uploadInput = ref<HTMLInputElement | null>(null)
const answerHtml = computed(() => DOMPurify.sanitize(marked.parse(answer.value) as string))
const canSubmit = computed(() => message.value.trim().length >= 2 && !busy.value)

const suggestions = [
  '这件衬衫夏天通勤穿会不会闷？',
  '帮我看一下这张洗护标签',
  '预算 300 元，想买一件好打理的棉衬衫',
]

onMounted(async () => {
  try {
    try {
      const healthRes = await fetch('/api/health')
      if (!healthRes.ok) throw new Error('unhealthy')
      health.value = await healthRes.json()
    } catch { healthFailed.value = true }
  } catch { /* the consultation form remains available while status loads */ }
  if (sessionId.value) await loadSession(sessionId.value)
})

async function loadSession(id: string) {
  try {
    const response = await fetch(`/api/sessions/${encodeURIComponent(id)}`)
    if (!response.ok) throw new Error('没有找到这段咨询会话。')
    const data = await response.json()
    sessionTitle.value = data.session.title
    turns.value = data.messages
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '会话读取失败。'
    sessionId.value = null
  }
}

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
  const file = event.dataTransfer?.files[0]
  if (file) chooseImage(file)
}
async function submit() {
  if (!canSubmit.value) return
  busy.value = true
  error.value = ''
  answer.value = ''
  sources.value = []
  products.value = []
  const body = new FormData()
  body.append('message', message.value.trim())
  if (sessionId.value) body.append('session_id', sessionId.value)
  if (image.value) body.append('image', image.value)
  try {
    const response = await fetch('/api/consult', { method: 'POST', body })
    const data = (await response.json()) as ConsultResponse
    if (!response.ok) throw new Error(data.detail || '请求未能完成，请稍后重试。')
    answer.value = data.answer
    sources.value = data.knowledge
    products.value = data.products
    sessionId.value = data.session_id
    sessionTitle.value = data.session_title || sessionTitle.value
    if (route.query.session !== data.session_id) await router.replace({ path: '/', query: { session: data.session_id } })
    const detail = await fetch(`/api/sessions/${encodeURIComponent(data.session_id)}`)
    if (detail.ok) turns.value = (await detail.json()).messages
    message.value = ''
    chooseImage()
    await nextTick()
    document.querySelector('#result')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '网络连接出现问题，请稍后重试。'
  } finally { busy.value = false }
}
function startNewSession() {
  sessionId.value = null
  turns.value = []
  sessionTitle.value = '新咨询'
  message.value = ''
  answer.value = ''
  sources.value = []
  products.value = []
  chooseImage()
  router.replace('/')
}

function startSuggestion(text: string) {
  message.value = text
  document.querySelector('#question')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  nextTick(() => (document.querySelector('#question') as HTMLTextAreaElement | null)?.focus())
}

</script>

<template>
  <div class="app-shell">
    <section v-if="turns.length" class="conversation-thread" aria-label="本次会话记录">
      <div class="thread-heading"><div><span class="eyebrow">SAVED CONVERSATION</span><h2>{{ sessionTitle }}</h2></div><button type="button" class="reset-button" @click="startNewSession"><Plus :size="14" /> 新建会话</button></div>
      <article v-for="turn in turns" :key="turn.id" class="thread-turn"><div class="thread-user"><strong>你</strong><p>{{ turn.user_text }}</p><small v-if="turn.image_name">图片：{{ turn.image_name }}</small></div><div class="thread-assistant"><strong><SwatchBook :size="14" /> 织见</strong><p>{{ turn.assistant_text }}</p></div></article>
    </section>
    <main id="top">
      <section class="intro">
        <div class="intro-copy">
          <div class="eyebrow"><span class="eyebrow-line"></span> CLOTHING, CONSIDERED</div>
          <h1>懂面料，<br class="mobile-break">也懂你的<span>选择。</span></h1>
          <p>从一张商品图、一枚洗护标，到适合你的日常。<br>把看不懂的服装信息，变成更笃定的选择。</p>
        </div>
        <div class="intro-mark" aria-hidden="true"><div class="mark-ring ring-one"></div><div class="mark-ring ring-two"></div><div class="mark-center"><span>织</span><i>TEXTILE<br>INTELLIGENCE</i></div><span class="mark-index">01 — 03</span></div>
      </section>

      <div class="section-kicker"><span>你的专属面料顾问</span><span class="section-kicker-line"></span><span class="section-kicker-en">YOUR PERSONAL TEXTILE DESK</span></div>
      <section class="desk">
        <div class="consult-panel">
          <form @submit.prevent="submit">
            <div class="panel-heading"><div class="heading-number">01</div><div><h2>从你的问题开始</h2><p>描述场景、预算或顾虑，也可以直接上传图片。</p></div><span class="private-label"><ShieldCheck :size="14" /> 本地记录</span></div>
            <label class="input-label" for="question">我想了解</label>
            <div class="textarea-wrap"><textarea id="question" v-model="message" name="message" maxlength="6000" placeholder="例如：想找一件夏天通勤穿的衬衫，预算 300 元以内，最好不太难打理……" @keydown.meta.enter.prevent="submit" @keydown.ctrl.enter.prevent="submit"></textarea><div class="textarea-meta"><span><span class="keyboard-key">⌘</span> + Enter 发送</span><span>{{ message.length }} / 6000</span></div></div>
            <div class="suggestion-row"><button v-for="(suggestion, index) in suggestions" :key="suggestion" class="suggestion-chip" type="button" @click="startSuggestion(suggestion)"><Sparkles v-if="index === 0" :size="13" /><Leaf v-else-if="index === 1" :size="13" /><CircleHelp v-else :size="13" />{{ suggestion }}</button></div>
            <div class="upload-label-row"><span class="input-label">商品或标签图片 <span>选填</span></span><span class="upload-format">JPG / PNG / WEBP · ≤ 8 MB</span></div>
            <div v-if="!image" class="drop-zone" @dragover.prevent @drop.prevent="onDrop" @click="uploadInput?.click()"><div class="upload-icon"><UploadCloud :size="19" /></div><div class="drop-copy"><strong>拖一张图片到这里</strong><span>商品详情、成分标签、洗护标识都可以</span></div><button type="button" class="browse-button" @click.stop="uploadInput?.click()"><Plus :size="14" /> 选择图片</button><input ref="uploadInput" type="file" accept="image/jpeg,image/png,image/webp,image/gif" hidden @change="onFileChange"></div>
            <div v-else class="image-preview"><img :src="previewUrl" :alt="image.name"><div class="preview-info"><FileImage :size="16" /><span><strong>{{ image.name }}</strong><small>{{ (image.size / 1024 / 1024).toFixed(2) }} MB · 图片已就绪</small></span></div><button class="remove-image" type="button" aria-label="移除图片" @click="chooseImage()"><X :size="16" /></button></div>
            <div v-if="error" class="error-banner" role="alert"><CircleHelp :size="16" />{{ error }}</div>
            <button class="submit-button" type="submit" :disabled="!canSubmit"><span class="submit-icon"><LoaderCircle v-if="busy" :size="17" class="spin" /><ArrowUpRight v-else :size="18" /></span><span>{{ busy ? '正在整理面料线索…' : '开始这次咨询' }}</span><span class="submit-hint">{{ busy ? '通常需要几十秒' : 'ENTER ↗' }}</span></button>
            <div class="privacy-note"><ShieldCheck :size="13" /> 图片只用于本次分析。重要成分与洗护信息，请以标签原文为准。</div>
          </form>
        </div>

        <aside class="guide-panel">
          <div class="guide-top"><span class="guide-icon"><SwatchBook :size="17" /></span><div><div class="eyebrow guide-eyebrow">A MORE INFORMED CHOICE</div><h3>不止看见，<br>更帮你看懂。</h3></div></div>
          <div class="guide-list"><div><span class="guide-index">01</span><span>读懂面料成分与商品信息</span><ArrowRight :size="14" /></div><div><span class="guide-index">02</span><span>解释洗护标识与日常打理</span><ArrowRight :size="14" /></div><div><span class="guide-index">03</span><span>结合预算与场景比较选择</span><ArrowRight :size="14" /></div></div>
          <div class="guide-note"><div class="note-heading"><span class="note-mark">!</span> 诚实，是第一条建议</div><p>照片无法证明纤维成分、品质或真伪。看不清的地方，会明确告诉你待核实，而不是把猜测说成事实。</p></div>
          <div class="knowledge-status" role="status" :title="embeddingDetail" :aria-label="`${embeddingLabel}。${embeddingDetail}`"><span class="status-orbit"><span :class="embeddingState === 'reachable' ? 'online' : embeddingState === 'checking' ? 'checking' : embeddingState === 'unconfigured' ? 'unknown' : 'offline'"></span></span><div><strong>{{ embeddingLabel }}</strong><small>{{ embeddingHint }}</small></div><span v-if="embeddingState === 'reachable'" class="status-check"><Check :size="14" /></span></div>
          <p v-if="healthFailed || embeddingState === 'unreachable' || embeddingState === 'unconfigured'" class="status-detail" role="alert">{{ embeddingDetail }}</p>
          <div class="guide-caption">TEXTILE KNOWLEDGE · PERSONAL CHOICE</div>
        </aside>
      </section>

      <section v-if="busy" class="thinking-card" aria-live="polite"><div class="thinking-visual"><span></span><span></span><span></span></div><div><strong>正在为你梳理这件衣物</strong><p>理解图片与描述 · 检索面料知识 · 整理清晰建议</p></div><LoaderCircle :size="17" class="spin thinking-spin" /></section>
      <section v-if="answer" id="result" class="result-section"><div class="result-heading"><div><div class="eyebrow"><span class="eyebrow-line"></span> YOUR CONSULTATION</div><h2>这次，给你的建议。</h2></div><button class="reset-button" @click="startNewSession"><RotateCcw :size="14" /> 开始新咨询</button></div><div class="result-layout"><article class="answer-card"><div class="answer-meta"><span class="answer-icon"><Sparkles :size="15" /></span><span>织见 · 面料顾问</span><span class="answer-rule"></span><span>仅供消费参考</span></div><div class="answer-body" v-html="answerHtml"></div><div v-if="image" class="answer-image-ref"><FileImage :size="14" /> 本次参考图片：{{ image.name }}</div></article><aside class="evidence-card"><div class="evidence-heading"><span class="evidence-icon"><SwatchBook :size="15" /></span><div><strong>知识依据</strong><small>本地纺织知识卡片</small></div><ChevronDown :size="15" /></div><template v-if="sources.length"><article v-for="item in sources" :key="item.id" class="source-item"><div><span class="source-id">{{ item.id }}</span><strong>{{ item.title }}</strong></div><p>{{ item.text }}</p><small>{{ item.source }}</small></article></template><div v-else class="no-sources"><CircleHelp :size="16" /><span>本次未命中相关知识卡片。有关面料的结论，请结合标签信息进一步核实。</span></div><div class="evidence-foot"><ShieldCheck :size="13" /> 依据可追溯 · 不确定处已说明</div></aside></div><div v-if="products.length" class="products-section"><div class="products-title"><div><div class="eyebrow">A SMALL, TRANSPARENT CATALOG</div><h3>可以对照看看</h3></div><span>项目合成演示数据 · 非真实在售商品</span></div><div class="product-grid"><article v-for="(product, index) in products" :key="product.name" class="product-card"><div class="product-card-top"><span class="product-index">0{{ index + 1 }}</span><span class="budget-pill" :class="product.budget_status === 'over_budget' ? 'over' : product.budget_status === 'not_provided' ? 'unrated' : ''">{{ product.budget_status === 'over_budget' ? '超出预算' : product.budget_status === 'not_provided' ? '未提供预算上限' : '预算内' }}</span></div><strong>{{ product.name }}</strong><span class="product-fiber">{{ product.fiber }}</span><div class="product-card-bottom"><span>¥{{ product.price }}</span><small>{{ product.source }}</small></div></article></div></div></section>


    </main>

  </div>
</template>

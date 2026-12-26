<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import {
  AlertTriangle, ArrowLeft, ArrowRight, BadgeCheck, BookOpen, Camera, Check, CheckCircle2, CircleHelp,
  Clock3, FileCheck2, FileImage, FileText, ImagePlus, Info, LoaderCircle, Lock, Plus, RefreshCw,
  ScanLine, ShieldCheck, Sparkles, Upload, UserRound, X,
} from 'lucide-vue-next'
import {
  ApiError, confirmCase, createCase, getCase, getOrder, getReport, getSamples, sampleImage, submitEvidence,
} from './api'
import Lightbox from './Lightbox.vue'
import EvidenceCard from './EvidenceCard.vue'
import type {
  Advice, Case, DecisionId, Evidence, OrderMeta, Sample, ViewId,
} from './models'
import { STATUS_LABELS, STATUS_TONE } from './models'
import { DECISION_ORDER, adviceTone, fileProblem, formatTime } from './ui'
import { parseGarmentEntry, samplesForGarment } from './garment'

const route = useRoute()
const router = useRouter()

const caseId = computed(() => (route.name === 'case' ? String(route.params.id) : ''))
const loadError = ref('')
const loading = ref(true)
const actionError = ref('')
const meta = ref<OrderMeta | null>(null)
const samples = ref<Sample[]>([])
const current = ref<Case | null>(null)
const isReport = computed(() => Boolean(current.value?.status === 'archived' && current.value.report_no))
const busy = ref(false)
const busyMessage = ref('')

const view = ref<ViewId>('front')
const note = ref('')
const sampleChoice = reactive<Partial<Record<ViewId, string>>>({})
const pendingFile = ref<File | null>(null)
const pendingPreview = ref('')
const pendingSource = ref<'file' | 'sample' | null>(null)
const dragOver = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
const lightbox = ref<{ src: string; title: string; caption?: string } | null>(null)

const viewsWithClear = computed(() => {
  const map: Partial<Record<ViewId, Evidence>> = {}
  for (const e of current.value?.evidence ?? []) if (e.quality === 'clear' && !map[e.view]) map[e.view] = e
  return map
})
const activeViewValid = computed(() => Boolean(viewsWithClear.value[view.value]))
const activeValidEvidence = computed(() => viewsWithClear.value[view.value] ?? null)
const rejectedForActiveView = computed(() => current.value?.evidence.filter(e => e.view === view.value && e.quality !== 'clear') ?? [])
const viewLabel = (id: ViewId) => current.value?.views?.find(v => v.id === id)?.label ?? (id === 'front' ? '正面全貌' : '背面全貌')
const isValidView = (id: string) => Boolean(viewsWithClear.value[id as ViewId])

// ----- same-garment binding: one case is one physical garment -----
const garmentEntry = ref('')
const garmentEntryError = ref('')
function validateGarmentEntry(): string {
  const { gid, error } = parseGarmentEntry(garmentEntry.value)
  garmentEntryError.value = error
  return gid
}
const boundGarment = computed(() => current.value?.garment_id ?? '')
/** Teaching samples shown in the capture panel: only those of the bound garment and current view. */
const currentSamples = computed(() => samplesForGarment(samples.value, boundGarment.value, view.value))
const hasTeachSamplesFor = (viewId: ViewId) => samplesForGarment(samples.value, boundGarment.value, viewId).length > 0
const otherSamplesCount = computed(() => samples.value.filter(s => s.garment_id !== boundGarment.value).length)

function revokePreview() { if (pendingPreview.value.startsWith('blob:')) URL.revokeObjectURL(pendingPreview.value) }
function resetPending() {
  revokePreview()
  pendingFile.value = null
  pendingPreview.value = ''
  pendingSource.value = null
  delete sampleChoice[view.value]
  dragOver.value = false
}
watch(view, () => { actionError.value = ''; resetPending() })

function onFileInput(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  input.value = ''
  if (file) pickFile(file)
}
function pickFile(file: File) {
  actionError.value = ''
  const problem = fileProblem(file)
  if (problem) { actionError.value = problem; return }
  resetPending()
  pendingFile.value = file
  pendingPreview.value = URL.createObjectURL(file)
  pendingSource.value = 'file'
}
function onDrop(event: DragEvent) {
  dragOver.value = false
  if (busy.value || !canCapture.value) return
  const file = event.dataTransfer?.files?.[0]
  if (file) pickFile(file)
}
async function pickSample(sample: Sample) {
  if (busy.value || !canCapture.value) return
  actionError.value = ''
  try {
    const blob = await sampleImage(sample.id)
    resetPending()
    const file = new File([blob], sample.file, { type: blob.type || sample.mime })
    pendingFile.value = file
    pendingPreview.value = sampleImageUrl(sample.id)
    pendingSource.value = 'sample'
    sampleChoice[view.value] = sample.id
  } catch (err) {
    actionError.value = err instanceof ApiError ? err.message : '教学样图加载失败。'
  }
}
function sampleImageUrl(id: string) { return `/api/samples/${encodeURIComponent(id)}/image` }

const canCapture = computed(() => Boolean(current.value && current.value.status === 'collecting'))
const submitDisabled = computed(() => !pendingFile.value || busy.value || !canCapture.value)

async function capture() {
  if (!current.value || !pendingFile.value || busy.value || !canCapture.value) return
  actionError.value = ''
  busy.value = true
  busyMessage.value = '视觉模型正在观察照片，请稍候…'
  try {
    // Re-read the bound garment from the case itself: the declaration must describe this case's physical garment.
    const result = await submitEvidence(current.value.id, view.value, note.value.trim(), pendingFile.value, pendingFile.value.name, current.value.garment_id)
    current.value = result.case
    note.value = ''
    resetPending()
    
    const missing = result.case.evidence ? (['front', 'back'] as ViewId[]).filter(id => !result.case.evidence.some(e => e.view === id && e.quality === 'clear')) : []
    view.value = result.case.status === 'collecting' && missing.includes('back') ? 'back' : view.value
    if (result.case.status !== 'collecting') view.value = 'front'
  } catch (err) {
    actionError.value = err instanceof ApiError ? err.message : '提交失败，请稍后重试。'
    void refreshCaseQuietly()
  } finally {
    busy.value = false
    busyMessage.value = ''
  }
}
async function refreshCaseQuietly() {
  if (!current.value || !caseId.value) return
  try { current.value = await getCase(caseId.value) } catch { /* keep displayed snapshot */ }
}

function openZoom(item: Evidence) {
  lightbox.value = {
    src: item.image_url,
    title: `${item.view_label || item.view} · ${item.quality_label || item.quality}`,
    caption: `${item.summary}${item.note ? `｜拍摄备注：${item.note}` : ''}｜${item.original_name}`,
  }
}
function openReportZoom(src: string, title: string, caption: string) { lightbox.value = { src, title, caption } }

// ----- human confirmation -----
const decision = ref<DecisionId | ''>('')
const confirmer = ref('')
const reason = ref('')
const confirmError = ref('')
const confirmBusy = ref(false)
const canConfirm = computed(() => Boolean(current.value?.advice.can_confirm && current.value.status === 'awaiting_confirmation' && !isReport.value))
watch(() => current.value?.id, () => { decision.value = ''; confirmer.value = ''; reason.value = ''; confirmError.value = '' })
watch(() => current.value?.status, (status) => { if (status === 'awaiting_confirmation' && !decision.value) decision.value = current.value?.advice.advice as DecisionId || '' })

const needsExtraReason = computed(() => {
  const a = current.value?.advice.advice
  return decision.value === 'downgrade' || (decision.value !== '' && decision.value !== a)
})
const confirmDisabled = computed(() => confirmBusy.value || !canConfirm.value || !decision.value || !confirmer.value.trim() || !reason.value.trim())
async function confirm() {
  if (!current.value || confirmDisabled.value || !decision.value) return
  confirmError.value = ''
  confirmBusy.value = true
  try {
    const result = await confirmCase(current.value.id, decision.value, confirmer.value.trim(), reason.value.trim())
    suppressLoadFor = router.resolve({ name: 'case', params: { id: result.case.id } }).fullPath
    current.value = result.case
    await router.replace({ name: 'case', params: { id: result.case.id } })
  } catch (err) {
    confirmError.value = err instanceof ApiError ? err.message : '确认未完成，请重试。'
    if (err instanceof ApiError && err.status === 409) void refreshCaseQuietly()
  } finally {
    confirmBusy.value = false
  }
}

async function load() {
  loading.value = true
  loadError.value = ''
  actionError.value = ''
  resetPending()
  try {
    const [orderMeta, sampleList, caseOrReport] = await Promise.all([
      getOrder(),
      getSamples().catch(() => ({ items: [] as Sample[] })),
      caseId.value ? loadCaseOrReport(caseId.value) : Promise.resolve(null),
    ])
    meta.value = orderMeta
    samples.value = sampleList.items
    if (current.value?.id !== caseOrReport?.id) view.value = 'front'
    current.value = caseOrReport
  } catch (err) {
    current.value = null
    loadError.value = err instanceof ApiError ? err.message : '加载质检工作台失败。'
  } finally {
    loading.value = false
  }
}
async function loadCaseOrReport(id: string): Promise<Case> {
  try { return await getCase(id) } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      // Archived reports may be opened by report number instead of internal id.
      return await getReport(id)
    }
    throw err
  }
}

async function startCase() {
  if (busy.value) return
  actionError.value = ''
  busy.value = true
  busyMessage.value = '正在受理新案卷…'
  try {
    const gid = validateGarmentEntry()
    if (!gid) return
    const created = await createCase(gid)
    suppressLoadFor = router.resolve({ name: 'case', params: { id: created.id } }).fullPath
    current.value = created
    view.value = 'front'
    await router.push({ name: 'case', params: { id: created.id } })
  } catch (err) {
    actionError.value = err instanceof ApiError ? err.message : '无法创建案卷。'
  } finally {
    busy.value = false
    busyMessage.value = ''
  }
}
let suppressLoadFor: string | null = null

async function startNew() {
  if (route.name === 'home') { current.value = null; return }
  suppressLoadFor = '/'
  await router.push({ name: 'home' })
}

onMounted(() => { void load() })
watch(() => route.fullPath, (path) => {
  if (suppressLoadFor === path) { suppressLoadFor = null; return }
  void load()
})
onBeforeUnmount(revokePreview)

const advice = computed<Advice | null>(() => current.value?.advice ?? null)
const adviceKind = computed(() => adviceTone(advice.value?.advice))
const displayRules = computed(() => advice.value?.rules?.length ? advice.value.rules : (meta.value?.rules ?? []).filter(r => advice.value?.rule_ids.includes(r.id)))
const toneLabel = computed(() => ({
  awaiting_evidence: '证据未齐，暂不形成处置建议',
  manual_review: '超出可见外观规则边界',
  rework: '规则建议 · 尚待人工确认',
  downgrade: '规则建议 · 尚待人工确认',
  release: '规则建议 · 尚待人工确认',
} as const)[advice.value?.advice || 'awaiting_evidence'])

function onGarmentInput() { garmentEntryError.value = '' }

function printReport() { window.print() }
</script>

<template>
  <main class="page">
    <!-- loading -->
    <div v-if="loading" class="page-loading"><LoaderCircle :size="20" class="spin" />正在加载质检工作台…</div>

    <!-- load error -->
    <template v-else-if="loadError">
      <section class="panel panel-pad" style="max-width:720px;margin:30px auto;text-align:center">
        <AlertTriangle :size="32" color="#a8553f" style="margin:0 auto 10px" />
        <h1 class="serif" style="font-size:24px;margin-bottom:8px">无法打开这个页面</h1>
        <p class="muted" style="margin:0 0 18px">{{ loadError }}</p>
        <div class="btn-row" style="justify-content:center">
          <button class="btn primary" type="button" @click="load"><RefreshCw :size="15" />重试</button>
          <RouterLink class="btn ghost" to="/"><ArrowLeft :size="15" />返回工作台</RouterLink>
        </div>
      </section>
    </template>

    <!-- ============ HOME ============ -->
    <template v-else-if="!current">
      <section class="hero">
        <div>
          <span class="eyebrow">缝制完成 → 外观质检 · 教学演示</span>
          <h1 class="display">一件案卷，<br /><em>只认一件样衣。</em></h1>
          <p class="lede">织见质检是一个成衣外观检查助手：先锁定这件样衣内领标上的件号，再收取它的正面与背面照片；视觉模型只报可见事实，本地规则给出取证与处置建议，最后由质检员核对实物、确认出单。不把另一件样衣的照片拼进这份案卷，也不替你决定。</p>
          <div class="garment-entry">
            <label class="field-label" for="garment-entry"><span>这件样衣的件号</span><small>看内领标 SH-101-<b>件号</b> 的末位字母</small></label>
            <div class="garment-entry-row">
              <span class="garment-prefix mono">SH-101-</span>
              <input id="garment-entry" v-model="garmentEntry" class="input garment-input mono" type="text" maxlength="1" autocomplete="off" spellcheck="false" placeholder="A" aria-describedby="garment-entry-hint" :disabled="busy" @input="onGarmentInput" @keyup.enter="startCase" />
              <button class="btn primary large" type="button" :disabled="busy" @click="startCase">
                <LoaderCircle v-if="busy" :size="17" class="spin" /><Plus v-else :size="17" />{{ busy ? busyMessage : '按这件样衣新建检验案卷' }}
              </button>
              <RouterLink class="btn ghost large" to="/cases"><FileCheck2 :size="16" />已有案卷</RouterLink>
            </div>
            <div v-if="garmentEntryError" class="notice error" role="alert" style="margin-top:10px"><AlertTriangle :size="15" /><span>{{ garmentEntryError }}</span></div>
            <p id="garment-entry-hint" class="capture-hint" style="margin-top:9px">件号是单件身份，不是款号 SH-101，也不是批次 2026-W47。教学样图为每件样衣印了内领标；例如输入 <b>A</b> 后，案卷只会提供样衣 A 的正、背面。质检员须核对实物，系统不能仅凭照片证明是哪一件。</p>
          </div>
          <p class="hero-note">本次演示对象：{{ meta?.order.name }}（{{ meta?.order.style_no }}）· 批次：{{ meta?.order.batch }} · 同款多件，件号区分单件</p>
        </div>
        <aside class="hero-art" aria-label="流程概览">
          <div class="hero-art-title"><ScanLine :size="14" />一次检验要经过四步</div>
          <div class="flow">
            <div class="flow-step"><i>1</i><b>提交正面 / 背面照片</b><span>可拍可传</span></div>
            <div class="flow-step"><i>2</i><b>视觉模型只报可见事实</b><span>不决定处置</span></div>
            <div class="flow-step"><i>3</i><b>本地规则引擎生成建议</b><span>可追溯到条款</span></div>
            <div class="flow-step"><i>4</i><b>质检员核对并确认归档</b><span>只读处置单</span></div>
          </div>
        </aside>
      </section>

      <section class="home-grid">
        <div class="panel panel-pad">
          <div class="panel-head"><span class="panel-no">01</span><div><h2>这一版怎样理解和帮你</h2><p>边界写在系统里，也写在规则页上</p></div></div>
          <ul class="principle-list">
            <li><ShieldCheck :size="17" /><span><b>一个案卷只装同一件样衣。</b>新建案卷时绑定件号；每次提交都要声明照片所属件号，与案卷不一致（或历史案卷未绑定）会在调用模型、写入照片之前被拒绝。同款不等于同件，款号相同也不能混用正背面。</span></li>
            <li><ShieldCheck :size="17" /><span><b>先补齐，再下建议。</b>同一件样衣的正面全貌与背面全貌各至少一张清晰有效照片后，规则才形成返工、降级或放行的建议；清晰照片已有的视角不重复采集。</span></li>
            <li><ImagePlus :size="17" /><span><b>质量不足的照片留痕但不算证据。</b>模糊、未拍全或无法辨认的照片保留在案卷中，不计入有效视角，也不参与缺陷判定；它仍需声明为本案卷所绑定的这件样衣。</span></li>
            <li><CircleHelp :size="17" /><span><b>看不清或归不了类就停。</b>出现“其他可见异常”或无法确认污渍程度与位置时，转人工现场复核；本工作台不确认出单。</span></li>
            <li><UserRound :size="17" /><span><b>建议不等于决定。</b>你采取建议或改判都必须填写核对情况或处置理由；降级即使采纳建议，也须写明批准依据或接收用途。</span></li>
          </ul>
        </div>
        <div class="panel panel-pad">
          <div class="panel-head"><span class="panel-no">02</span><div><h2>规则集与适用对象</h2><p>本地确定性规则，不依赖模型打分</p></div></div>
          <div class="notice info" style="margin-bottom:14px"><Info :size="15" /><span><strong>{{ meta?.ruleset.label }}</strong> · {{ meta?.ruleset.source }}</span></div>
          <div style="display:grid;gap:7px;font-size:13px;color:#5a655b">
            <div><b style="color:#3d4f42">检验对象</b>　{{ meta?.garment.label }} —— {{ meta?.garment.description }}</div>
            <div><b style="color:#3d4f42">演示订单</b>　{{ meta?.order.id }} / {{ meta?.order.style_no }} / {{ meta?.order.customer }}</div>
            <div><b style="color:#3d4f42">建议口径</b>　{{ meta?.order.grade }}</div>
          </div>
          <div class="notice" style="margin-top:14px"><AlertTriangle :size="15" /><span>{{ meta?.notice }}</span></div>
          <div class="btn-row" style="margin-top:16px"><RouterLink class="btn ghost small" to="/rules"><BookOpen :size="14" />查看全部规则、词表与上下游</RouterLink></div>
        </div>
      </section>
    </template>

    <!-- ============ CASE / REPORT ============ -->
    <template v-else>
      <!-- ARCHIVED REPORT -->
      <article v-if="isReport" class="report-doc">
        <header class="report-band">
          <div class="rb-top">
            <div>
              <div class="rb-kicker">织见 · 成衣外观检查处置单</div>
              <h1>{{ current.garment.label }}</h1>
              <div class="rb-no mono">{{ current.report_no }}</div>
            </div>
            <div class="rb-stamp"><b>已确认归档</b><small>只读快照 · 不再改动</small></div>
          </div>
        </header>
        <div class="report-meta">
          <div><small>案卷编号</small><b class="mono">{{ current.case_no }}</b></div>
          <div><small>绑定单件（内领标件号）</small><b class="mono">{{ current.garment_code || '未绑定 / 历史案卷' }}</b></div>
          <div><small>演示订单 / 款号</small><b>{{ current.order.id }} · {{ current.order.style_no }}</b></div>
          <div><small>检验批次</small><b>{{ current.order.batch }}</b></div>
          <div><small>归档时间</small><b>{{ formatTime(current.confirmation?.confirmed_at || current.updated_at) }}</b></div>
        </div>
        <div class="report-body">
          <div class="banner ok no-print" style="margin-bottom:0"><CheckCircle2 :size="16" />处置已由质检员确认归档。本页内容来自归档时的完整快照；重新打开不会重新运行视觉模型或规则。</div>

          <section class="report-section">
            <h2><BadgeCheck :size="19" />人工确认的最终处置</h2>
            <div class="disposition-band">
              <div class="disposition-main">
                <small>实际处置</small>
                <b>{{ current.actual_label || current.actual_decision }}</b>
                <span>确认人：{{ current.confirmation?.confirmer }}</span>
                <div v-if="current.confirmation?.changed_from_advice" class="changed"><span class="chip accent tiny">与 AI 建议不同 · 人工改判</span></div>
              </div>
              <div class="disposition-side">
                <p><b>AI 规则建议</b>{{ current.advice.label }}<template v-if="current.advice.rule_ids.length"> · 命中 {{ current.advice.rule_ids.join('、') }}</template></p>
                <p><b>建议说明</b>{{ current.advice.summary }}</p>
                <p v-if="current.ruleset?.id === 'ZJ-QC-01'"><b>同件校验</b>{{ current.advice.identity_message || '本处置单归档时使用的规则版本未包含同件校验。' }}</p>
              </div>
            </div>
            <div class="handoff-grid">
              <div class="handoff-card"><small><ArrowRight :size="13" />下一步流转</small><p>{{ current.next_step }}</p></div>
              <div class="handoff-card"><small><ArrowRight :size="13" />交接对象</small><p>{{ current.handoff }}</p></div>
            </div>
          </section>

          <section class="report-section">
            <h2><UserRound :size="19" />人工确认记录<small>签认留痕</small></h2>
            <div class="confirm-record">
              <div class="cr-line"><span>确认人</span><span>{{ current.confirmation?.confirmer }}</span><span class="muted">· {{ formatTime(current.confirmation?.confirmed_at) }}</span></div>
              <div class="cr-line"><span>确认处置</span><span class="chip tiny" :class="adviceTone(current.actual_decision)">{{ current.actual_label }}</span><span v-if="current.confirmation?.changed_from_advice" class="muted">（未采纳规则建议「{{ current.advice.label }}」）</span><span v-else class="muted">（采纳规则建议）</span></div>
              <div class="cr-line" style="flex-direction:column;gap:2px"><span>核对情况 / 处置理由</span><div class="cr-reason">{{ current.confirmation?.reason }}</div></div>
            </div>
          </section>

          <section class="report-section">
            <h2><Camera :size="19" />证据与观察快照<small>{{ current.evidence.length }} 张照片 · {{ current.evidence.filter(e => e.quality === 'clear').length }} 张清晰有效</small></h2>
            <div class="report-evidence-grid">
              <div v-for="e in current.evidence" :key="e.id" class="report-evidence" :class="{ invalid: e.quality !== 'clear' }">
                <button type="button" class="re-img" style="border:0;padding:0;width:100%;cursor:zoom-in" :aria-label="`查看${e.view_label || e.view}原图`" @click="openReportZoom(e.image_url, `${e.view_label || e.view} · ${e.quality_label || e.quality}`, e.summary)">
                  <img :src="e.image_url" :alt="`${e.view_label || e.view}取证照片`" loading="lazy" />
                  <span class="chip tiny" :class="e.quality === 'clear' ? 'success' : 'danger'">{{ e.quality_label || e.quality }}</span>
                </button>
                <div class="re-body">
                  <div class="re-title"><b>{{ e.view_label || e.view }}</b><span v-if="e.garment_id" class="chip tiny outline mono">{{ e.garment_id === 'legacy-unbound' ? '历史未绑定件号' : `件号 ${e.garment_code || e.garment_id}` }}</span><time>{{ formatTime(e.created_at) }}</time></div>
                  <p>{{ e.summary }}</p>
                  <ul v-if="e.defects.length" class="defect-list">
                    <li v-for="(d, i) in e.defects" :key="i"><span class="dtag">{{ d.type_label }}</span> · {{ d.severity_label }} · {{ d.zone_label }}<br />{{ d.description }}</li>
                  </ul>
                  <p v-if="e.quality !== 'clear'" class="muted">质量不足：保留留痕，不计入有效视角，不参与缺陷判定。</p>
                  <p v-if="e.note" class="evidence-note">拍摄备注：{{ e.note }}（仅作背景，不是缺陷证据）</p>
                  <span class="evidence-file">{{ e.original_name }} · 观察模型 {{ e.observation_model || '未记录' }}</span>
                </div>
              </div>
            </div>
          </section>

          <section class="report-section">
            <h2><FileCheck2 :size="19" />规则依据与知识参考<small>归档快照</small></h2>
            <div class="rules-snapshot">
              <div v-for="r in current.advice.rules" :key="r.id" class="rule-trace-item">
                <div class="rt-head"><span class="rt-id">{{ r.id }}</span><span class="rt-title">{{ r.title }}</span></div>
                <p><b>条件：</b>{{ r.condition }}</p>
                <p><b>说明：</b>{{ r.explanation }}</p>
              </div>
            </div>
            <div class="advice-block">
              <h3><BookOpen :size="14" />知识卡检索记录 <span class="chip tiny outline">仅辅助解释 · 不参与决定建议</span></h3>
              <div v-if="current.advice.retrieval?.status === 'ready' && current.advice.retrieval.cards.length" class="knowledge-cards">
                <div v-for="(c, i) in current.advice.retrieval.cards" :key="c.id || i" class="knowledge-card">
                  <div class="kc-head"><span class="kc-id">{{ c.id }}</span><b>{{ c.title }}</b><span v-if="typeof c.score === 'number'" class="kc-score">向量相似度 {{ c.score.toFixed(3) }}</span></div>
                  <p>{{ c.text }}</p><small>来源：{{ c.source }}</small>
                </div>
              </div>
              <p v-else class="retrieval-status">{{ current.advice.retrieval?.message || '本次未检索规则知识卡。' }}</p>
            </div>
          </section>

          <div class="report-notice">
            <div><b>规则集快照：</b>{{ current.ruleset?.label }} · {{ current.ruleset?.source }}</div>
            <div><b>边界声明：</b>{{ current.notice || meta?.notice }}</div>
            <div><b>教学说明：</b>本处置单仅用于演示“视觉观察 → 规则建议 → 人工签认 → 交接”的流程。不替代企业正式质量凭证、理化检测或真实业务系统中的返工 / 降级 / 包装指令。</div>
          </div>
          <div class="btn-row no-print">
            <button class="btn primary" type="button" @click="startNew"><Plus :size="16" />新建检验案卷</button>
            <RouterLink class="btn ghost" to="/cases"><FileCheck2 :size="15" />返回案卷列表</RouterLink>
            <button class="btn ghost" type="button" @click="printReport"><FileText :size="15" />打印此处置单</button>
          </div>
        </div>
      </article>

      <!-- ACTIVE WORKBENCH -->
      <template v-else>
        <div class="case-head">
          <div>
            <div class="eyebrow">检验工作台 · 教学约定款</div>
            <h1><span class="mono">{{ current.case_no }}</span><span class="chip" :class="STATUS_TONE[current.status]">{{ current.status_label }}</span></h1>
            <div class="meta-line">
              <span class="bound-tag" :class="{ legacy: current.garment_id === 'legacy-unbound' }"><ShieldCheck :size="13" /><template v-if="current.garment_id === 'legacy-unbound'">历史案卷 · 未绑定单件</template><template v-else>本卷只收 <b class="mono">{{ current.garment_code }}</b> 这一件</template></span>
              <span><FileText :size="13" />{{ current.order.id }} / {{ current.order.style_no }} · {{ current.garment.label }}</span>
              <span><Clock3 :size="13" />受理于 {{ formatTime(current.created_at) }}</span>
              <span><ShieldCheck :size="13" />{{ current.ruleset.label }} · {{ current.ruleset.source }}</span>
            </div>
          </div>
          <div class="case-head-actions">
            <button class="btn ghost small" type="button" :disabled="busy" @click="load"><RefreshCw :size="14" />刷新案卷</button>
            <button class="btn ghost small" type="button" :disabled="busy" @click="startNew"><Plus :size="14" />新建检验</button>
          </div>
        </div>

        <div class="banner" :class="current.status === 'manual_review' ? 'warn' : 'info'">
          <component :is="current.status === 'awaiting_confirmation' ? BadgeCheck : current.status === 'manual_review' ? UserRound : ScanLine" :size="17" />
          <span><strong>{{ STATUS_LABELS[current.status] }}：</strong><template v-if="current.status === 'manual_review' && current.advice.identity_ok === false">{{ current.advice.identity_message || '同件取证校验未通过。' }}本工作台不确认出单、不继续取证；请核对实物内领标，重新按正确件号开卷，或按企业正式流程转人工复核。</template><template v-else-if="current.status === 'awaiting_confirmation'">规则已给出建议，请质检员核对实物后确认；建议仅是建议，当前尚未生成处置单。</template><template v-else-if="current.status === 'manual_review'">当前案卷需由人工现场复核，按企业正式流程处理；本工作台不可以确认出单或继续取证。</template><template v-else>先取证，后给建议。同一件样衣的正面与背面各有一张清晰有效照片后，规则才形成处置建议。</template></span>
        </div>

        <div class="workbench">
          <!-- left column: capture + evidence -->
          <div class="stack">
            <section class="panel panel-pad">
              <div class="panel-head">
                <span class="panel-no">01</span>
                <div><h2>拍照取证</h2><p>{{ canCapture ? '选择视角、检查照片，再提交观察' : '本案卷已形成建议，不再接受新照片' }}</p></div>
                <span class="spacer"></span>
                <span class="chip tiny outline"><Lock :size="11" />{{ current.evidence.length }} 次拍摄记录</span>
              </div>

              <template v-if="canCapture">
                <div class="bound-caption"><ShieldCheck :size="14" /><span>本品案卷绑定单件 <b class="mono">{{ current.garment_code }}</b>（<span class="mono">{{ current.garment_id }}</span>）——所传正面、背面照片都必须是这同一件样衣；提交时会带上这个件号供后端核对。</span></div>
                <div class="view-tabs" role="tablist" aria-label="取证视角">
                  <button v-for="v in current.views" :key="v.id" type="button" role="tab" :aria-selected="view === v.id" class="view-tab" :class="{ active: view === v.id }" @click="view = v.id as ViewId">
                    <span class="vt-no">{{ current.views.findIndex(x => x.id === v.id) + 1 }}</span>
                    <span class="vt-copy"><b>{{ v.label }}</b><small>{{ v.description }}</small></span>
                    <span v-if="isValidView(v.id)" class="vt-state chip tiny success"><Check :size="11" />已有效</span>
                    <span v-else class="vt-state chip tiny muted">待取证</span>
                  </button>
                </div>

                <div v-if="activeViewValid && activeValidEvidence" class="advice-block" style="margin-top:12px">
                  <div class="notice ok"><CheckCircle2 :size="16" /><span><strong>{{ viewLabel(view) }}已有清晰有效照片</strong>，不重复采集。该视角的观察结果见下方“本案卷证据”。<template v-if="current.status === 'collecting'">请切换到待取证视角继续。</template></span></div>
                </div>

                <template v-else>
                  <div class="advice-block" style="margin-top:12px">
                    <div class="field-label"><span>拍摄 / 上传照片</span><small>PNG · JPEG · WEBP · GIF，单张不超过 8 MB</small></div>
                    <div class="dropzone" :class="{ drag: dragOver, 'has-image': pendingPreview }" @dragover.prevent="dragOver = true" @dragleave.prevent="dragOver = false" @drop.prevent="onDrop">
                      <span v-if="pendingPreview && pendingSource === 'sample'" class="pending-flag chip tiny accent">教学样图 · 非实拍</span>
                      <template v-if="pendingPreview">
                        <div style="width:100%">
                          <img class="preview" :src="pendingPreview" :alt="`${viewLabel(view)}待提交预览`" />
                          <div class="preview-caption">
                            <FileImage :size="14" /><span class="grow">{{ pendingFile?.name }}</span>
                            <button class="link-btn" type="button" style="text-decoration:none" @click="fileInput?.click()"><RefreshCw :size="12" />换一张</button>
                            <button class="link-btn" type="button" style="text-decoration:none;color:#8d6b56" @click="resetPending"><X :size="12" />移除</button>
                          </div>
                        </div>
                      </template>
                      <div v-else class="dropzone-empty">
                        <span class="dz-icon"><Camera :size="22" stroke-width="1.6" /></span>
                        <b>把{{ viewLabel(view) }}照片拖到这里</b>
                        <small>{{ view === 'front' ? '平铺正面全貌，能看清整件衬衫与可见表面。' : '同一件衬衫的背面全貌，能看清后片与下摆。' }}整件清晰可辨、无明显失焦或遮挡。</small>
                        <button class="btn ghost small" type="button" @click="fileInput?.click()"><Upload :size="14" />选择本地照片</button>
                      </div>
                    </div>
                    <input ref="fileInput" type="file" accept="image/png,image/jpeg,image/webp,image/gif" hidden @change="onFileInput" />
                    <div v-if="rejectedForActiveView.length" class="advice-block" style="margin-top:10px">
                      <div class="notice warn"><AlertTriangle :size="15" /><span>该视角已有 {{ rejectedForActiveView.length }} 张质量不足的照片。它们已留痕但不计入有效视角——请重拍一张清晰完整的{{ viewLabel(view) }}，或从教学样图中选择。</span></div>
                    </div>

                    <div class="sample-picker">
                      <div class="sample-picker-head"><b><Sparkles :size="13" style="display:inline;vertical-align:-2px" /> 或选用本案卷这件样衣的教学示意图</b><span>仅 {{ current.garment_code }} · {{ viewLabel(view) }}</span></div>
                      <div v-if="currentSamples.length" class="sample-grid">
                        <button v-for="s in currentSamples" :key="s.id" type="button" class="sample-card" :class="{ selected: sampleChoice[view] === s.id }" :title="s.title + ' · ' + s.hint" :disabled="busy" @click="pickSample(s)">
                          <img :src="sampleImageUrl(s.id)" :alt="s.title" loading="lazy" />
                          <span class="sample-copy"><b>{{ s.title }}</b><small>点击载入预览</small></span>
                        </button>
                      </div>
                      <div v-else class="notice warn" style="margin-top:4px"><AlertTriangle :size="15" /><span>教学样图中没有 <b class="mono">{{ current.garment_code }}</b> 的{{ hasTeachSamplesFor(view) ? '这一视角（' + viewLabel(view) + '）' : viewLabel(view) }}示意图。请上传这件样衣的{{ viewLabel(view) }}照片，或改用 A–X 中已有成对样图的件号重开一个案卷；不要用其他件号的样图代替。</span></div>
                      <p class="capture-hint" style="margin-top:8px">仅列出与本案卷绑定件号一致的教学示意图（件号印在图内领标上），其他 {{ otherSamplesCount }} 张属于别的件，不在此处提供。样图为自制教学示意图，不是真实成衣照片；载入后仍需点击“提交照片取证”，由视觉模型实际观察。用自己手机拍摄时，请确认照片里就是内领标为 {{ current.garment_code }} 的这一件。</p>
                    </div>

                    <div class="note-field">
                      <label class="field-label" for="capture-note"><span>拍摄备注 <span class="muted" style="font-weight:400">· 选填</span></span><span class="counter muted">{{ note.length }} / 400</span></label>
                      <textarea id="capture-note" v-model="note" class="textarea" maxlength="400" rows="2" placeholder="例如：前片为平铺正面，光线自然。备注只作背景，不替代照片观察，也不是已证实的缺陷。"></textarea>
                    </div>

                    <div v-if="actionError" class="notice error" style="margin-top:12px" role="alert"><AlertTriangle :size="15" /><span>{{ actionError }}</span></div>
                    <div class="capture-submit">
                      <button class="btn primary block" type="button" :disabled="submitDisabled" @click="capture">
                        <LoaderCircle v-if="busy" :size="17" class="spin" /><Camera v-else :size="17" />
                        {{ busy ? '正在观察照片，请稍候…' : pendingFile ? `提交${viewLabel(view)}照片取证` : '请先载入照片' }}
                      </button>
                      <p class="capture-hint">提交后会实际调用视觉模型：只提取可见事实，不给出处置建议。模型服务失败时照片不会入库，案卷保持不变，可稍后重试。</p>
                    </div>
                  </div>
                </template>
              </template>
              <div v-else class="insight-empty">
                <FileCheck2 :size="15" style="display:inline;vertical-align:-2px" /> 当前案卷状态为「{{ current.status_label }}」，已停止采集新照片。{{ current.status === 'awaiting_confirmation' ? '请在右侧核对证据后由质检员确认。' : '请按企业正式流程转现场复核；本工作台不提供直接出单。' }}
              </div>
            </section>

            <section class="panel panel-pad">
              <div class="panel-head">
                <span class="panel-no">02</span>
                <div><h2>本案卷证据</h2><p>每一张都必须属于 <b class="mono">{{ current.garment_code || '本件' }}</b>；模型只报可见事实，清晰证据计入规则，质量不足仅留痕</p></div>
                <span class="spacer"></span>
                <span class="chip tiny outline">有效 {{ Object.keys(viewsWithClear).length }} / 2</span>
              </div>
              <div v-if="!current.evidence.length" class="insight-empty">还没有照片。从正面全貌开始，再补背面全貌。先取证，后建议——只提交一张时，即使已见异常，也不会提前给出返工 / 降级 / 放行建议。</div>
              <div v-else class="evidence-list">
                <EvidenceCard v-for="e in current.evidence" :key="e.id" :item="e" @zoom="openZoom" />
              </div>
              <p class="capture-hint" style="margin-top:12px"><Info :size="12" style="display:inline;vertical-align:-2px" /> 观察由视觉模型完成，可能存在漏看或误判；请以实物核对为准。照片不用于判断成分、理化性能、受力原因或修补后强度。</p>
            </section>
          </div>

          <!-- right column: advice + decision -->
          <div class="stack">
            <section class="panel panel-pad">
              <div class="panel-head">
                <span class="panel-no">03</span>
                <div><h2>规则建议与依据</h2><p>本地规则引擎根据证据形成，可追溯到条款</p></div>
              </div>
              <template v-if="advice">
                <div class="advice-hero" :class="`tone-${adviceKind}`">
                  <div class="advice-kicker"><ShieldCheck :size="14" />{{ toneLabel }}</div>
                  <div class="advice-verdict">
                    <b>{{ advice.label }}</b>
                    <span class="rule-code">{{ advice.rule_ids.length ? `命中 ${advice.rule_ids.join(' + ')}` : '尚无处置条款命中' }}</span>
                  </div>
                  <p class="advice-summary">{{ advice.summary }}</p>
                  <div v-if="advice.next_step" class="advice-next"><ArrowRight :size="14" /><span><b>下一步</b>{{ advice.next_step }}</span></div>
                 </div>

                <div class="advice-block">
                  <h3><Camera :size="14" />取证进度</h3>
                  <div class="missing-row">
                    <span v-for="v in current.views" :key="v.id" class="chip" :class="isValidView(v.id) ? 'success' : 'muted'">
                      <Check v-if="isValidView(v.id)" :size="12" /><Clock3 v-else :size="12" />{{ v.label }} · {{ isValidView(v.id) ? '已有效' : '待清晰取证' }}
                    </span>
                  </div>
                  <p v-if="advice.identity_ok === false" class="identity-line bad"><AlertTriangle :size="13" /><span>{{ advice.identity_message }}</span></p>
                  <p v-else-if="advice.identity_ok === true" class="identity-line good"><ShieldCheck :size="13" /><span>{{ advice.identity_message || '已留存照片均声明为本案卷绑定的同一件样衣。' }}</span></p>
                </div>

                <div class="advice-block">
                  <h3><FileCheck2 :size="14" />命中 / 生效的规则</h3>
                  <div v-if="displayRules.length" class="rule-trace">
                    <div v-for="r in displayRules" :key="r.id" class="rule-trace-item">
                      <div class="rt-head"><span class="rt-id">{{ r.id }}</span><span class="rt-title">{{ r.title }}</span><span class="spacer" style="flex:1"></span><span class="chip tiny" :class="adviceTone(r.advice)">{{ r.advice === advice.advice ? '当前依据' : '相关条款' }}</span></div>
                      <p><b>条件：</b>{{ r.condition }}</p>
                      <p><b>说明：</b>{{ r.explanation }}</p>
                    </div>
                  </div>
                  <p v-else class="retrieval-status">{{ advice.advice === 'awaiting_evidence' ? '尚无足够证据触发处置条款，当前仅适用取证规则。请先补齐清晰照片。' : '未命中处置条款，请先补齐有效照片。' }}</p>
                </div>

                <div class="advice-block">
                  <h3><BookOpen :size="14" />知识卡检索参考 <span class="chip tiny outline">仅辅助解释，不参与决定建议</span></h3>
                  <template v-if="advice.retrieval?.status === 'ready' && advice.retrieval.cards.length">
                    <div class="knowledge-cards">
                      <div v-for="(c, i) in advice.retrieval.cards" :key="c.id || i" class="knowledge-card">
                        <div class="kc-head"><span class="kc-id">{{ c.id }}</span><b>{{ c.title }}</b><span v-if="typeof c.score === 'number'" class="kc-score">向量相似度 {{ c.score.toFixed(3) }}</span></div>
                        <p>{{ c.text }}</p><small>来源：{{ c.source }}</small>
                      </div>
                    </div>
                    <p class="capture-hint" style="margin-top:8px">检索只负责找出相关规则解释卡，不参与返工 / 降级 / 放行判定，也不代表模型对照片作了额外判断。</p>
                  </template>
                  <p v-else class="retrieval-status">{{ advice.retrieval?.message || '本次结论已由本地规则确定；知识卡仅在有可确认建议时检索。' }}</p>
                </div>
              </template>

              <div v-if="current.status === 'awaiting_confirmation' && advice?.can_confirm" class="advice-block">
                <div class="confirm-box">
                  <h3>质检员确认</h3>
                  <p class="cb-sub">核对实物后选择实际处置。只有你点击确认后才会生成正式处置单并归档；归档后记录不可改写，也不可重复确认。</p>
                  <div class="decision-grid" role="radiogroup" aria-label="实际处置选择">
                    <div v-for="d in DECISION_ORDER" :key="d" class="decision-option" :class="{ disabled: confirmBusy }">
                      <input :id="`decision-${d}`" v-model="decision" type="radio" name="actual-decision" :value="d" :disabled="confirmBusy" />
                      <label :for="`decision-${d}`">
                        <b>{{ current.dispositions.find(x => x.id === d)?.label || d }}</b>
                        <small>{{ d === advice.advice ? '采纳建议' : '人工改判' }}</small>
                      </label>
                    </div>
                  </div>
                  <div class="confirm-grid">
                    <div>
                      <label class="field-label" for="confirmer">确认人 <span class="muted" style="font-weight:400">必填</span></label>
                      <input id="confirmer" v-model="confirmer" class="input" type="text" maxlength="40" autocomplete="name" placeholder="姓名 / 工号" :disabled="confirmBusy" />
                    </div>
                    <div>
                      <label class="field-label" for="confirm-reason">核对情况 / 处置理由 <span class="muted" style="font-weight:400">{{ needsExtraReason ? '必填 · 请写具体依据' : '必填' }}</span></label>
                      <textarea id="confirm-reason" v-model="reason" class="textarea" rows="2" maxlength="600" :placeholder="decision === 'downgrade' ? '采纳降级也须写明批准依据或接收用途，例如：质量负责人批准转员工内购…' : decision && decision !== advice.advice ? '与建议不同，请写清改判的核对依据，例如：现场复看为可擦除表面浮灰…' : '已核对实物与照片，情况属实，同意按建议处置。'" :disabled="confirmBusy"></textarea>
                    </div>
                  </div>
                  <p class="confirm-hint" :class="{ warn: needsExtraReason }">
                    <template v-if="decision === 'downgrade'">降级即使采纳建议，也必须写明批准依据或接收用途；系统不会自动改变等级、价格或库存。</template>
                    <template v-else-if="decision && advice && decision !== advice.advice">你选择了与建议「{{ advice.label }}」不同的实际处置，请写清人工改判的核对依据。</template>
                    <template v-else>填写核对情况或处置理由后方可确认；界面会把实际处置与 AI 建议分开记录。</template>
                  </p>
                  <div v-if="confirmError" class="notice error" style="margin-top:11px" role="alert"><AlertTriangle :size="15" /><span>{{ confirmError }}</span></div>
                  <div class="confirm-actions">
                    <button class="btn primary" type="button" :disabled="confirmDisabled" @click="confirm">
                      <LoaderCircle v-if="confirmBusy" :size="16" class="spin" /><BadgeCheck v-else :size="16" />{{ confirmBusy ? '正在确认归档…' : '确认处置并生成处置单' }}
                    </button>
                    <span class="confirm-note">{{ decision ? `将记录为「${current.dispositions.find(x => x.id === decision)?.label || decision}」` : '请先选择实际处置' }} · 归档后只读</span>
                  </div>
                </div>
              </div>

              <div v-else-if="current.status === 'manual_review'" class="advice-block">
                <div class="manual-review">
                  <h3><UserRound :size="18" />转人工现场复核 · 本工作台不出单</h3>
                  <template v-if="current.advice.identity_ok === false">
                    <p><b>同件校验未通过：</b>{{ current.advice.identity_message || '案卷与照片的件号不一致或缺失。' }}</p>
                    <p>规则没有对这份证据给出返工、降级或放行建议。请核对实物内领标后，用正确件号重新新建案卷、提交同一件样衣的正背面；历史案卷不会被自动补写件号，也不会在这里被确认出单。</p>
                  </template>
                  <template v-else>
                    <p>本案卷出现了超出照片规则可安全建议的情况（例如其他可见异常，或污渍程度 / 区域无法确认）。请不要在这里猜测处置结论。</p>
                    <p>由现场质量人员复核实物后，按企业正式流程处理。本案卷和已提交照片会完整保留；当前工作台不提供“确认出单”按钮。</p>
                  </template>
                </div>
              </div>
              <div v-else-if="current.status === 'collecting'" class="advice-block">
                <div class="insight-empty">
                  <Lock :size="14" style="display:inline;vertical-align:-2px" /> 证据尚未齐全时，确认出单区域保持锁定。请先按左侧提示补齐清晰有效的照片；即使已见异常，也不会提前给出返工 / 降级 / 放行建议。
                </div>
              </div>
            </section>

            <div class="notice"><Info :size="15" /><span>{{ current.notice || meta?.notice }}</span></div>
          </div>
        </div>
      </template>
    </template>

    <Lightbox v-if="lightbox" :src="lightbox.src" :title="lightbox.title" :caption="lightbox.caption" @close="lightbox = null" />
  </main>
</template>

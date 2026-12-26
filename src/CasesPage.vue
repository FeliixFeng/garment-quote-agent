<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { ArrowRight, ClipboardList, FileCheck2, LoaderCircle, Plus, RefreshCw, Search, X } from 'lucide-vue-next'
import { ApiError, getSamples, listCases } from './api'
import type { CaseList, CaseStatus, Sample } from './models'
import { ADVICE_LABELS, STATUS_LABELS, STATUS_TONE } from './models'
import { formatTime } from './ui'

const data = ref<CaseList | null>(null)
const loading = ref(true)
const error = ref('')
const query = ref('')
const status = ref<'' | CaseStatus>('')
const samples = ref<Sample[]>([])

const filters: Array<{ id: '' | CaseStatus; label: string }> = [
  { id: '', label: '全部' }, { id: 'collecting', label: STATUS_LABELS.collecting },
  { id: 'awaiting_confirmation', label: STATUS_LABELS.awaiting_confirmation },
  { id: 'manual_review', label: STATUS_LABELS.manual_review },
  { id: 'archived', label: STATUS_LABELS.archived },
]

async function load() {
  loading.value = true
  error.value = ''
  try { data.value = await listCases(query.value, status.value) } catch (err) {
    error.value = err instanceof ApiError ? err.message : '案卷列表加载失败。'
  } finally { loading.value = false }
}
let debounce: ReturnType<typeof setTimeout> | null = null
watch(query, () => { if (debounce) clearTimeout(debounce); debounce = setTimeout(() => void load(), 260) })
watch(status, () => { void load() })

onMounted(async () => {
  void load()
  try { samples.value = (await getSamples()).items } catch { samples.value = [] }
})
const count = (id: '' | CaseStatus) => (id === '' ? Object.values(data.value?.counts ?? {}).reduce((a, b) => a + b, 0) : data.value?.counts[id] ?? 0)
const items = computed(() => data.value?.items ?? [])
</script>

<template>
  <main class="page">
    <div class="case-head">
      <div>
        <div class="eyebrow">检验案卷与处置单</div>
        <h1>每一次检验，都有据可查。</h1>
        <p class="lede">每份案卷绑定一件样衣的内领标件号；进行中的案卷可继续为这件样衣取证，等待确认的案卷需质检员核对实物，已归档案卷可打开只读处置单。列表支持按案卷号、件号、确认人、处置单号搜索。</p>
      </div>
      <div class="btn-row" style="align-self:flex-end">
        <RouterLink class="btn ghost" :to="{ name: 'home' }"><Plus :size="15" />工作台首页</RouterLink>
      </div>
    </div>

    <div class="cases-toolbar">
      <div class="case-filters" role="group" aria-label="按状态筛选">
        <button v-for="f in filters" :key="f.id" type="button" class="filter-pill" :class="{ active: status === f.id }" @click="status = f.id">{{ f.label }} <i>{{ f.id === '' && !data ? '–' : count(f.id) }}</i></button>
      </div>
      <label class="search-box">
        <Search :size="15" />
        <input v-model="query" type="search" placeholder="案卷号 / 件号 / 确认人 / 处置单号" aria-label="搜索案卷" />
        <button v-if="query" type="button" class="link-btn" style="color:#9aa092;text-decoration:none" aria-label="清空搜索" @click="query = ''"><X :size="14" /></button>
      </label>
    </div>

    <div v-if="error" class="notice error" role="alert" style="margin-bottom:14px"><span>{{ error }}</span><button class="link-btn" type="button" @click="load">重试</button></div>

    <div class="panel case-table">
      <div v-if="loading && !data" class="page-loading" style="padding:56px 20px"><LoaderCircle :size="19" class="spin" />正在读取案卷…</div>
      <template v-else-if="items.length">
        <div class="case-row head" aria-hidden="true">
          <span>案卷 / 受理时间</span><span>状态</span><span>最近摘要</span><span>有效照片</span><span></span>
        </div>
        <RouterLink v-for="c in items" :key="c.id" class="case-row" :to="{ name: 'case', params: { id: c.report_no || c.id } }">
          <div class="cr-no"><span class="mono">{{ c.report_no || c.case_no }}</span><small><template v-if="c.garment_code"><span class="chip tiny outline mono" style="margin-right:5px">{{ c.garment_code }}</span></template><template v-else><span class="chip tiny outline" style="margin-right:5px">历史未绑定</span></template>{{ c.report_no ? `来源案卷 ${c.case_no} · ` : '' }}受理 {{ formatTime(c.created_at) }}</small></div>
          <div class="cr-status-cell"><span class="chip tiny" :class="STATUS_TONE[c.status]">{{ STATUS_LABELS[c.status] }}</span><span v-if="c.advice" class="chip tiny outline" style="margin-left:4px">{{ ADVICE_LABELS[c.advice] }}</span></div>
          <div class="cr-summary">{{ c.status === 'archived' && c.confirmation ? `人工确认：${c.confirmation.decision === 'release' ? '放行' : c.confirmation.decision === 'rework' ? '返工' : '降级'} · ${c.confirmation.confirmer}${c.confirmation.changed_from_advice ? '（改判）' : ''}` : c.summary }}</div>
          <div class="cr-time"><span class="mono">{{ c.valid_count }} / 2</span> <span class="muted">· {{ c.attempts }} 张留痕</span><br /><span class="muted" style="font-size:11px">更新 {{ formatTime(c.updated_at) }}</span></div>
          <div class="cr-arrow"><ArrowRight :size="16" /></div>
        </RouterLink>
        <div v-if="loading" class="page-loading" style="padding:14px"><LoaderCircle :size="15" class="spin" />正在刷新…</div>
      </template>
      <div v-else class="cases-empty">
        <ClipboardList :size="28" style="color:#9ead9b;margin:0 auto 8px" />
        <b>{{ query || status ? '没有符合条件的案卷' : '还没有检验案卷' }}</b>
        <p style="margin:0 0 14px">{{ query || status ? '换一个关键词或清除状态筛选试试。' : '在工作台新建第一份检验案卷，提交正面与背面照片开始体验。' }}</p>
        <RouterLink v-if="!query && !status" class="btn primary small" :to="{ name: 'home' }"><Plus :size="14" />去新建案卷</RouterLink>
        <button v-else class="btn ghost small" type="button" @click="query = ''; status = ''"><RefreshCw :size="14" />清除筛选</button>
      </div>
    </div>

    <div v-if="samples.length" class="notice" style="margin-top:16px"><FileCheck2 :size="15" /><span><strong>教学样图说明：</strong>样图是项目自制的示意图，仅用于体验流程，不是真实成衣检测样本；对应预期分支见 <RouterLink to="/rules">规则与边界</RouterLink>。视觉模型的实际观察结果可能不同，须以界面显示与实物核对为准。</span></div>
  </main>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import { ChevronDown, CircleHelp, FileImage, ShieldCheck, Sparkles, SwatchBook } from 'lucide-vue-next'
import { citationNumber, prepareAnswer, restoreAnswer } from './citations'
import type { Product, Turn } from './models'

const props = defineProps<{ turn: Turn; index: number }>()
const sources = computed(() => props.turn.knowledge ?? [])
const products = computed(() => props.turn.products ?? [])
const prepared = computed(() => prepareAnswer(props.turn.assistant_text, sources.value))
const answerHtml = computed(() => {
  // Render and sanitize the model's Markdown first. Citation tokens are plain
  // alphanumeric slots, then restored to escaped <sup> bubbles after sanitizing.
  const rendered = marked.parse(prepared.value.text, { async: false, gfm: true }) as string
  return restoreAnswer(DOMPurify.sanitize(rendered), prepared.value.refs)
})
const unknownRefs = computed(() => {
  const ids = new Set(sources.value.map(source => source.id))
  return prepared.value.refs.filter(ref => !ids.has(ref.id))
})
function budgetLabel(product: Product): string {
  const status = product.budget_status ?? (product.over_budget === true ? 'over_budget' : 'not_provided')
  return {
    within_budget: '预算内',
    over_budget: '超出预算',
    not_provided: '未提供预算上限',
  }[status]
}
function budgetClass(product: Product): string {
  const status = product.budget_status ?? (product.over_budget === true ? 'over_budget' : 'not_provided')
  return status === 'over_budget' ? 'over' : status === 'not_provided' ? 'unrated' : ''
}
</script>

<template>
  <article class="zc-turn" :aria-label="`第 ${index + 1} 轮对话`">
    <div class="zc-user-row">
      <div class="zc-user-bubble">
        <div class="zc-user-caption"><span>你的提问</span><small>第 {{ index + 1 }} 轮</small></div>
        <p class="zc-user-text">{{ turn.user_text }}</p>
        <span v-if="turn.image_name" class="zc-image-note"><FileImage :size="14" aria-hidden="true" />随本轮上传：{{ turn.image_name }}</span>
      </div>
    </div>

    <div class="zc-assistant-row" :data-answer-turn="turn.id">
      <div class="zc-assistant-mark" aria-hidden="true">织</div>
      <div class="zc-assistant-column">
        <div class="zc-assistant-line" aria-hidden="true"></div>
        <section class="zc-answer-card" :aria-label="`织见在第 ${index + 1} 轮的回答`">
          <div class="zc-answer-meta">
            <span class="zc-answer-icon"><Sparkles :size="15" :stroke-width="1.7" aria-hidden="true" /></span>
            <span>织见 · 面料顾问</span>
            <span class="zc-answer-rule"></span>
            <small>仅供消费参考</small>
          </div>
          <div class="zc-answer-body" v-html="answerHtml"></div>

          <div v-if="products.length" class="zc-products">
            <div class="zc-products-head">
              <div><span class="zc-overline">A SMALL, TRANSPARENT CATALOG</span><h3>可以对照看看</h3></div>
              <span>项目合成演示数据 · 非真实在售商品</span>
            </div>
            <div class="zc-product-grid">
              <div v-for="(product, productIndex) in products" :key="product.id ?? product.name" class="zc-product-card">
                <div class="zc-product-top">
                  <span class="zc-product-index">{{ String(productIndex + 1).padStart(2, '0') }}</span>
                  <span class="zc-budget-pill" :class="budgetClass(product)">{{ budgetLabel(product) }}</span>
                </div>
                <strong>{{ product.name }}</strong>
                <span class="zc-product-fiber">{{ product.fiber }}</span>
                <div class="zc-product-bottom"><span>¥{{ product.price }}</span><small>{{ product.source }}</small></div>
              </div>
            </div>
          </div>

          <details class="zc-evidence">
            <summary>
              <span class="zc-evidence-title"><span class="zc-evidence-icon"><SwatchBook :size="15" aria-hidden="true" /></span><span><strong>知识依据</strong><small>{{ sources.length ? `本轮参考的 ${sources.length} 张知识卡` : '本轮没有命中知识卡' }}</small></span></span>
              <span class="zc-evidence-toggle"><span>查看卡片</span><ChevronDown :size="16" aria-hidden="true" /></span>
            </summary>
            <div class="zc-evidence-content">
              <template v-if="sources.length">
                <div v-for="source in sources" :key="source.id" class="zc-source-card">
                  <div class="zc-source-heading">
                    <span v-if="citationNumber(prepared.refs, source.id)" class="zc-source-number" :title="`正文引用编号 ${citationNumber(prepared.refs, source.id)}`">{{ citationNumber(prepared.refs, source.id) }}</span>
                    <span v-else class="zc-source-uncited">备查</span>
                    <strong>{{ source.title }}</strong>
                    <code>{{ source.id }}</code>
                  </div>
                  <p>{{ source.text }}</p>
                  <small>来源：{{ source.source }}</small>
                </div>
              </template>
              <div v-else class="zc-empty-evidence"><CircleHelp :size="17" aria-hidden="true" /><span>本次没有命中本地知识卡。有关面料的结论，请结合标签信息进一步核实。</span></div>
              <p v-if="unknownRefs.length" class="zc-citation-warning"><CircleHelp :size="14" aria-hidden="true" />正文有 {{ unknownRefs.length }} 条引用（{{ unknownRefs.map(ref => ref.id).join('、') }}）不在本轮检索卡片中，编号仅保留模型标注，无法展开原文。</p>
              <p class="zc-evidence-foot"><ShieldCheck :size="14" aria-hidden="true" />卡片是检索资料，编号是模型自报的引用标注，均需结合原文核实。</p>
            </div>
          </details>
        </section>
      </div>
    </div>
  </article>
</template>

<style src="./conversation-turn.css"></style>

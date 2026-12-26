<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import {
  AlertTriangle, ArrowDown, ArrowLeft, ArrowLeftRight, ArrowUp, Info, LoaderCircle, Search,
} from 'lucide-vue-next'
import { ApiError, getOrder, getSamples } from './api'
import type { OrderMeta, Sample } from './models'
import { ADVICE_LABELS } from './models'

const meta = ref<OrderMeta | null>(null)
const samples = ref<Sample[]>([])
const error = ref('')
const loading = ref(true)
const query = ref('')

onMounted(async () => {
  try {
    const [order, sampleList] = await Promise.all([getOrder(), getSamples().catch(() => ({ items: [] as Sample[] }))])
    meta.value = order
    samples.value = sampleList.items
  } catch (err) { error.value = err instanceof ApiError ? err.message : '规则加载失败。' }
  finally { loading.value = false }
})

const filteredRules = computed(() => {
  const q = query.value.trim().toLowerCase()
  return (meta.value?.rules ?? []).filter(r => !q || `${r.id} ${r.title} ${r.condition} ${r.explanation}`.toLowerCase().includes(q))
})
const sampleGroups = computed(() => {
  const groups = new Map<string, Sample[]>()
  for (const s of samples.value) { if (!groups.has(s.case)) groups.set(s.case, []); groups.get(s.case)!.push(s) }
  return [...groups.values()]
})
const TONE: Record<string, string> = {
  awaiting_evidence: 'muted', manual_review: 'warning', rework: 'danger', downgrade: 'accent', release: 'success',
}
</script>

<template>
  <main class="page">
    <div class="case-head">
      <div>
        <div class="eyebrow">规则、词表与业务边界</div>
        <h1>规则是公开的，结论可追溯。</h1>
        <p class="lede">这里展示后端实际加载的规则集、可见缺陷词表和处置口径。规则只依据有效照片中可观察的类别、区域与程度，不凭照片判断成分、理化性能、隐蔽缺陷或赔偿。</p>
      </div>
      <div class="btn-row" style="align-self:flex-end">
        <RouterLink class="btn ghost" to="/"><ArrowLeft :size="15" />返回质检工作台</RouterLink>
      </div>
    </div>

    <div v-if="loading" class="page-loading"><LoaderCircle :size="20" class="spin" />正在加载规则…</div>
    <div v-else-if="error || !meta" class="notice error"><AlertTriangle :size="16" /><span>{{ error || '规则暂不可用。' }}</span></div>
    <template v-else>
      <div class="notice warn" style="margin-bottom:16px"><AlertTriangle :size="16" /><span><strong>{{ meta.ruleset.label }} · {{ meta.ruleset.source }}。</strong>{{ meta.notice }}该规则用于课程演示，不能作为真实生产或交易质量依据，也未声明对标特定国家 / 行业标准条款。</span></div>

      <section class="panel panel-pad" style="margin-bottom:18px">
        <div class="panel-head"><span class="panel-no">01</span><div><h2>程序实际流程</h2><p>视觉模型只看可见事实；规则引擎决定建议；质检员签认才出单</p></div></div>
        <div class="flow" style="grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:6px;margin-top:0">
          <div class="flow-step" style="border-bottom:0;border:1px solid #e1e6db;border-radius:9px;padding:11px 12px;background:#fbfcf8"><i>1</i><b>受理案卷</b><span>待补证</span></div>
          <div class="flow-step" style="border-bottom:0;border:1px solid #e1e6db;border-radius:9px;padding:11px 12px;background:#fbfcf8"><i>2</i><b>照片观察</b><span>视觉 JSON</span></div>
          <div class="flow-step" style="border-bottom:0;border:1px solid #e1e6db;border-radius:9px;padding:11px 12px;background:#fbfcf8"><i>3</i><b>本地规则</b><span>建议 + 命中条款</span></div>
          <div class="flow-step" style="border-bottom:0;border:1px solid #e1e6db;border-radius:9px;padding:11px 12px;background:#fbfcf8"><i>4</i><b>知识卡检索</b><span>仅辅助解释</span></div>
          <div class="flow-step" style="border-bottom:0;border:1px solid #e1e6db;border-radius:9px;padding:11px 12px;background:#fbfcf8"><i>5</i><b>人工确认</b><span>归档出单</span></div>
        </div>
        <p class="capture-hint" style="margin-top:10px">程序是单智能体工作流（LangGraph 显式状态图）：<b>photo_observer</b>（视觉模型只输出观察 JSON）→ <b>evaluate_case</b>（确定性规则）→ 条件分支：待补证 / 转现场复核结束，或 <b>knowledge_cards</b> 仅在形成可确认建议时检索解释卡 → 回到人工确认入口。知识卡不参与处置判定。</p>
      </section>

      <div class="rules-layout">
        <section class="panel panel-pad">
          <div class="panel-head">
            <span class="panel-no">02</span>
            <div><h2>取证与处置规则 · {{ meta.ruleset.label }}</h2><p>共 {{ meta.rules.length }} 条，界面显示兼容实际加载内容</p></div>
            <span class="spacer"></span>
            <label class="search-box" style="height:34px;width:min(190px,100%)"><Search :size="14" /><input v-model="query" type="search" placeholder="筛选规则编号或关键词" aria-label="筛选规则" /></label>
          </div>
          <div v-for="r in filteredRules" :key="r.id" class="rule-card">
            <div class="rc-top">
              <span class="rt-id" style="font-family:ui-monospace,Consolas,monospace;font-size:11.5px;font-weight:600;color:#36604a;background:#e9f0e8;border-radius:5px;padding:1px 7px">{{ r.id }}</span>
              <b>{{ r.title }}</b>
              <span class="spacer"></span>
              <span class="chip tiny" :class="TONE[r.advice]">{{ ADVICE_LABELS[r.advice] }}</span>
            </div>
            <p><b>触发条件：</b>{{ r.condition }}</p>
            <p><b>规则说明：</b>{{ r.explanation }}</p>
          </div>
          <div v-if="!filteredRules.length" class="empty-hint">没有匹配“{{ query }}”的规则。</div>
        </section>

        <div class="stack">
          <section class="panel panel-pad">
            <div class="panel-head"><span class="panel-no">03</span><div><h2>可用观察词表</h2><p>模型只能使用以下枚举，越界输出会被拒绝入库</p></div></div>
            <div class="vocab-group">
              <h3>照片质量 quality</h3>
              <div v-for="v in meta.quality" :key="v.id" class="vocab-row"><b>{{ v.label }} <span class="term">{{ v.id }}</span></b><span>{{ v.description }}</span></div>
            </div>
            <div class="vocab-group">
              <h3>可见异常类别 type</h3>
              <div v-for="v in meta.defect_types" :key="v.id" class="vocab-row"><b>{{ v.label }} <span class="term">{{ v.id }}</span></b><span>{{ v.description }} <br /><span class="muted">{{ v.care }}</span></span></div>
            </div>
            <div class="vocab-group">
              <h3>程度 severity</h3>
              <div v-for="v in meta.severities" :key="v.id" class="vocab-row"><b>{{ v.label }} <span class="term">{{ v.id }}</span></b><span>{{ v.description }}</span></div>
            </div>
            <div class="vocab-group">
              <h3>区域 zone</h3>
              <div v-for="v in meta.zones" :key="v.id" class="vocab-row"><b>{{ v.label }} <span class="term">{{ v.id }}</span></b><span>{{ v.description }}</span></div>
            </div>
          </section>

          <section class="panel panel-pad">
            <div class="panel-head"><span class="panel-no">04</span><div><h2>三种实际处置与交接</h2><p>建议采纳仍需人工签认；改判与降级须写明依据</p></div></div>
            <div v-for="d in meta.dispositions" :key="d.id" class="rule-card">
              <div class="rc-top"><b>{{ d.label }}</b><span class="chip tiny outline">建议口径：{{ d.advice_label }}</span></div>
              <p><b>下一步：</b>{{ d.next }}</p>
              <p><b>交接：</b>{{ d.handoff }}</p>
            </div>
          </section>
        </div>
      </div>

      <section class="panel panel-pad" style="margin-top:18px">
        <div class="panel-head"><span class="panel-no">05</span><div><h2>上下游怎样衔接</h2><p>在缝制完成到包装之间承担的检查责任与边界</p></div></div>
        <div class="rules-intro-grid">
          <div class="rule-card">
            <div class="rc-top"><ArrowUp :size="16" color="#5e7f66" /><b>上游：缝制与成衣整理</b></div>
            <p><b>输入：</b>完成车缝、锁眼钉扣、外观整理的约定款衬衫；每条待检来料还应有可核对的单件标识（本演示用内领标上的件号 SH-101-件号），以及该件样衣的正面 / 背面照片。</p>
            <p><b>本环节：</b>先绑定单件，再只对属于该件、清晰照片中的可见异常做提示与建议。规则建议返工的，交缝制返修工位处理并复检；发现“其他异常”、无法确认程度 / 区域，或正背面件号不一致的，转人工现场复核。不追溯断针、缝线牢度、隐蔽部位或面料成分。</p>
            <p><b>不给上游：</b>自动索赔、责任判定、整批合格率或根因分析结论。同件校验是对“这张照片能不能算进这份案卷”的流程门控，不是自动鉴定衣物真伪或追溯实物能力的声明。</p>
          </div>
          <div class="rule-card">
            <div class="rc-top"><ArrowDown :size="16" color="#5e7f66" /><b>下游：包装、质检档案与降级流程</b></div>
            <p><b>建议放行：</b>经质检员核对实物并确认放行后，随本项可见外观检查记录交包装工序。</p>
            <p><b>建议降级：</b>须质量 / 业务明确批准可接收并写明批准依据或接收用途，才进入降级流程。系统不自动改等级、价格或库存。</p>
            <p><b>建议返工：</b>交缝制返修工位处理，完成后必须转复检。处置单只读留痕，并记录绑定件号与每张证据的声明件号；不直接写回 ERP / MES / WMS。</p>
          </div>
        </div>
        <div class="notice" style="margin-top:12px"><ArrowLeftRight :size="15" /><span><strong>不复用的旧业务：</strong>旧版“消费顾问”的问答、商品比较与消费咨询记录已停用，不再作为质检接口或历史数据。本项目当前只承载“成衣外观质检”一条工序链，不声称涵盖纺织服装产业链任意工序。</span></div>
      </section>

      <section class="panel panel-pad" style="margin-top:18px">
        <div class="panel-head"><span class="panel-no">06</span><div><h2>教学样图与预期演示分支</h2><p>自制示意 PNG，非真实成衣照片；最终建议以视觉模型实际观察后的规则结果为准</p></div></div>
        <div v-for="(group, gi) in sampleGroups" :key="gi" style="display:flex;gap:14px;align-items:flex-start;flex-wrap:wrap;padding:12px 0;border-top:1px solid var(--line-soft)">
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <div v-for="s in group" :key="s.id" style="width:88px">
              <img :src="`/api/samples/${s.id}/image`" :alt="s.title" loading="lazy" style="border-radius:7px;border:1px solid #e0e2d8;background:#efeee6;aspect-ratio:5/6;object-fit:cover;width:88px" />
              <small style="display:block;font-size:11px;color:#7d8378;margin-top:4px;line-height:1.5">{{ s.title }}</small>
            </div>
          </div>
          <div style="flex:1;min-width:220px;padding-top:4px">
            <p style="margin:0 0 3px"><span class="chip tiny outline mono">{{ group[0].garment_code || group[0].garment_id }}</span> <small class="muted">同一件样衣的两面 · 内领标印有此件号</small></p>
            <p style="margin:0;font-size:13px;color:#48564b;line-height:1.85">{{ group.map(s => s.hint).join(' ') }}</p>
            <p class="capture-hint" style="margin-top:3px">{{ group.map(s => s.file).join(' · ') }}</p>
          </div>
        </div>
        <div class="notice info" style="margin-top:12px"><Info :size="15" /><span><b>如何体验：</b>在工作台首页填写样衣内领标上的<b>件号字母</b> → 按这件样衣新建案卷 → 选正面或背面视角 → 点选该件样衣的对应样图（或上传这件样衣的照片）→ 核对预览 → 点“提交照片取证”。样图按件号分组、每张内领标印有 SH-101-件号，案卷只列出绑定件号的那一组；A、B、T、C、R、D 各有干净的正背面，X 只有失焦正面可用于体验缺件。至少需要同一件样衣的正面与背面；一次只提交一张。模型调用需要真实视觉服务，失败会提示原因且不会把失败照片入库。</span></div>
      </section>

      <section class="panel panel-pad" style="margin-top:18px">
        <div class="panel-head"><span class="panel-no">07</span><div><h2>已知边界与未验证事项</h2><p>写进程序与文档，不把教学演示包装成生产系统</p></div></div>
        <ul class="principle-list">
          <li><AlertTriangle :size="17" /><span><b>仅限照片可见外观。</b>不检测面料成分、纤维含量、尺寸、色牢度、甲醛、pH、强力、缝口强力或隐蔽区域；不推断缺陷原因。</span></li>
          <li><AlertTriangle :size="17" /><span><b>不对视觉模型准确率作保证。</b>模型可能漏记浅淡污渍、错记程度或区域；样图分支是设计期望，不是准确率评测。需要真实照片集、模型实际运行记录与人工复核结果才能评价效果。</span></li>
          <li><AlertTriangle :size="17" /><span><b>规则为项目自编教学口径。</b>{{ meta.ruleset.label }} 不是正式国家标准或企业标准；不得据此对外宣称合规、认证或真实责任划分。</span></li>
          <li><AlertTriangle :size="17" /><span><b>知识卡仅辅助解释。</b>检索卡是自编规则摘要，向量相似度不是正确率或置信度；未经验证时请以后端规则条款与原文为准。</span></li>
          <li><AlertTriangle :size="17" /><span><b>单机本地演示。</b>无账号权限 / 多租户隔离 / 审计签名 / 并发生产保障；仅单款衬衫教学约定与示意样图，不能直接外推到其他款式、面料或真实产线。</span></li>
        </ul>
      </section>
    </template>
  </main>
</template>

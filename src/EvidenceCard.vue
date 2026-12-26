<script setup lang="ts">
import { computed } from 'vue'
import { ZoomIn, ImageOff } from 'lucide-vue-next'
import type { Evidence } from './models'
import { QUALITY_TONE, formatBytes, formatTime } from './ui'

const props = defineProps<{ item: Evidence; compact?: boolean }>()
const emit = defineEmits<{ zoom: [item: Evidence] }>()
const tone = computed(() => QUALITY_TONE[props.item.quality] ?? 'danger')
const clear = computed(() => props.item.quality === 'clear')
</script>

<template>
  <div class="evidence-row" :class="{ invalid: !clear, compact }">
    <button v-if="clear" type="button" class="evidence-thumb" :aria-label="`查看${item.view_label || ''}原图`" @click="emit('zoom', item)">
      <img :src="item.image_url" :alt="`${item.view_label || ''}取证照片`" loading="lazy" />
      <span class="zoom"><ZoomIn :size="13" /></span>
    </button>
    <div v-else class="evidence-thumb" aria-hidden="true">
      <img :src="item.image_url" :alt="`${item.view_label || ''}质量不足照片`" loading="lazy" style="opacity:.55" />
      <span class="zoom"><ZoomIn :size="13" /></span>
    </div>
    <div class="evidence-body">
      <div class="evidence-top">
        <b>{{ item.view_label || item.view }}</b>
        <span v-if="item.garment_id" class="chip tiny outline mono" :title="item.garment_id === 'legacy-unbound' ? '历史案卷未绑定单件' : '提交照片时声明的所属件号'">{{ item.garment_id === 'legacy-unbound' ? '历史未绑定' : `声明件号 ${item.garment_code || item.garment_id}` }}</span>
        <span class="chip tiny" :class="tone"><ImageOff v-if="!clear" :size="11" />{{ item.quality_label || item.quality }}</span>
        <span v-if="!clear" class="chip tiny outline">不计入判定</span>
        <time>{{ formatTime(item.created_at) }}</time>
      </div>
      <p class="evidence-summary" :class="{ issue: !clear }">{{ item.summary }}</p>
      <ul v-if="item.defects.length" class="defect-list">
        <li v-for="(d, i) in item.defects" :key="i">
          <span class="dtag">{{ d.type_label }}</span> · {{ d.severity_label }} · {{ d.zone_label }}<br />{{ d.description }}
        </li>
      </ul>
      <p v-if="item.note" class="evidence-note">拍摄备注：{{ item.note }} <span class="muted">（仅作背景，不是缺陷证据）</span></p>
      <span class="evidence-file">{{ item.original_name }} · {{ formatBytes(item.size_bytes) }}</span>
    </div>
  </div>
</template>

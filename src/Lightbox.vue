<script setup lang="ts">
import { onBeforeUnmount, watch } from 'vue'
import { X } from 'lucide-vue-next'

const props = defineProps<{ src: string; title: string; caption?: string }>()
const emit = defineEmits<{ close: [] }>()

function onKey(e: KeyboardEvent) {
  if (e.key === 'Escape') emit('close')
}
watch(() => props.src, (src) => {
  if (src) window.addEventListener('keydown', onKey)
  else window.removeEventListener('keydown', onKey)
}, { immediate: true })
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <Teleport to="body">
    <div v-if="src" class="lightbox" role="dialog" aria-modal="true" :aria-label="title" @click.self="emit('close')">
      <figure class="lightbox-card">
        <button class="lightbox-close" type="button" aria-label="关闭原图预览" @click="emit('close')"><X :size="20" /></button>
        <img :src="src" :alt="title" />
        <figcaption>
          <b>{{ title }}</b>
          <span v-if="caption">{{ caption }}</span>
        </figcaption>
      </figure>
    </div>
  </Teleport>
</template>

<template>
  <span class="champion-icon-wrap" :style="wrapStyle">
    <img
      v-if="src && !broken"
      class="champion-icon-img"
      :src="src"
      :alt="altText"
      loading="lazy"
      draggable="false"
      @error="broken = true"
    />
    <span v-else class="champion-icon-fallback" :title="altText">{{ fallbackLetter }}</span>
  </span>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { championIconSrc } from '../utils/championAsset'

const props = defineProps({
  championId: { type: Number, default: 0 },
  championName: { type: String, default: '' },
  size: { type: Number, default: 40 },
  round: { type: Boolean, default: true }
})

const broken = ref(false)

watch(
  () => props.championId,
  () => {
    broken.value = false
  }
)

const src = computed(() => championIconSrc(props.championId))

const altText = computed(() => props.championName || `champion ${props.championId}`)

const fallbackLetter = computed(() => {
  const n = props.championName || '?'
  return n.slice(0, 1).toUpperCase()
})

const wrapStyle = computed(() => ({
  width: `${props.size}px`,
  height: `${props.size}px`,
  borderRadius: props.round ? '50%' : '6px'
}))
</script>

<style scoped>
.champion-icon-wrap {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  flex-shrink: 0;
  background: var(--surface-muted, #f5f5f7);
  vertical-align: middle;
}

.champion-icon-img {
  width: 112%;
  height: 112%;
  object-fit: cover;
  display: block;
}

.champion-icon-fallback {
  font-size: 14px;
  font-weight: 600;
  color: var(--muted, #6e6e73);
}
</style>

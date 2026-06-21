<template>
  <span
    class="gitem"
    :class="{ trinket: trinket, empty: !href }"
    :style="{ width: px, height: px }"
  >
    <img v-if="href" :src="href" alt="" loading="lazy" @error="broken = true" />
    <span v-else class="gitem-ph" />
  </span>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ddragonItemIconUrl } from '../utils/lolAssets'

const props = defineProps({
  itemId: { type: [Number, String], default: 0 },
  size: { type: Number, default: 22 },
  trinket: { type: Boolean, default: false }
})

const broken = ref(false)
watch(
  () => props.itemId,
  () => {
    broken.value = false
  }
)

const href = computed(() => {
  if (broken.value) return ''
  return ddragonItemIconUrl(props.itemId)
})

const px = computed(() => `${props.size}px`)
</script>

<style scoped>
.gitem {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  overflow: hidden;
  background: var(--surface-muted, #f5f5f7);
  border: 1px solid var(--border, rgba(0, 0, 0, 0.1));
  flex-shrink: 0;
}
.gitem.trinket {
  border-radius: 50%;
}
.gitem.empty {
  opacity: 0.35;
}
.gitem img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.gitem-ph {
  width: 40%;
  height: 40%;
  border-radius: 2px;
  background: rgba(0, 0, 0, 0.045);
}
</style>

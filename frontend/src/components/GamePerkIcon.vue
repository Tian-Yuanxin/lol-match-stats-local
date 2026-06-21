<template>
  <span class="gperk" :style="{ width: box, height: box }">
    <img v-if="url" :src="url" alt="" loading="lazy" @error="url = ''" />
    <span v-else class="gperk-ph" />
  </span>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ddragonPerkIconUrl } from '../utils/lolAssets'

const props = defineProps({
  perkId: { type: [Number, String], default: 0 },
  size: { type: Number, default: 22 }
})

const url = ref('')
const box = computed(() => `${props.size}px`)

watch(
  () => props.perkId,
  async (id) => {
    url.value = await ddragonPerkIconUrl(id)
  },
  { immediate: true }
)
</script>

<style scoped>
.gperk {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  overflow: hidden;
  background: var(--surface-muted, #f5f5f7);
  border: 1px solid var(--border, rgba(0, 0, 0, 0.1));
  flex-shrink: 0;
}
.gperk img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.gperk-ph {
  width: 45%;
  height: 45%;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.045);
}
</style>

<template>
  <span class="gspell" :style="{ width: box, height: box }">
    <img v-if="url" :src="url" alt="" loading="lazy" @error="url = ''" />
    <span v-else class="gspell-ph" />
  </span>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ddragonSummonerSpellIconUrl } from '../utils/lolAssets'

const props = defineProps({
  spellId: { type: [Number, String], default: 0 },
  size: { type: Number, default: 22 }
})

const url = ref('')
const box = computed(() => `${props.size}px`)

watch(
  () => props.spellId,
  async (id) => {
    url.value = await ddragonSummonerSpellIconUrl(id)
  },
  { immediate: true }
)
</script>

<style scoped>
.gspell {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  overflow: hidden;
  background: var(--surface-muted, #f5f5f7);
  border: 1px solid var(--border, rgba(0, 0, 0, 0.1));
  flex-shrink: 0;
}
.gspell img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.gspell-ph {
  width: 45%;
  height: 45%;
  border-radius: 2px;
  background: rgba(0, 0, 0, 0.045);
}
</style>

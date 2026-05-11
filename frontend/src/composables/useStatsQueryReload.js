import { onMounted, onBeforeUnmount } from 'vue'

/** 时间范围 / 含缓存局 等全局统计条件变更时触发回调（见 api/http.js dispatch） */
export function useStatsQueryReload(callback) {
  function handler() {
    callback()
  }
  onMounted(() => {
    window.addEventListener('lol-stats-query-changed', handler)
  })
  onBeforeUnmount(() => {
    window.removeEventListener('lol-stats-query-changed', handler)
  })
}

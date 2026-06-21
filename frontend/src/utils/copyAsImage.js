import html2canvas from 'html2canvas'

/**
 * 将 DOM 节点渲染为 PNG 并写入剪贴板；失败时触发下载。
 * @returns {{ via: 'clipboard' | 'download' }}
 */
export async function copyElementAsImage(element, options = {}) {
  if (!element) throw new Error('无可截图内容')

  const canvas = await html2canvas(element, {
    backgroundColor: options.backgroundColor ?? '#ffffff',
    scale: options.scale ?? Math.min(window.devicePixelRatio || 1, 2),
    useCORS: true,
    logging: false,
    scrollX: 0,
    scrollY: 0
  })

  const blob = await new Promise((resolve, reject) => {
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('生成图片失败'))), 'image/png')
  })

  if (navigator.clipboard?.write && window.ClipboardItem) {
    try {
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })])
      return { via: 'clipboard' }
    } catch {
      /* fallback download */
    }
  }

  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = options.filename ?? `lol-ai-${Date.now()}.png`
  a.click()
  URL.revokeObjectURL(url)
  return { via: 'download' }
}

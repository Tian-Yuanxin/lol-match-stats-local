import { marked } from 'marked'
import DOMPurify from 'dompurify'

marked.setOptions({
  gfm: true,
  breaks: true
})

/** 将 Markdown 转为可安全插入 v-html 的 HTML */
export function renderMarkdown(text) {
  if (text == null || text === '') return ''
  const raw = marked.parse(String(text), { async: false })
  return DOMPurify.sanitize(raw, { USE_PROFILES: { html: true } })
}

import { nextTick, onBeforeUnmount, onMounted } from 'vue'

const MOTION_MODE_KEY = 'lol_stats_motion_mode'
const DEFAULT_REVEAL_CONFIG = {
  rootMargin: '0px 0px -8% 0px',
  threshold: 0.12
}
const SCROLL_LINKED_REVEAL_MODES = new Set(['slide-right', 'slide-left', 'rise', 'spotlight'])

export function useScrollReveal(rootRef = null) {
  const observers = new Map()
  const scrollLinkedItems = new Set()
  let scrollFrame = 0
  let scrollListenersReady = false

  function getMotionMode() {
    try {
      const mode = localStorage.getItem(MOTION_MODE_KEY)
      return mode === 'on' || mode === 'off' || mode === 'system' ? mode : 'system'
    } catch {
      return 'system'
    }
  }

  function shouldReduceMotion() {
    const mode = getMotionMode()
    if (mode === 'on') return false
    if (mode === 'off') return true
    return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  }

  function getRoot() {
    return rootRef?.value || document
  }

  function revealNow(el) {
    el.classList.add('is-visible')
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value))
  }

  function easeScrollProgress(value) {
    return value * value * (3 - 2 * value)
  }

  function getRevealMode(el) {
    const mode = el.dataset.reveal || ''
    return SCROLL_LINKED_REVEAL_MODES.has(mode) ? mode : 'default'
  }

  function isScrollLinkedMode(mode) {
    return SCROLL_LINKED_REVEAL_MODES.has(mode)
  }

  function scrollLinkedTransform(mode, state) {
    const { isMobile, offset, scale, depth } = state
    if (isMobile) {
      return `translate3d(0, ${offset.toFixed(1)}px, 0) scale(${scale.toFixed(3)})`
    }

    if (mode === 'slide-left') {
      return `translate3d(${-offset.toFixed(1)}px, ${(offset * 0.08).toFixed(1)}px, 0) rotateY(${(depth * 1.4).toFixed(2)}deg) scale(${scale.toFixed(3)})`
    }

    if (mode === 'rise') {
      return `translate3d(0, ${(offset * 0.74).toFixed(1)}px, 0) rotateX(${(depth * 1.2).toFixed(2)}deg) scale(${(1 - depth * 0.024).toFixed(3)})`
    }

    if (mode === 'spotlight') {
      return `translate3d(calc(var(--reveal-side, 1) * ${(offset * 0.46).toFixed(1)}px), ${(offset * 0.18).toFixed(1)}px, 0) rotateZ(calc(var(--reveal-side, 1) * ${(depth * -1.1).toFixed(2)}deg)) scale(${(1 - depth * 0.018).toFixed(3)})`
    }

    return `translate3d(${offset.toFixed(1)}px, ${(offset * 0.04).toFixed(1)}px, 0) rotateY(${(depth * -1.2).toFixed(2)}deg) scale(${scale.toFixed(3)})`
  }

  function getObserver() {
    if (observers.has('default')) return observers.get('default')

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            revealNow(entry.target)
            observer.unobserve(entry.target)
          }
        })
      },
      DEFAULT_REVEAL_CONFIG
    )
    observers.set('default', observer)
    return observer
  }

  function clearScrollLinkedStyle(el) {
    el.style.removeProperty('--scroll-reveal-opacity')
    el.style.removeProperty('--scroll-reveal-transform')
    el.style.removeProperty('--scroll-reveal-filter')
    el.style.removeProperty('--scroll-reveal-sheen-opacity')
    el.style.removeProperty('--scroll-reveal-sheen-position')
    el.style.removeProperty('--scroll-reveal-lens-position')
    el.style.removeProperty('--scroll-card-shadow-alpha')
    el.style.removeProperty('--scroll-reveal-origin')
  }

  function updateScrollLinkedReveal() {
    scrollFrame = 0

    if (!scrollLinkedItems.size) return

    if (shouldReduceMotion()) {
      scrollLinkedItems.forEach((el) => {
        clearScrollLinkedStyle(el)
        revealNow(el)
      })
      return
    }

    const viewportHeight = window.innerHeight || 1
    const viewportWidth = window.innerWidth || 1
    const isMobile = viewportWidth <= 719
    const startLine = viewportHeight * (isMobile ? 0.94 : 0.92)
    const endLine = viewportHeight * (isMobile ? 0.48 : 0.56)
    const travel = isMobile ? 18 : clamp(viewportWidth * 0.18, 180, 320)
    const minOpacity = isMobile ? 0.14 : 0.3
    const maxScroll = Math.max(0, document.documentElement.scrollHeight - viewportHeight)
    const scrollRemaining = Math.max(0, maxScroll - window.scrollY)
    const bottomAssistDistance = viewportHeight * (isMobile ? 0.5 : 0.42)
    const bottomProgress = maxScroll > 0
      ? clamp(1 - scrollRemaining / bottomAssistDistance, 0, 1)
      : 0

    scrollLinkedItems.forEach((el) => {
      if (!document.documentElement.contains(el)) {
        scrollLinkedItems.delete(el)
        return
      }

      const top = el.getBoundingClientRect().top
      const viewportProgress = clamp((startLine - top) / (startLine - endLine), 0, 1)
      const rawProgress = Math.max(viewportProgress, bottomProgress)
      const progress = easeScrollProgress(rawProgress)
      const depth = 1 - progress
      const offset = travel * (1 - progress)
      const scale = 1 - depth * (isMobile ? 0.01 : 0.018)
      const blur = isMobile ? 0 : depth * 0.9
      const opacity = minOpacity + (1 - minOpacity) * progress
      const mode = getRevealMode(el)
      const fromLeft = mode === 'slide-left'
      const fromBottom = mode === 'rise'
      const spotlight = mode === 'spotlight'
      const sheen = 0.38 + Math.sin(progress * Math.PI) * (fromBottom ? 0.28 : 0.34)
      const sheenX = fromBottom ? 50 : fromLeft ? 118 - progress * 116 : -18 + progress * 118
      const sheenY = fromBottom ? 104 - progress * 88 : spotlight ? 18 + progress * 46 : 8 + progress * 42
      const lensX = fromBottom ? 50 : fromLeft ? 82 - progress * 52 : 18 + progress * 54
      const lensY = fromBottom ? 78 - progress * 58 : 0 + progress * 34
      const shadowAlpha = isMobile ? 0.12 : 0.07 + progress * 0.09

      el.classList.toggle('is-visible', rawProgress >= 0.98)
      el.style.setProperty('--scroll-reveal-opacity', opacity.toFixed(3))
      el.style.setProperty('--scroll-reveal-transform', scrollLinkedTransform(mode, { isMobile, offset, scale, depth }))
      el.style.setProperty('--scroll-reveal-filter', `saturate(${(0.96 + progress * 0.05).toFixed(3)}) blur(${blur.toFixed(2)}px)`)
      el.style.setProperty('--scroll-reveal-sheen-opacity', sheen.toFixed(3))
      el.style.setProperty('--scroll-reveal-sheen-position', `${sheenX.toFixed(1)}% ${sheenY.toFixed(1)}%`)
      el.style.setProperty('--scroll-reveal-lens-position', `${lensX.toFixed(1)}% ${lensY.toFixed(1)}%`)
      el.style.setProperty('--scroll-card-shadow-alpha', shadowAlpha.toFixed(3))
      el.style.setProperty('--scroll-reveal-origin', fromLeft ? '28% 50%' : fromBottom ? '50% 86%' : spotlight ? '50% 50%' : '72% 50%')
    })
  }

  function scheduleScrollLinkedReveal() {
    if (scrollFrame) return
    scrollFrame = window.requestAnimationFrame(updateScrollLinkedReveal)
  }

  function ensureScrollListeners() {
    if (scrollListenersReady) return
    window.addEventListener('scroll', scheduleScrollLinkedReveal, { passive: true })
    window.addEventListener('resize', scheduleScrollLinkedReveal)
    scrollListenersReady = true
  }

  async function refreshReveal(options = {}) {
    await nextTick()
    const root = getRoot()
    const allItems = Array.from(root.querySelectorAll('[data-reveal]'))
    if (!allItems.length) return

    if (shouldReduceMotion() || !('IntersectionObserver' in window)) {
      allItems.forEach((el) => {
        clearScrollLinkedStyle(el)
        revealNow(el)
      })
      return
    }

    const activeScrollItems = new Set(allItems.filter((el) => isScrollLinkedMode(getRevealMode(el))))
    scrollLinkedItems.forEach((el) => {
      if (!activeScrollItems.has(el) || !document.documentElement.contains(el)) {
        scrollLinkedItems.delete(el)
      }
    })

    activeScrollItems.forEach((el) => {
      scrollLinkedItems.add(el)
      if (options.reset) el.classList.remove('is-visible')
    })
    if (activeScrollItems.size) {
      ensureScrollListeners()
      scheduleScrollLinkedReveal()
    }

    const items = allItems.filter((el) => !isScrollLinkedMode(getRevealMode(el)) && !el.classList.contains('is-visible'))
    items.forEach((el, i) => {
      if (!el.style.getPropertyValue('--reveal-delay')) {
        el.style.setProperty('--reveal-delay', `${Math.min(i, 6) * 55}ms`)
      }
      getObserver().observe(el)
    })
  }

  function handleMotionChanged() {
    refreshReveal({ reset: true })
  }

  onMounted(() => {
    refreshReveal()
    window.addEventListener('lol-stats-motion-changed', handleMotionChanged)
  })

  onBeforeUnmount(() => {
    window.removeEventListener('lol-stats-motion-changed', handleMotionChanged)
    if (scrollListenersReady) {
      window.removeEventListener('scroll', scheduleScrollLinkedReveal)
      window.removeEventListener('resize', scheduleScrollLinkedReveal)
    }
    if (scrollFrame) window.cancelAnimationFrame(scrollFrame)
    scrollLinkedItems.clear()
    observers.forEach((observer) => observer.disconnect())
    observers.clear()
  })

  return { refreshReveal }
}

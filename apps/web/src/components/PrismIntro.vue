<script setup lang="ts">
import { gsap } from 'gsap'
import { onBeforeUnmount, onMounted, ref } from 'vue'

const props = defineProps<{ anchor: HTMLImageElement }>()
const storageKey = 'prism:seen-intro'
const motion = window.matchMedia('(prefers-reduced-motion: reduce)')
const colors = ['var(--question)', '#88baf0', 'var(--source)', '#d1ff45', '#e3c46a', '#f0ac74', 'var(--inference)']

function firstVisit() {
  try {
    return window.localStorage.getItem(storageKey) === null
  } catch {
    return true
  }
}

const visible = ref(!motion.matches && firstVisit())
const overlay = ref<HTMLElement>()
const artwork = ref<HTMLElement>()
const spectrum = ref<HTMLElement>()
const badge = ref<HTMLElement>()
let timeline: gsap.core.Timeline | undefined
const listeners = new AbortController()

function finish() {
  timeline?.kill()
  listeners.abort()
  visible.value = false
}

onMounted(() => {
  if (!overlay.value || !artwork.value || !spectrum.value || !badge.value) return

  const center = artwork.value.getBoundingClientRect()
  const target = props.anchor.getBoundingClientRect()
  const x = target.left + target.width / 2 - (center.left + center.width / 2)
  const y = target.top + target.height / 2 - (center.top + center.height / 2)

  try {
    window.localStorage.setItem(storageKey, '1')
  } catch {
    // The animation still runs when browser storage is unavailable.
  }

  const signal = listeners.signal
  window.addEventListener('pointerdown', finish, { signal, passive: true })
  window.addEventListener('scroll', finish, { signal, passive: true })
  window.addEventListener('resize', finish, { signal })
  window.addEventListener('keydown', event => {
    if (event.key === 'Tab' || event.key === 'Escape') finish()
  }, { signal })
  motion.addEventListener('change', finish, { signal })

  timeline = gsap.timeline({ onComplete: finish })
    .from(spectrum.value.children, {
      yPercent: 115,
      scaleX: 0.65,
      duration: 0.62,
      stagger: { each: 0.045, from: 'center' },
      ease: 'power3.out',
    })
    .addLabel('dock', '+=0.1')
    .to(artwork.value, { x, y, duration: 0.56, ease: 'power3.inOut' }, 'dock')
    .to(spectrum.value, { scale: 0.18, opacity: 0, duration: 0.5, ease: 'power2.inOut' }, 'dock')
    .to(badge.value, { opacity: 1, duration: 0.26, ease: 'power2.out' }, 'dock+=0.24')
    .to(overlay.value, { opacity: 0, duration: 0.24, ease: 'power2.out' }, 'dock+=0.52')
})

onBeforeUnmount(finish)
</script>

<template>
  <div v-if="visible" ref="overlay" class="prism-intro" aria-hidden="true">
    <div ref="artwork" class="intro-artwork">
      <div ref="spectrum" class="intro-spectrum">
        <span v-for="color in colors" :key="color" :style="{ backgroundColor: color }"></span>
      </div>
      <img ref="badge" class="brand-icon intro-badge" :src="anchor.src" alt="" width="48" height="48">
    </div>
  </div>
</template>

<style scoped>
.prism-intro {
  position: fixed;
  inset: 0;
  z-index: 100;
  display: grid;
  place-items: center;
  overflow: hidden;
  pointer-events: none;
  background: radial-gradient(ellipse at center, #1b2522, var(--ground) 58%);
}

.intro-artwork {
  display: grid;
  place-items: center;
}

.intro-spectrum {
  grid-area: 1 / 1;
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: clamp(7px, 1.6vw, 13px);
  width: clamp(142px, 40vw, 218px);
  aspect-ratio: 1.75;
  overflow: hidden;
}

.intro-badge {
  grid-area: 1 / 1;
  opacity: 0;
}
</style>

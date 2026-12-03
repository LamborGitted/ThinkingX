<script setup lang="ts">
import { computed } from 'vue'
import type { TourRect, TourStep } from '../onboarding'

const props = defineProps<{
  step: TourStep
  index: number
  total: number
  rect: TourRect | null
  placement: 'right' | 'left' | 'bottom' | 'center'
}>()

const emit = defineEmits<{ prev: []; next: []; close: []; jump: [index: number] }>()

const holeStyle = computed(() => {
  if (!props.rect) return undefined
  return {
    left: `${props.rect.x}px`,
    top: `${props.rect.y}px`,
    width: `${props.rect.w}px`,
    height: `${props.rect.h}px`,
  }
})

const cardStyle = computed(() => {
  const rect = props.rect
  if (!rect || props.placement === 'center') return undefined
  if (props.placement === 'right') {
    return {
      left: `${Math.min(rect.x + rect.w + 16, window.innerWidth - 360)}px`,
      top: `${Math.min(Math.max(rect.y + rect.h / 2 - 120, 16), window.innerHeight - 260)}px`,
    }
  }
  if (props.placement === 'left') {
    return {
      left: `${Math.max(rect.x - 356, 16)}px`,
      top: `${Math.min(Math.max(rect.y + rect.h / 2 - 120, 16), window.innerHeight - 260)}px`,
    }
  }
  return {
    left: `${Math.min(Math.max(rect.x, 16), window.innerWidth - 360)}px`,
    top: `${Math.min(rect.y + rect.h + 16, window.innerHeight - 260)}px`,
  }
})

const isLast = computed(() => props.index >= props.total - 1)
</script>

<template>
  <div class="tour-layer" @wheel.prevent>
    <div v-if="rect" class="tour-hole" :style="holeStyle" aria-hidden="true"></div>
    <div
      class="tour-card"
      :class="[`is-${placement}`, { 'is-final': isLast }]"
      :style="cardStyle"
      role="dialog"
      aria-modal="true"
      aria-labelledby="tour-title"
      aria-describedby="tour-body"
      tabindex="-1"
    >
      <header class="tour-head">
        <span class="tour-progress" aria-live="polite">第 {{ index + 1 }} / {{ total }} 步</span>
        <button type="button" class="tour-close" aria-label="跳过导览" @click="emit('close')">跳过</button>
      </header>
      <h2 id="tour-title" class="tour-title">
        <span v-if="isLast" class="tour-final-mark" aria-hidden="true">◆</span>{{ step.title }}
      </h2>
      <p id="tour-body" class="tour-body">{{ step.body }}</p>
      <div class="tour-dots" role="group" aria-label="导览步骤">
        <button
          v-for="dot in total"
          :key="dot"
          type="button"
          class="tour-dot"
          :class="{ 'is-current': dot - 1 === index }"
          :aria-label="`第 ${dot} 步`"
          :aria-current="dot - 1 === index ? 'step' : undefined"
          @click="emit('jump', dot - 1)"
        />
      </div>
      <footer class="tour-actions">
        <button v-if="index > 0" type="button" class="quiet-button" @click="emit('prev')">上一步</button>
        <button type="button" class="primary-button tour-next" @click="emit('next')">
          {{ isLast ? step.primary ?? '开始探索' : '下一步' }}
        </button>
        <button v-if="isLast && step.secondary" type="button" class="quiet-button" @click="emit('close')">
          {{ step.secondary }}
        </button>
      </footer>
      <p class="tour-hint">Esc 退出导览，随时可以点右上角「怎么用」再看一遍。</p>
    </div>
  </div>
</template>

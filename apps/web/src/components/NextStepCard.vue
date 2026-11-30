<script setup lang="ts">
import type { CardAction, NextStepCard } from '../next-steps'

defineProps<{ card: NextStepCard }>()
defineEmits<{
  action: [card: NextStepCard, action: CardAction]
  dismiss: [cardId: string]
}>()
</script>

<template>
  <article class="next-card" :class="`next-card-${card.kind}`">
    <header class="next-card-head">
      <span class="next-card-eyebrow">{{ card.eyebrow }}</span>
      <button type="button" class="next-card-dismiss" :aria-label="`收起这张卡片：${card.title}`" @click="$emit('dismiss', card.id)">×</button>
    </header>
    <h3 class="next-card-title">{{ card.title }}</h3>
    <p class="next-card-body">{{ card.body }}</p>
    <div class="next-card-actions">
      <button
        v-for="action in card.actions"
        :key="action.id"
        type="button"
        class="next-card-action"
        :class="`next-card-action-${action.kind}`"
        @click="$emit('action', card, action)"
      >{{ action.label }}</button>
    </div>
  </article>
</template>

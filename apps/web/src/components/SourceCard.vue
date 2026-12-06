<script setup lang="ts">
import { computed, ref } from 'vue'
import type { components } from '../api.generated'

type Source = components['schemas']['Source']

const props = defineProps<{
  source: Source
  index: number
}>()

const emit = defineEmits<{
  copy: [url: string]
}>()

const expanded = ref(false)
const isLong = computed(() => props.source.text.length > 120)

// `url` is optional in the shared model, and fixture material may leave it empty.
// Only http(s) links are treated as openable, so a malformed link degrades to a note.
const link = computed(() => {
  const raw = props.source.url
  if (!raw) return null
  try {
    const url = new URL(raw)
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null
    return { href: url.toString(), host: url.hostname.replace(/^www\./, '') }
  } catch {
    return null
  }
})

const scopeLabel = computed(() => (props.source.text_scope === 'excerpt' ? '原文摘录' : '来源全文'))
const scopeNote = computed(() => (
  props.source.text_scope === 'excerpt'
    ? '这是检索摘录，不是全文；原站可能要求登录、付费或限制访问。'
    : ''
))
const providerLabel = computed(() => {
  if (props.source.provider === 'fixture') return '离线样例'
  if (props.source.provider === 'zhihu') return '知乎'
  return props.source.provider
})
</script>

<template>
  <article class="source-card" :class="{ 'has-link': link }">
    <header class="source-card-head">
      <span class="source-index" aria-hidden="true">{{ index + 1 }}</span>
      <span class="source-scope">{{ scopeLabel }}</span>
      <span class="source-provider">{{ providerLabel }}</span>
    </header>

    <h4 class="source-title">{{ source.title }}</h4>
    <p class="source-author">
      <span class="source-author-label">作者</span>
      {{ source.author || '未提供' }}
    </p>

    <blockquote class="source-quote" :class="{ 'is-clamped': isLong && !expanded }">{{ source.text }}</blockquote>
    <p v-if="scopeNote" class="source-scope-note">{{ scopeNote }}</p>
    <button
      v-if="isLong"
      type="button"
      class="source-more"
      :aria-expanded="expanded"
      @click="expanded = !expanded"
    >{{ expanded ? '收起原文' : '展开原文' }}</button>

    <footer class="source-links">
      <a
        v-if="link"
        class="source-link"
        :href="link.href"
        target="_blank"
        rel="noreferrer noopener"
      >{{ source.text_scope === 'excerpt' ? '打开来源页' : '打开原文' }} <span aria-hidden="true">↗</span></a>
      <span v-else class="source-no-link">
        {{ source.url ? '链接格式无法识别，请回到原始来源核对' : '这份样例没有附原文链接' }}
      </span>
      <span v-if="link" class="source-host">{{ link.host }}</span>
      <button v-if="link" type="button" class="source-copy" @click="emit('copy', link.href)">复制链接</button>
      <span class="source-id" :title="`来源 ID：${source.id}`">{{ source.id }}</span>
    </footer>
  </article>
</template>

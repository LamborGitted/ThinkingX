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

const isExcerpt = computed(() => props.source.text_scope === 'excerpt')
const scopeLabel = computed(() => (isExcerpt.value ? '材料摘录' : '来源全文'))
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
    <p v-if="isExcerpt" class="source-scope-note">
      这里只展示摘录。<template v-if="link">查看全文时，原站可能要求登录或付费。</template>
    </p>
    <button
      v-if="isLong"
      type="button"
      class="source-more"
      :aria-expanded="expanded"
      @click="expanded = !expanded"
    >{{ expanded ? '收起' : '展开' }}{{ isExcerpt ? '摘录' : '全文' }}</button>

    <footer class="source-links">
      <a
        v-if="link"
        class="source-link"
        :href="link.href"
        target="_blank"
        rel="noreferrer noopener"
      >打开来源页 <span aria-hidden="true">↗</span></a>
      <span v-else class="source-no-link">
        {{ source.url ? '暂时打不开这个来源链接。' : '这份材料没有来源链接。' }}
      </span>
      <span v-if="link" class="source-host">{{ link.host }}</span>
      <button v-if="link" type="button" class="source-copy" @click="emit('copy', link.href)">复制链接</button>
    </footer>
  </article>
</template>

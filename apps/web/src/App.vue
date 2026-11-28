<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { components } from './api.generated'

type Exploration = components['schemas']['Exploration']
const snapshot = ref<Exploration>()
const selectedId = ref('')
const error = ref('')
const selected = computed(() => snapshot.value?.nodes.find(node => node.id === selectedId.value))
const sources = computed(() => snapshot.value?.sources.filter(source => selected.value?.source_ids.includes(source.id)))
const labels = { user_input: '用户问题', source: '来源概括', inference: '模型推断' }

async function load() {
  error.value = ''
  try {
    const path = import.meta.env.MODE === 'fixture' ? '/exploration.json' : '/api/v1/demo'
    const response = await fetch(path)
    if (!response.ok) throw new Error(String(response.status))
    const data: Exploration = await response.json()
    snapshot.value = data
    selectedId.value = data.nodes.find(node => node.basis === 'source')?.id ?? data.nodes[0]?.id ?? ''
  } catch {
    error.value = '读取样例失败，请检查开发服务。'
  }
}

onMounted(load)
</script>

<template>
  <main>
    <header><strong>Prism · 认知棱镜</strong><span>联调样例 · 虚构材料</span></header>
    <template v-if="snapshot">
      <h1>{{ snapshot.question }}</h1>
      <p class="conditions">{{ Object.values(snapshot.conditions).join(' / ') }}</p>
      <div class="workspace">
        <section>
          <h2>观点与前提</h2>
          <button v-for="node in snapshot.nodes" :key="node.id"
            :aria-pressed="selectedId === node.id" @click="selectedId = node.id">
            <small>{{ labels[node.basis] }}{{ node.needs_review ? ' · 待复查' : '' }}</small>
            {{ node.text }}
          </button>
        </section>
        <aside v-if="selected" aria-live="polite">
          <h2>节点依据</h2>
          <p>{{ selected.text }}</p>
          <article v-for="source in sources" :key="source.id">
            <small>{{ source.text_scope === 'excerpt' ? '摘录' : '全文' }} · {{ source.title }}</small>
            <blockquote>{{ source.text }}</blockquote>
            <a v-if="source.url" :href="source.url">查看原文</a>
          </article>
          <small v-if="!sources?.length">此节点没有引用材料。</small>
        </aside>
      </div>
    </template>
    <p v-else-if="error" role="alert">{{ error }} <button @click="load">重试</button></p>
    <p v-else>正在读取样例…</p>
  </main>
</template>

<style>
:root { font-family: Inter, system-ui, sans-serif; color: #1e3233; background: #f7f8f4; }
* { box-sizing: border-box; }
body { margin: 0; }
main { max-width: 64rem; margin: auto; padding: 2rem clamp(1rem, 4vw, 3rem); }
header { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 1rem; border-bottom: 1px solid #bdc8c1; padding-bottom: 1rem; }
header span, small, .conditions { color: #51675d; }
h1 { font-size: clamp(1.75rem, 4vw, 2.8rem); margin: 3rem 0 .5rem; }
h2 { font-size: 1.1rem; }
.workspace { display: grid; grid-template-columns: 1.2fr 1fr; gap: 2rem; margin-top: 2rem; }
button { font: inherit; color: inherit; cursor: pointer; }
section button { width: 100%; display: block; margin: .65rem 0; text-align: left; background: white; border: 1px solid #bdc8c1; border-radius: .5rem; padding: .9rem 1rem; }
button[aria-pressed=true] { border-color: #256954; background: #e6f2ea; }
small { display: block; margin-bottom: .25rem; }
aside { background: #eef1eb; padding: .2rem 1.25rem 1rem; border-radius: .5rem; align-self: start; }
blockquote { border-left: 2px solid #8ba198; margin: .5rem 0; padding-left: .8rem; line-height: 1.65; }
@media (max-width: 42rem) { .workspace { grid-template-columns: 1fr; gap: .5rem; } }
</style>

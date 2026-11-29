<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { components } from './api.generated'

type Exploration = components['schemas']['Exploration']
type Node = Exploration['nodes'][number]

const snapshot = ref<Exploration>()
const selectedId = ref('')
const loading = ref(true)
const error = ref('')
const questionDraft = ref('')
const questionNotice = ref('')
const conversationDraft = ref('')
const localQuestions = ref<string[]>([])
const viewportWidth = ref(window.innerWidth)

const selected = computed(() => snapshot.value?.nodes.find(node => node.id === selectedId.value))
const sources = computed(() => snapshot.value?.sources.filter(source => selected.value?.source_ids.includes(source.id)) ?? [])
const nodeLabels: Record<Node['basis'], string> = {
  user_input: '研究问题',
  source: '来源概括',
  inference: 'AI 推断',
}
const kindLabels: Record<Node['kind'], string> = {
  question: '探索问题',
  claim: '主张',
  premise: '隐含前提',
  evidence: '证据',
  counterexample: '反例',
  user_belief: '用户观点',
}
const statusLabels: Record<NonNullable<Exploration['task']>['status'], string> = {
  queued: '等待开始',
  running: '研究进行中',
  completed: '已完成',
  cancelled: '已停止',
  failed: '研究失败',
}

const positions: Record<string, { x: number; y: number }> = {
  q1: { x: 51, y: 23 },
  c1: { x: 25, y: 61 },
  p1: { x: 72, y: 68 },
}

const graphNodes = computed(() => (snapshot.value?.nodes ?? []).map((node, index) => ({
  node,
  position: positions[node.id] ?? { x: 22 + (index % 3) * 28, y: 44 + Math.floor(index / 3) * 20 },
})))

const graphEdges = computed(() => {
  const nodes = new Map(graphNodes.value.map(item => [item.node.id, item.position]))
  return (snapshot.value?.edges ?? []).flatMap(edge => {
    const origin = nodes.get(edge.origin)
    const target = nodes.get(edge.target)
    return origin && target ? [{ edge, origin, target }] : []
  })
})

function edgePath({ origin, target }: { origin: { x: number; y: number }; target: { x: number; y: number } }) {
  const deltaX = target.x - origin.x
  const deltaY = target.y - origin.y
  const halfNodeWidth = viewportWidth.value <= 390 ? 168 : viewportWidth.value <= 700 ? 160 : 125
  const halfNodeHeight = 52
  const horizontalGap = Math.abs(deltaX * 8) - halfNodeWidth * 2
  const verticalGap = Math.abs(deltaY * 5.2) - halfNodeHeight * 2
  const startX = origin.x * 8
  const startY = origin.y * 5.2
  const endX = target.x * 8
  const endY = target.y * 5.2

  if (horizontalGap > verticalGap) {
    const direction = Math.sign(deltaX)
    return `M ${startX + direction * halfNodeWidth} ${startY} L ${endX - direction * halfNodeWidth} ${endY}`
  }

  const direction = Math.sign(deltaY)
  const startEdgeY = startY + direction * halfNodeHeight
  const endEdgeY = endY - direction * halfNodeHeight
  const controlY = (startEdgeY + endEdgeY) / 2
  return `M ${startX} ${startEdgeY} C ${startX} ${controlY}, ${endX} ${controlY}, ${endX} ${endEdgeY}`
}

async function load() {
  loading.value = true
  error.value = ''
  questionNotice.value = ''

  try {
    const path = import.meta.env.MODE === 'fixture' ? '/exploration.json' : '/api/v1/demo'
    const response = await fetch(path)
    if (!response.ok) throw new Error(String(response.status))

    const data: Exploration = await response.json()
    snapshot.value = data
    questionDraft.value = data.question
    selectedId.value = data.nodes.find(node => node.basis === 'source')?.id ?? data.nodes[0]?.id ?? ''
  } catch {
    error.value = '无法读取探索样例。请检查前端开发服务，或稍后重试。'
  } finally {
    loading.value = false
  }
}

function openQuestion() {
  if (!snapshot.value) {
    void load()
    return
  }

  if (questionDraft.value.trim() !== snapshot.value.question) {
    questionNotice.value = '当前离线演示只包含这个问题，输入内容未提交。'
    return
  }

  questionNotice.value = '已打开当前探索样例。'
  selectedId.value = snapshot.value.nodes.find(node => node.basis === 'source')?.id ?? ''
}

function addLocalQuestion() {
  const text = conversationDraft.value.trim()
  if (!text) return
  localQuestions.value.push(text)
  conversationDraft.value = ''
}

function updateViewportWidth() {
  viewportWidth.value = window.innerWidth
}

onMounted(() => {
  void load()
  window.addEventListener('resize', updateViewportWidth)
})

onBeforeUnmount(() => window.removeEventListener('resize', updateViewportWidth))
</script>

<template>
  <main class="app-shell">
    <header class="topbar">
      <a class="brand" href="#workspace" aria-label="Prism 认知棱镜工作区">
        <span class="brand-icon" aria-hidden="true">
          <svg class="prism-mark" viewBox="0 0 48 48" focusable="false">
            <path d="M24 6 8 35 24 43 40 35Z" />
            <path d="M24 6v37M8 35l16-9 16 9" />
          </svg>
        </span>
        <span>Prism <small>认知棱镜</small></span>
      </a>
      <div class="workspace-context">
        <span class="context-dot"></span>
        <span>探索工作区</span>
        <span class="context-separator">/</span>
        <span>离线样例</span>
      </div>
      <button class="quiet-button" type="button" :disabled="loading" @click="load">重新载入样例</button>
    </header>

    <section v-if="loading" class="state-screen" aria-live="polite">
      <h1>正在载入探索</h1>
      <p>读取问题、观点和来源材料。</p>
    </section>

    <section v-else-if="error" class="state-screen error-screen" role="alert">
      <h1>探索样例暂不可用</h1>
      <p>{{ error }}</p>
      <button class="primary-button" type="button" @click="load">重试载入</button>
    </section>

    <template v-else-if="snapshot">
      <section class="question-bar" aria-label="当前探索问题">
        <div class="question-editor">
          <label for="question">探索问题</label>
          <form class="question-form" @submit.prevent="openQuestion">
            <input id="question" v-model="questionDraft" autocomplete="off" :disabled="loading">
            <button class="primary-button" type="submit">打开样例</button>
          </form>
          <p v-if="questionNotice" class="question-notice" role="status">{{ questionNotice }}</p>
        </div>
        <div class="conditions" aria-label="当前采用的探索条件">
          <span v-for="([label, value]) in Object.entries(snapshot.conditions)" :key="label" class="condition">
            <span>{{ label }}</span>
            <strong>{{ value }}</strong>
          </span>
        </div>
      </section>

      <section id="workspace" class="workspace-grid" aria-label="观点探索工作区">
        <section class="map-panel" aria-labelledby="map-title">
          <header class="panel-heading map-heading">
            <div>
              <h1 id="map-title">认知地图</h1>
            </div>
            <div class="map-count"><strong>{{ snapshot.nodes.length }}</strong><span>个节点</span><i></i><strong>{{ snapshot.edges.length }}</strong><span>条关系</span></div>
          </header>

          <div class="map-legend" aria-label="地图图例">
            <span><i class="legend-mark source-mark"></i>来源观点</span>
            <span><i class="legend-mark inference-mark"></i>AI 推断</span>
            <span><i class="legend-mark question-mark"></i>研究问题</span>
          </div>

          <div class="map-canvas" aria-label="可选择的观点关系图">
            <svg class="relations" viewBox="0 0 800 520" preserveAspectRatio="none" aria-hidden="true">
              <path
                v-for="{ edge, origin, target } in graphEdges"
                :key="edge.id"
                :d="edgePath({ origin, target })"
                :class="['relation-line', `relation-${edge.kind}`, { active: edge.origin === selectedId || edge.target === selectedId }]"
              />
            </svg>

            <button
              v-for="{ node, position } in graphNodes"
              :key="node.id"
              class="map-node"
              :class="[`node-${node.basis}`, { selected: selectedId === node.id, 'needs-review': node.needs_review }]"
              :style="{ left: `${position.x}%`, top: `${position.y}%` }"
              :aria-pressed="selectedId === node.id"
              @click="selectedId = node.id"
            >
              <span class="node-layer"><i></i><i></i><i></i></span>
              <span class="node-content">
                <span class="node-kind">{{ nodeLabels[node.basis] }}<template v-if="node.needs_review"> · 待复查</template></span>
                <span class="node-text">{{ node.text }}</span>
              </span>
            </button>

            <span v-if="!snapshot.nodes.length" class="empty-map">当前探索还没有观点节点。</span>
          </div>
          <footer class="map-caption">
            <span><i class="facet-caption"><b></b><b></b><b></b></i>观点、来源与推断分层呈现</span>
            <span>样例数据 · 非真实检索结果</span>
          </footer>
        </section>

        <aside v-if="selected" class="detail-panel" aria-live="polite">
          <header class="panel-heading detail-heading">
            <div>
              <h2>观点依据</h2>
            </div>
            <span class="node-index">{{ kindLabels[selected.kind] }}</span>
          </header>

          <div class="detail-layer" :class="`detail-${selected.basis}`">
            <span class="detail-type">{{ nodeLabels[selected.basis] }}</span>
            <h3>{{ selected.text }}</h3>
            <p v-if="selected.needs_review" class="review-note"><span></span>当前条件下需要复查</p>
          </div>

          <section class="source-section" aria-labelledby="source-title">
            <div class="source-heading">
              <h3 id="source-title">引用材料</h3>
              <span>{{ sources.length }} 条</span>
            </div>

            <article v-for="source in sources" :key="source.id" class="source-entry">
              <div class="source-meta">
                <span>{{ source.text_scope === 'excerpt' ? '原文摘录' : '来源全文' }}</span>
                <span>{{ source.provider === 'fixture' ? '离线样例' : '知乎' }}</span>
              </div>
              <h4>{{ source.title }}</h4>
              <p class="source-author">{{ source.author || '作者未提供' }}</p>
              <blockquote>{{ source.text }}</blockquote>
              <a v-if="source.url" :href="source.url" target="_blank" rel="noreferrer">查看原文 <span aria-hidden="true">↗</span></a>
              <span v-else class="no-link">样例未提供原文链接</span>
            </article>

            <p v-if="!sources.length" class="no-source">这个节点目前没有引用材料。它可能是研究问题，也可能是待核实的推断。</p>
          </section>

          <div class="evidence-key">
            <span class="key-facets"><i></i><i></i><i></i></span>
            <p><strong>来源概括</strong>来自材料；<strong>AI 推断</strong>仍需依据核验。</p>
          </div>
        </aside>

        <aside v-else class="detail-panel empty-detail">
          <h2>选择一个观点</h2>
          <p>查看它的来源、作者和原文摘录。</p>
        </aside>
      </section>

      <section class="bottom-rail" aria-label="对话与研究任务">
        <div class="conversation-panel">
          <div class="bottom-title">
            <strong>围绕当前观点继续追问</strong>
          </div>
          <div class="conversation-content">
            <div v-if="localQuestions.length" class="local-messages" aria-live="polite">
              <p v-for="(message, index) in localQuestions" :key="`${index}-${message}`">{{ message }}</p>
            </div>
            <form class="conversation-form" @submit.prevent="addLocalQuestion">
              <input v-model="conversationDraft" :aria-label="selected ? `围绕节点“${selected.text}”提问` : '输入探索问题'" placeholder="例如：为什么这个前提需要复查？">
              <button class="send-button" type="submit" :disabled="!conversationDraft.trim()">记录问题</button>
            </form>
            <span class="local-note">问题仅保存在当前页面，尚未发送给研究引擎</span>
          </div>
        </div>

        <aside class="task-panel">
          <div class="bottom-title">
            <strong>研究任务</strong>
            <span class="task-query">{{ snapshot.task?.query ?? '暂无进行中的研究' }}</span>
          </div>
          <div class="task-state">
            <span class="task-indicator" :class="`task-${snapshot.task?.status ?? 'queued'}`"></span>
            <span>{{ snapshot.task ? statusLabels[snapshot.task.status] : '等待研究目标' }}</span>
            <span v-if="snapshot.task" class="task-version">条件 v{{ snapshot.task.condition_version }}</span>
          </div>
        </aside>
      </section>
    </template>
  </main>
</template>

<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=DM+Sans:wght@400;500;600;700&family=Source+Sans+3:wght@400;500;600;700&display=swap');

:root {
  font-family: 'Source Sans 3', 'Microsoft YaHei', sans-serif;
  color: #1d2c28;
  background: #edf1eb;
  font-synthesis: none;
  text-rendering: optimizeLegibility;
  --ground: #edf1eb;
  --surface: #f8faf6;
  --paper: #ffffff;
  --ink: #1d2c28;
  --muted: #63756c;
  --line: #d0d9d2;
  --source: #267666;
  --inference: #cb684e;
  --question: #7f91c4;
  --condition: #ad7840;
}

* { box-sizing: border-box; }
body { margin: 0; min-width: 320px; min-height: 100svh; }
button, input { font: inherit; }
button { color: inherit; }
button:focus-visible, input:focus-visible, a:focus-visible { outline: 3px solid #287d6e; outline-offset: 3px; }
::selection { color: #10231f; background: #b8ded2; }

.app-shell {
  width: min(100%, 1680px);
  min-height: 100svh;
  margin: 0 auto;
  padding: 0 28px 24px;
  display: flex;
  flex-direction: column;
}

.topbar {
  min-height: 64px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid var(--line); /* taste-skill-ignore: one shell boundary for the app workspace */
}

.brand {
  display: inline-flex;
  gap: 11px;
  align-items: center;
  color: var(--ink);
  text-decoration: none;
  font-family: 'DM Sans', sans-serif;
  font-size: 16px;
  font-weight: 700;
}

.brand small { margin-left: 5px; color: #56685f; font-size: 13px; font-weight: 500; }
.prism-mark { width: 40px; height: 34px; flex: none; display: block; overflow: visible; }
.prism-mark path { fill: none; stroke-width: 1.45; stroke-linecap: round; stroke-linejoin: round; }
.prism-back { fill: #1a2622; stroke: #8eaaa0; }
.prism-front { fill: #202c28; stroke: var(--source); }
.prism-edge { fill: none; stroke: #8eaaa0; }
.prism-inner-ray { stroke: #d1ff45; stroke-width: 1.5; }
.prism-ray { stroke-width: 1.8; }
.prism-ray-source { stroke: var(--source); }
.prism-ray-inference { stroke: var(--inference); }
.prism-ray-question { stroke: var(--question); }
.workspace-context { display: flex; align-items: center; gap: 9px; color: #52675d; font-size: 13px; }
.context-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--source); }
.context-separator { color: #9aa79f; }
.quiet-button { padding: 7px 10px; background: transparent; border: 1px solid transparent; border-radius: 4px; color: #53685e; cursor: pointer; }
.quiet-button:hover:not(:disabled) { background: #e2eae2; border-color: #c8d2ca; }
.quiet-button:disabled { opacity: .55; cursor: wait; }

.question-bar { padding: 18px 0 17px; display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; }
.question-editor { flex: 1; min-width: 260px; }
.question-editor > label { display: block; color: #53665c; font-size: 12px; line-height: 1.3; }
.question-form { display: flex; align-items: center; gap: 10px; margin-top: 6px; }
.question-form input { flex: 1; width: auto; min-width: 0; padding: 0; border: 0; background: transparent; color: var(--ink); font-family: 'DM Sans', 'Microsoft YaHei', sans-serif; font-size: 22px; font-weight: 600; }
.question-form input:focus-visible { outline: none; border-bottom: 2px solid var(--source); }
.primary-button { flex: none; padding: 8px 13px; border: 1px solid #1d4b40; border-radius: 4px; background: #1d4b40; color: white; font-size: 13px; cursor: pointer; }
.primary-button:hover { background: #153d34; }
.question-notice { margin: 5px 0 0; color: #9d583d; font-size: 12px; }
.conditions { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
.condition { display: grid; gap: 1px; min-width: 124px; padding: 7px 11px 8px; border: 1px solid #c7d1c9; border-radius: 4px; background: #f5f8f2; }
.condition span { color: #53665c; font-size: 12px; }
.condition strong { color: #354a40; font-size: 13px; font-weight: 600; }

.workspace-grid { flex: 1; min-height: 420px; display: grid; grid-template-columns: minmax(0, 1fr) 318px; gap: 14px; }
.map-panel, .detail-panel { min-width: 0; border: 1px solid var(--line); background: var(--surface); }
.map-panel { min-height: 420px; display: flex; flex-direction: column; }
.panel-heading { display: flex; align-items: center; justify-content: space-between; }
.map-heading { min-height: 68px; padding: 12px 20px 8px; }
.map-heading h1, .detail-heading h2 { margin: 3px 0 0; font-family: 'DM Sans', 'Microsoft YaHei', sans-serif; font-size: 17px; line-height: 1.25; font-weight: 600; }
.map-count { display: flex; align-items: baseline; gap: 5px; color: #53665c; font-size: 12px; }
.map-count strong { color: #30483d; font-family: 'DM Sans', sans-serif; font-size: 14px; font-weight: 600; font-variant-numeric: tabular-nums; }
.map-count i { width: 1px; height: 12px; margin: 0 5px; background: #c6d0c8; }
.map-legend { display: flex; flex-wrap: wrap; gap: 18px; padding: 0 20px 10px; color: #53665c; font-size: 12px; }
.map-legend span { display: inline-flex; align-items: center; gap: 6px; }
.legend-mark { width: 8px; height: 8px; display: inline-block; border: 1px solid currentColor; transform: rotate(45deg); }
.source-mark { color: var(--source); background: #d8eae3; }
.inference-mark { color: var(--inference); background: #f2dfd8; }
.question-mark { color: var(--question); background: #e3e7f2; }

.map-canvas { position: relative; flex: 1; min-height: 330px; margin: 0 8px; overflow: hidden; }
.map-canvas::before, .map-canvas::after { content: ''; position: absolute; pointer-events: none; border: 1px solid #dce5dc; transform: rotate(-10deg); }
.map-canvas::before { width: 48%; height: 60%; left: 25%; top: 20%; border-radius: 48% 44% 52% 40%; }
.map-canvas::after { width: 34%; height: 43%; left: 33%; top: 28%; border-color: #e4eae2; border-radius: 43% 56% 40% 52%; }
.relations { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
.relation-line { stroke: #a9b8ae; stroke-width: 1.5; vector-effect: non-scaling-stroke; transition: stroke .18s ease, stroke-width .18s ease; }
.relation-line.active { stroke: var(--source); stroke-width: 2.5; }
.relation-qualifies.active { stroke: var(--inference); }

.facet-prism { position: absolute; z-index: 1; left: 49%; top: 46%; width: 180px; height: 132px; overflow: visible; transform: translate(-50%, -50%); opacity: .92; pointer-events: none; }
.facet-back, .facet-crystal { stroke-linejoin: round; vector-effect: non-scaling-stroke; }
.facet-back { fill: #18211e; stroke: #71867c; stroke-width: 1.35; }
.facet-depth { fill: none; stroke: #9aa9a0; stroke-width: 1.35; stroke-linecap: round; vector-effect: non-scaling-stroke; }
.facet-crystal { fill: #1c2824; stroke: #aab7ae; stroke-width: 1.6; }
.facet-input, .facet-inner-ray, .facet-ray { fill: none; stroke-linecap: round; vector-effect: non-scaling-stroke; }
.facet-input { stroke: #d1ff45; stroke-width: 1.8; }
.facet-inner-ray { stroke: #e9e8de; stroke-width: 2; }
.facet-ray { stroke-width: 2; }
.facet-ray-source { stroke: var(--source); }
.facet-ray-inference { stroke: var(--inference); }
.facet-ray-question { stroke: var(--question); }

.map-node { position: absolute; z-index: 1; width: min(235px, 34%); min-height: 77px; padding: 12px 13px 13px 15px; transform: translate(-50%, -50%); display: flex; flex-direction: column; align-items: flex-start; text-align: left; border: 1px solid #d4ddd6; border-radius: 4px; background: var(--paper); cursor: pointer; transition: border-color .16s ease, background-color .16s ease, transform .16s ease; }
.map-node:hover { transform: translate(-50%, calc(-50% - 2px)); border-color: #7c9d8e; }
.map-node.selected { z-index: 2; border-color: var(--source); background: #f2f8f3; }
.map-node.needs-review { border-color: #cd9470; }
.node-kind { color: #53665c; font-size: 12px; line-height: 1.35; }
.node-source .node-kind { color: #236a5b; }
.node-inference .node-kind { color: #a75a43; }
.node-question .node-kind { color: #53658f; }
.node-text { margin-top: 5px; color: #26372f; font-size: 14px; line-height: 1.4; font-weight: 600; }
.node-layer { position: absolute; top: 10px; right: 10px; display: flex; gap: 2px; }
.node-layer i { width: 2px; height: 9px; display: block; background: #267666; transform: skewY(-25deg); }
.node-layer i:nth-child(2) { background: #cb684e; }
.node-layer i:nth-child(3) { background: #7f91c4; }
.node-source .node-layer i { background: #267666; }
.node-source .node-layer i:nth-child(2), .node-source .node-layer i:nth-child(3) { opacity: .45; }
.node-inference .node-layer i { opacity: .45; }
.node-inference .node-layer i:nth-child(2) { opacity: 1; }
.node-question .node-layer i { opacity: .4; }
.node-question .node-layer i:nth-child(3) { opacity: 1; }
.empty-map { position: absolute; inset: 0; display: grid; place-items: center; color: var(--muted); font-size: 14px; }
.map-caption { min-height: 35px; padding: 7px 17px; display: flex; justify-content: space-between; gap: 12px; border-top: 1px solid #dae2dc; /* taste-skill-ignore: restrained rule separates map context from canvas in an app screen */ color: #53665c; font-size: 11px; }
.map-caption > span { display: inline-flex; align-items: center; gap: 7px; }
.facet-caption, .key-facets { display: inline-flex; gap: 2px; align-items: center; }
.facet-caption b, .key-facets i { width: 3px; height: 12px; display: block; transform: skewY(-25deg); background: var(--source); }
.facet-caption b:nth-child(2), .key-facets i:nth-child(2) { background: var(--inference); }
.facet-caption b:nth-child(3), .key-facets i:nth-child(3) { background: var(--question); }

.detail-panel { min-height: 420px; padding: 0 18px 15px; display: flex; flex-direction: column; }
.detail-heading { min-height: 68px; border-bottom: 1px solid #dce3dd; /* taste-skill-ignore: separates selected node identity from its supporting source list */ }
.node-index { color: #53675c; font-family: 'DM Sans', sans-serif; font-size: 12px; font-variant-numeric: tabular-nums; }
.detail-layer { position: relative; margin: 17px 0 19px; padding: 13px 13px 13px 15px; border: 1px solid #c8d7ce; border-radius: 3px; background: #f2f7f2; }
.detail-layer::before, .detail-layer::after { content: ''; position: absolute; inset: 3px -4px -4px 3px; z-index: -1; border: 1px solid #d4e0d7; border-radius: inherit; }
.detail-layer::after { inset: 6px -7px -7px 6px; border-color: #e0e6dd; }
.detail-inference { border-color: #e0c8b8; background: #fbf5ef; }
.detail-inference::before { border-color: #ecd7c9; }
.detail-type { display: block; color: #2a7565; font-size: 12px; font-weight: 600; }
.detail-inference .detail-type { color: #a85741; }
.detail-user_input .detail-type { color: #6476a7; }
.detail-layer h3 { margin: 6px 0 0; color: #293b32; font-size: 15px; line-height: 1.5; font-weight: 600; }
.review-note { margin: 9px 0 0; display: flex; align-items: center; gap: 6px; color: #9a623b; font-size: 12px; }
.review-note span { width: 6px; height: 6px; border-radius: 50%; background: #c58a54; }
.source-section { min-height: 0; }
.source-heading { display: flex; justify-content: space-between; align-items: center; }
.source-heading h3 { margin: 0; font-size: 13px; font-weight: 600; }
.source-heading > span { color: #53665c; font-size: 12px; font-variant-numeric: tabular-nums; }
.source-entry { margin-top: 11px; padding-top: 11px; border-top: 1px solid #dce3dd; /* taste-skill-ignore: source entry boundary in an app detail list */ }
.source-meta { display: flex; justify-content: space-between; gap: 8px; color: #53665c; font-size: 12px; }
.source-entry h4 { margin: 8px 0 1px; font-size: 14px; font-weight: 600; }
.source-author { margin: 0; color: #53665c; font-size: 12px; }
.source-entry blockquote { margin: 12px 0; padding: 0 0 0 11px; border-left: 2px solid #7fa99a; color: #3c5146; font-size: 13px; line-height: 1.55; }
.source-entry a { color: #176556; text-underline-offset: 3px; font-size: 12px; font-weight: 600; }
.source-entry a:hover { color: #a64d36; }
.no-link, .no-source { color: #53665c; font-size: 12px; }
.no-source { margin: 12px 0 0; line-height: 1.55; }
.evidence-key { margin-top: auto; padding-top: 13px; display: flex; align-items: flex-start; gap: 9px; border-top: 1px solid #dce3dd; /* taste-skill-ignore: separates citation guidance from source content */ }
.evidence-key p { margin: 0; color: #53665c; font-size: 11px; line-height: 1.5; }
.evidence-key strong { color: #40594c; font-weight: 600; }
.empty-detail { justify-content: center; }
.empty-detail h2 { margin: 8px 0; font-size: 18px; }
.empty-detail p { margin: 0; color: var(--muted); font-size: 13px; }

.bottom-rail { display: grid; grid-template-columns: minmax(0, 1fr) minmax(300px, 360px); gap: 14px; margin-top: 14px; }
.conversation-panel, .task-panel { min-width: 0; padding: 13px 16px; border: 1px solid var(--line); background: #f8faf6; }
.conversation-panel { display: grid; grid-template-columns: minmax(190px, .85fr) minmax(240px, 1.35fr); align-items: center; gap: 18px; }
.bottom-title { min-width: 0; }
.bottom-title strong { display: block; margin-top: 4px; overflow-wrap: anywhere; color: #2e4237; font-size: 13px; line-height: 1.4; font-weight: 600; }
.conversation-content { min-width: 0; }
.conversation-form { display: flex; gap: 8px; }
.conversation-form input { flex: 1; min-width: 0; height: 36px; padding: 0 11px; border: 1px solid #c8d2ca; border-radius: 4px; background: #fff; color: var(--ink); font-size: 13px; }
.conversation-form input::placeholder { color: #76847b; }
.send-button { min-height: 36px; padding: 0 11px; border: 1px solid #adbdb2; border-radius: 4px; background: #eef3ed; color: #3a5145; font-size: 12px; font-weight: 600; cursor: pointer; }
.send-button:hover:not(:disabled) { background: #dfeae1; border-color: #82a194; }
.send-button:disabled { color: #53665c; cursor: not-allowed; }
.local-note { display: block; margin-top: 5px; color: #53665c; font-size: 11px; }
.local-messages { max-height: 54px; margin-bottom: 6px; overflow: auto; }
.local-messages p { margin: 0 0 3px; color: #42564a; font-size: 12px; }
.task-panel { display: flex; flex-direction: column; justify-content: center; }
.task-query { display: block; margin-top: 4px; overflow-wrap: anywhere; color: #465c50; font-size: 13px; line-height: 1.4; }
.task-state { margin-top: 8px; display: flex; align-items: center; gap: 7px; color: #64766c; font-size: 12px; }
.task-indicator { width: 7px; height: 7px; flex: none; border-radius: 50%; background: #7e8b82; }
.task-running { background: #c28742; }
.task-completed { background: #267666; }
.task-failed { background: #b94d3c; }
.task-version { margin-left: auto; color: #53665c; font-size: 12px; font-variant-numeric: tabular-nums; }

.state-screen { width: min(100%, 520px); margin: auto; padding: 64px 20px; }
.state-screen h1 { margin: 10px 0 5px; font-size: 23px; }
.state-screen p { margin: 0 0 18px; color: #62746a; font-size: 14px; }

@media (min-width: 1440px) {
  .app-shell { padding-right: 36px; padding-left: 36px; }
  .workspace-grid { grid-template-columns: minmax(0, 1fr) 344px; gap: 18px; }
  .map-node { width: 248px; padding: 14px 15px 14px 17px; }
  .detail-panel { padding-right: 20px; padding-left: 20px; }
}

@media (max-width: 980px) {
  .app-shell { padding: 0 18px 18px; }
  .question-bar { align-items: flex-start; flex-direction: column; gap: 12px; }
  .conditions { justify-content: flex-start; }
  .workspace-grid { grid-template-columns: minmax(0, 1fr) 285px; gap: 10px; }
  .bottom-rail { grid-template-columns: minmax(0, 1fr) 290px; gap: 10px; }
  .conversation-panel { grid-template-columns: 1fr; gap: 9px; }
}

@media (max-width: 700px) {
  .app-shell { padding: 0 16px 16px; }
  .topbar { min-height: 58px; }
  .workspace-context { display: none; }
  .quiet-button { font-size: 12px; }
  .question-bar { padding: 14px 0 13px; }
  .question-form { align-items: flex-start; flex-direction: column; }
  .question-form input { width: 100%; font-size: 19px; }
  .conditions { width: 100%; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .condition { min-width: 0; }
  .workspace-grid { display: flex; flex-direction: column; }
  .map-panel { min-height: 450px; }
  .detail-panel { min-height: 0; }
  .map-heading { padding-right: 13px; padding-left: 13px; }
  .map-legend { gap: 12px; padding-right: 13px; padding-left: 13px; }
  .map-canvas { min-height: 330px; margin: 0 2px; }
  .map-node { width: min(190px, 40%); min-height: 70px; padding: 10px 9px; }
  .node-text { font-size: 12px; }
  .node-kind { font-size: 11px; }
  .map-caption { padding-right: 9px; padding-left: 9px; font-size: 11px; }
  .bottom-rail { display: flex; flex-direction: column; }
  .conversation-panel { grid-template-columns: 1fr; }
}

@media (max-width: 390px) {
  .map-panel { min-height: 420px; }
  .map-node { width: min(164px, 42%); }
  .node-layer { top: 7px; right: 7px; }
  .node-text { font-size: 11px; }
  .map-count { gap: 3px; font-size: 11px; }
  .map-caption { align-items: flex-start; flex-direction: column; gap: 3px; }
}

@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto !important; }
  *, *::before, *::after { animation-duration: .01ms !important; animation-iteration-count: 1 !important; }
}

/* Signal Field: a high-contrast research instrument for the workspace. */
:root {
  color-scheme: dark;
  color: #e9e8de;
  background: #101313;
  --ground: #101313;
  --surface: #171c1b;
  --paper: #1d2320;
  --ink: #e9e8de;
  --muted: #929b94;
  --line: #303a36;
  --source: #6ed4bc;
  --inference: #ff977c;
  --question: #adadff;
  --condition: #d1ff45;
}

body { background: #101313; }
.app-shell { padding-right: 28px; padding-left: 28px; }
.topbar { border-color: #303a36; }
.brand { color: #e9e8de; }
.brand small, .workspace-context, .quiet-button { color: #929b94; }
.context-dot { background: #d1ff45; }
.quiet-button:hover:not(:disabled) { border-color: #47504a; background: #1d2320; }
.question-bar { padding-top: 23px; padding-bottom: 16px; }
.question-editor > label, .condition span { color: #929b94; }
.question-editor > label { font-family: 'DM Mono', monospace; font-size: 10px; text-transform: uppercase; }
.question-form input { color: #e9e8de; }
.question-form input { font-size: 28px; }
.question-form input:focus-visible { border-color: #d1ff45; }
.primary-button { border-color: #d1ff45; background: #d1ff45; color: #171b13; font-weight: 700; }
.primary-button:hover { border-color: #e0ff83; background: #e0ff83; }
.question-notice { color: #ff977c; }
.condition { min-width: 0; border-color: #303a36; background: #171c1b; }
.condition strong { color: #e9e8de; }
.workspace-grid { grid-template-columns: minmax(0, 1fr) 340px; gap: 12px; }
.map-panel, .detail-panel, .conversation-panel, .task-panel { border-color: #303a36; background: #171c1b; }
.map-panel, .detail-panel { min-height: 0; }
.map-heading { min-height: 57px; padding: 12px 17px 7px; }
.map-heading h1, .detail-heading h2 { color: #e9e8de; font-family: 'DM Sans', 'Microsoft YaHei', sans-serif; font-size: 15px; font-weight: 600; }
.map-count { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.map-count strong { color: #d1ff45; font-family: 'DM Mono', monospace; font-size: 12px; }
.map-count i { background: #47504a; }
.map-legend { gap: 16px; padding-right: 17px; padding-left: 17px; color: #aab2aa; font-size: 11px; }
.source-mark { border-color: #6ed4bc; background: #203b35; }
.inference-mark { border-color: #ff977c; background: #472d27; }
.question-mark { border-color: #adadff; background: #2c2d49; }
.map-canvas { margin-right: 0; margin-left: 0; background-color: #121716; background-image: linear-gradient(#202724 1px, transparent 1px), linear-gradient(90deg, #202724 1px, transparent 1px); background-size: 32px 32px; }
.map-canvas::before, .map-canvas::after { border-color: #303a36; }
.relations { pointer-events: none; }
.relation-line { stroke: #57645c; stroke-dasharray: 4 5; }
.relation-line.active { stroke: #d1ff45; }
.relation-qualifies.active { stroke: #ff977c; }
.facet-prism { opacity: 1; }
.facet-back { fill: #18211e; stroke: #71867c; }
.facet-depth { stroke: #aab7ae; }
.facet-crystal { fill: #1c2824; stroke: #aab7ae; }
.map-node { width: min(235px, 34%); min-height: 79px; padding: 11px 13px; border-color: #47504a; border-radius: 2px; background: #1d2320; }
.map-node:hover { border-color: #8b9b8e; }
.map-node.selected { border-color: #d1ff45; background: #252d20; box-shadow: 3px 3px 0 #d1ff45; }
.map-node.needs-review { border-color: #ff977c; }
.node-kind { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.node-source .node-kind { color: #6ed4bc; }
.node-inference .node-kind { color: #ff977c; }
.node-question .node-kind { color: #adadff; }
.node-text { color: #e9e8de; font-size: 13px; }
.node-layer i { background: #6ed4bc; }
.node-layer i:nth-child(2) { background: #ff977c; }
.node-layer i:nth-child(3) { background: #adadff; }
.empty-map { color: #929b94; }
.map-caption { border-color: #303a36; color: #929b94; font-family: 'DM Mono', monospace; font-size: 9px; }
.detail-panel { padding-right: 17px; padding-left: 17px; }
.detail-heading { min-height: 57px; border-color: #303a36; }
.node-index, .source-heading > span { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-layer { margin-top: 17px; border-color: #405248; border-radius: 2px; background: #1b2924; }
.detail-layer::before { border-color: #304139; }
.detail-layer::after { border-color: #28332e; }
.detail-inference { border-color: #68443a; background: #2b211e; }
.detail-inference::before { border-color: #52372f; }
.detail-type { color: #6ed4bc; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-inference .detail-type { color: #ff977c; }
.detail-user_input .detail-type { color: #adadff; }
.detail-layer h3 { color: #e9e8de; font-size: 14px; }
.review-note { color: #ffb478; }
.review-note span { background: #ff977c; }
.source-heading h3 { color: #e9e8de; }
.source-entry, .evidence-key { border-color: #303a36; }
.source-meta, .source-author, .no-link, .no-source { color: #929b94; }
.source-entry h4 { color: #e9e8de; }
.source-entry blockquote { border-color: #6ed4bc; color: #c8cdc5; }
.source-entry a { color: #d1ff45; }
.source-entry a:hover { color: #ff977c; }
.evidence-key p { color: #929b94; }
.evidence-key strong { color: #e9e8de; }
.conversation-panel, .task-panel { padding: 14px 17px; }
.bottom-title strong { color: #e9e8de; }
.conversation-form input { border-color: #47504a; border-radius: 2px; background: #111614; color: #e9e8de; }
.conversation-form input::placeholder { color: #89938b; }
.send-button { border-color: #56654e; border-radius: 2px; background: #252d20; color: #d1ff45; }
.send-button:hover:not(:disabled) { border-color: #d1ff45; background: #303d25; }
.send-button:disabled { color: #929b94; }
.local-note, .local-messages p { color: #929b94; }
.task-query { color: #c4c8bd; }
.task-state { color: #aab2aa; font-family: 'DM Mono', monospace; font-size: 10px; }
.task-indicator { background: #929b94; }
.task-running { background: #d1ff45; box-shadow: 0 0 10px #d1ff4580; }
.task-completed { background: #6ed4bc; }
.task-failed { background: #ff735e; }
.task-version { color: #929b94; }
.state-screen h1 { color: #e9e8de; }
.state-screen p { color: #929b94; }
button:focus-visible, input:focus-visible, a:focus-visible { outline-color: #d1ff45; }

@media (max-width: 980px) {
  .app-shell { padding-right: 18px; padding-left: 18px; }
  .workspace-grid { grid-template-columns: minmax(0, 1fr) 300px; gap: 10px; }
}

@media (max-width: 700px) {
  .app-shell { padding-right: 16px; padding-left: 16px; }
  .workspace-grid { display: flex; flex-direction: column; }
  .map-panel { min-height: 450px; }
  .detail-panel { min-height: 0; }
  .map-node { width: min(190px, 40%); }
  .question-form input { font-size: 20px; }
}

/* Tree-based workspace canvas. */
:root {
  color-scheme: light;
  color: #17233b;
  background: #f3f5f9;
  --ground: #f3f5f9;
  --surface: #ffffff;
  --paper: #ffffff;
  --ink: #17233b;
  --muted: #66738a;
  --line: #dbe1eb;
  --source: #8faeff;
  --inference: #66d5c0;
  --question: #f2bf68;
  --condition: #c4a0e8;
}

body { color: #17233b; background: #f3f5f9; }
.app-shell { padding: 0 42px 34px; }
.topbar { min-height: 78px; border-color: #dce2eb; }
.brand { gap: 14px; color: #18243b; }
.brand-icon { width: 48px; height: 48px; flex: none; display: grid; place-items: center; border-radius: 14px; background: #142139; }
.prism-mark { width: 38px; height: 38px; overflow: visible; }
.prism-mark path { fill: none; stroke: #83e5d2; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
.brand > span:last-child { font-family: 'DM Sans', 'Microsoft YaHei', sans-serif; font-size: 17px; }
.brand small, .workspace-context, .quiet-button { color: #68768e; }
.context-dot { background: #67d8c1; }
.quiet-button { border-color: #dce2eb; border-radius: 6px; }
.quiet-button:hover:not(:disabled) { border-color: #b6c4da; background: #eaf0f8; }
.question-bar { align-items: center; padding: 22px 0 20px; }
.question-editor > label { color: #6f7d93; font-family: 'DM Mono', monospace; font-size: 10px; }
.question-form input { color: #17233b; font-size: 24px; }
.primary-button { border-color: #1d3153; border-radius: 6px; background: #1d3153; color: #fff; }
.primary-button:hover { border-color: #293f65; background: #293f65; }
.question-notice { color: #a34b4d; }
.conditions { gap: 8px; }
.condition { min-width: 0; border-color: #dce2eb; border-radius: 6px; background: #fff; }
.condition span { color: #6f7d93; }
.condition strong { color: #243650; }

.workspace-grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; min-height: 0; }
.map-panel { min-height: 0; padding: 24px 30px 18px; border: 0; border-radius: 16px; background: #101c34; color: #e6edff; }
.map-heading { min-height: 42px; padding: 0 8px 12px; }
.map-heading h1 { margin: 0; color: #9ab3ff; font-family: 'DM Sans', sans-serif; font-size: 12px; font-weight: 700; }
.map-count { color: #a9b7d4; font-family: 'DM Mono', monospace; font-size: 10px; }
.map-count strong { color: #dce6ff; font-family: 'DM Mono', monospace; font-size: 12px; }
.map-count i { background: #34415a; }
.map-legend { gap: 19px; padding: 0 8px 8px; color: #ced8ef; font-size: 11px; }
.source-mark { border-color: #8faeff; background: #8faeff; }
.inference-mark { border-color: #66d5c0; background: #66d5c0; }
.question-mark { border-color: #f2bf68; background: #f2bf68; }
.map-canvas { min-height: 460px; margin: 0; overflow: hidden; background: transparent; }
.map-canvas::before, .map-canvas::after { display: none; }
.relations { position: absolute; z-index: 0; inset: 0; width: 100%; height: 100%; overflow: visible; pointer-events: none; }
.relation-line { fill: none; stroke: #8495b3; stroke-width: 2; stroke-dasharray: none; stroke-linecap: round; stroke-linejoin: round; opacity: .78; vector-effect: non-scaling-stroke; }
.relation-line.active { stroke: #e0e9ff; stroke-width: 2.8; opacity: 1; }
.relation-qualifies { stroke: #66d5c0; }
.relation-qualifies.active { stroke: #8be6d4; }
.map-node { z-index: 2; width: min(260px, 28%); min-height: 0; padding: 8px 0 8px 14px; transform: translateY(-50%); border: 0; border-radius: 0; background: transparent; color: #e9efff; cursor: pointer; }
.map-node::before { content: ''; position: absolute; top: 50%; left: 0; width: 7px; height: 7px; transform: translate(-50%, -50%); border: 1px solid #101c34; border-radius: 50%; background: #8faeff; }
.map-node.node-user_input { transform: translate(-100%, -50%); padding-right: 12px; padding-left: 0; text-align: left; }
.map-node.node-user_input::before { right: 0; left: auto; transform: translate(50%, -50%); background: #e6edff; }
.map-node:hover, .map-node.selected { border: 0; background: transparent; box-shadow: none; }
.map-node.selected::before { box-shadow: 0 0 0 4px #fff3; }
.map-node.needs-review::before { background: #f2bf68; }
.node-kind { display: block; margin-bottom: 4px; color: #aab9d7; font-family: 'DM Mono', monospace; font-size: 10px; }
.node-source .node-kind { color: #8faeff; }
.node-inference .node-kind { color: #66d5c0; }
.node-user_input .node-kind { color: #dce6ff; }
.node-text { display: block; margin: 0; color: #f0f3fb; font-size: 14px; line-height: 1.4; font-weight: 600; }
.node-layer { display: none; }
.empty-map { color: #aab9d7; }
.map-caption { min-height: 37px; padding: 10px 8px 0; border: 0; color: #afbedc; font-size: 12px; }
.facet-caption b, .key-facets i { background: #8faeff; }
.facet-caption b:nth-child(2), .key-facets i:nth-child(2) { background: #66d5c0; }
.facet-caption b:nth-child(3), .key-facets i:nth-child(3) { background: #c4a0e8; }

.detail-panel { min-height: 0; padding: 0 24px 22px; border: 1px solid #dce2eb; border-radius: 8px; background: #fff; color: #17233b; }
.detail-heading { min-height: 60px; border-color: #e3e7ee; }
.detail-heading h2, .map-heading h1 { color: #9ab3ff; }
.detail-heading h2 { color: #243650; }
.node-index, .source-heading > span { color: #69778d; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-layer { border-color: #d9e4f4; border-radius: 6px; background: #f4f7fc; }
.detail-layer::before, .detail-layer::after { display: none; }
.detail-inference { border-color: #f0debd; background: #fff9ee; }
.detail-type, .detail-inference .detail-type, .detail-user_input .detail-type { color: #536fba; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-layer h3 { color: #18263f; font-size: 16px; }
.review-note { color: #9a6c25; }
.review-note span { background: #d9a33e; }
.source-heading h3, .source-entry h4 { color: #1c2b43; }
.source-entry, .evidence-key { border-color: #e1e6ee; }
.source-meta, .source-author, .no-link, .no-source { color: #65738a; }
.source-entry blockquote { border-color: #67bfae; color: #35465f; }
.source-entry a { color: #385ca9; }
.source-entry a:hover { color: #b34755; }
.evidence-key p { color: #65738a; }
.evidence-key strong { color: #344761; }
.bottom-rail { grid-template-columns: minmax(0, 1fr) minmax(300px, 360px); }
.conversation-panel, .task-panel { border-color: #dce2eb; border-radius: 8px; background: #fff; }
.bottom-title strong { color: #1c2b43; }
.conversation-form input { border-color: #d3dce9; border-radius: 6px; background: #fff; color: #17233b; }
.conversation-form input::placeholder { color: #7a879b; }
.send-button { border-color: #d3dce9; border-radius: 6px; background: #edf2fa; color: #253d67; }
.send-button:hover:not(:disabled) { border-color: #aabbd8; background: #e1eafa; }
.send-button:disabled { color: #77859b; }
.local-note, .local-messages p, .task-query { color: #65738a; }
.task-state { color: #596982; font-family: 'DM Mono', monospace; font-size: 10px; }
.task-indicator { background: #8591a2; }
.task-running { background: #66c8b3; box-shadow: 0 0 7px #66c8b355; }
.task-completed { background: #51aa92; }
.task-failed { background: #c94e5c; }
.task-version { color: #748198; }
.state-screen h1 { color: #17233b; }
.state-screen p { color: #66738a; }
button:focus-visible, input:focus-visible, a:focus-visible { outline-color: #8faeff; }

@media (max-width: 980px) {
  .app-shell { padding-right: 22px; padding-left: 22px; }
  .workspace-grid { grid-template-columns: minmax(0, 1fr); }
  .bottom-rail { grid-template-columns: minmax(0, 1fr) 300px; }
}

@media (max-width: 700px) {
  .app-shell { padding-right: 14px; padding-left: 14px; }
  .topbar { min-height: 68px; }
  .brand-icon { width: 42px; height: 42px; border-radius: 12px; }
  .prism-mark { width: 34px; height: 34px; }
  .workspace-context { display: none; }
  .question-bar { align-items: flex-start; }
  .question-form { align-items: flex-start; flex-direction: column; }
  .question-form input { width: 100%; min-width: 0; font-size: 19px; }
  .conditions { width: 100%; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .condition { min-width: 0; }
  .map-panel { padding: 19px 14px 13px; border-radius: 12px; }
  .map-heading { padding-right: 3px; padding-left: 3px; }
  .map-legend { gap: 12px; padding-right: 3px; padding-left: 3px; }
  .map-canvas { min-height: 390px; }
  .map-node { width: min(210px, 29%); padding-left: 10px; }
  .map-node.node-user_input { width: min(210px, 29%); }
  .node-text { font-size: 12px; }
  .node-kind { font-size: 9px; }
  .map-caption { align-items: flex-start; flex-direction: column; gap: 5px; padding-right: 3px; padding-left: 3px; }
  .detail-panel { padding-right: 16px; padding-left: 16px; }
  .bottom-rail { display: flex; flex-direction: column; }
  .conversation-panel { grid-template-columns: 1fr; gap: 9px; }
}

/* Restore the Signal Field workspace while keeping the revised brand icon. */
:root {
  color-scheme: dark;
  color: #e9e8de;
  background: #101313;
  --ground: #101313;
  --surface: #171c1b;
  --paper: #1d2320;
  --ink: #e9e8de;
  --muted: #929b94;
  --line: #303a36;
  --source: #6ed4bc;
  --inference: #ff977c;
  --question: #adadff;
}

body { color: #e9e8de; background: #101313; }
.app-shell { padding: 0 28px 24px; }
.topbar { min-height: 64px; border-color: #303a36; }
.brand { gap: 11px; color: #e9e8de; }
.brand-icon { width: 48px; height: 48px; flex: none; display: grid; place-items: center; border: 1px solid #35454c; border-radius: 12px; background: #142139; }
.prism-mark { width: 38px; height: 38px; overflow: visible; }
.prism-mark path { fill: none; stroke: #83e5d2; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
.brand small, .workspace-context, .quiet-button { color: #929b94; }
.context-dot { background: #d1ff45; }
.quiet-button { border-color: transparent; border-radius: 4px; }
.quiet-button:hover:not(:disabled) { border-color: #47504a; background: #1d2320; }
.question-bar { align-items: flex-end; padding: 20px 0 17px; }
.question-editor > label { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.question-form input { color: #e9e8de; font-size: 25px; }
.question-form input:focus-visible { border-color: #d1ff45; }
.primary-button { border-color: #d1ff45; border-radius: 4px; background: #d1ff45; color: #171b13; font-weight: 700; }
.primary-button:hover { border-color: #e0ff83; background: #e0ff83; }
.condition { border-color: #303a36; border-radius: 4px; background: #171c1b; }
.condition span { color: #929b94; }
.condition strong { color: #e9e8de; }
.workspace-grid { grid-template-columns: minmax(0, 1fr) 340px; gap: 12px; }
.map-panel, .detail-panel, .conversation-panel, .task-panel { border: 1px solid #303a36; border-radius: 0; background: #171c1b; color: #e9e8de; }
.map-panel, .detail-panel { min-height: 420px; }
.map-panel { padding: 0; }
.map-heading { min-height: 57px; padding: 12px 17px 7px; }
.map-heading h1, .detail-heading h2 { color: #e9e8de; font-family: 'DM Sans', 'Microsoft YaHei', sans-serif; font-size: 15px; font-weight: 600; }
.map-count { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.map-count strong { color: #d1ff45; font-family: 'DM Mono', monospace; font-size: 12px; }
.map-count i { background: #47504a; }
.map-legend { gap: 16px; padding: 0 17px 10px; color: #aab2aa; font-size: 11px; }
.source-mark { border-color: #6ed4bc; background: #203b35; }
.inference-mark { border-color: #ff977c; background: #472d27; }
.question-mark { border-color: #adadff; background: #2c2d49; }
.map-canvas { min-height: 390px; margin: 0 8px; background-color: #121716; background-image: linear-gradient(#202724 1px, transparent 1px), linear-gradient(90deg, #202724 1px, transparent 1px); background-size: 32px 32px; }
.map-canvas::before, .map-canvas::after { display: none; }
.relations { z-index: 0; }
.relation-line { stroke: #57645c; stroke-width: 1.5; stroke-dasharray: 4 5; opacity: .9; }
.relation-line.active { stroke: #d1ff45; stroke-width: 2.4; opacity: 1; }
.relation-qualifies.active { stroke: #ff977c; }
.map-node { z-index: 2; width: min(235px, 34%); min-height: 76px; padding: 11px 13px; transform: translate(-50%, -50%); border: 1px solid #47504a; border-radius: 2px; background: #1d2320; color: #e9e8de; text-align: left; transition: border-color 150ms ease, background-color 150ms ease; }
.map-node:hover { transform: translate(-50%, -50%); border-color: #8b9b8e; }
.map-node.node-user_input:hover { transform: translate(-100%, -50%); }
.map-node.selected { border-color: #d1ff45; background: #252d20; box-shadow: 3px 3px 0 #d1ff45; }
.map-node.needs-review { border-color: #ff977c; }
.node-kind { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.node-source .node-kind { color: #6ed4bc; }
.node-inference .node-kind { color: #ff977c; }
.node-user_input .node-kind { color: #adadff; }
.node-text { color: #e9e8de; font-size: 13px; }
.node-content { display: block; transform-origin: center center; transition: transform 150ms ease; }
.map-node.node-user_input .node-content { transform-origin: right center; }
@media (hover: hover) and (pointer: fine) {
  .map-node:hover .node-content { transform: translateY(-3px) scale(1.025); }
}
.node-layer { display: flex; }
.node-layer i { background: #6ed4bc; }
.node-layer i:nth-child(2) { background: #ff977c; }
.node-layer i:nth-child(3) { background: #adadff; }
.map-caption { min-height: 36px; padding: 8px 17px; border: 0; color: #929b94; font-family: 'DM Mono', monospace; font-size: 9px; }
.detail-panel { padding-right: 17px; padding-left: 17px; }
.detail-heading { min-height: 57px; border-color: #303a36; }
.node-index, .source-heading > span { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-layer { border-color: #405248; border-radius: 2px; background: #1b2924; }
.detail-layer::before, .detail-layer::after { display: none; }
.detail-inference { border-color: #68443a; background: #2b211e; }
.detail-type { color: #6ed4bc; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-inference .detail-type { color: #ff977c; }
.detail-user_input .detail-type { color: #adadff; }
.detail-layer h3 { color: #e9e8de; font-size: 14px; }
.review-note { color: #ffb478; }
.review-note span { background: #ff977c; }
.source-heading h3, .source-entry h4 { color: #e9e8de; }
.source-entry, .evidence-key { border-color: #303a36; }
.source-meta, .source-author, .no-link, .no-source { color: #929b94; }
.source-entry blockquote { border-color: #6ed4bc; color: #c8cdc5; }
.source-entry a { color: #d1ff45; }
.source-entry a:hover { color: #ff977c; }
.evidence-key p { color: #929b94; }
.evidence-key strong { color: #e9e8de; }
.conversation-panel, .task-panel { padding: 14px 17px; }
.bottom-title strong { color: #e9e8de; }
.conversation-form input { border-color: #47504a; border-radius: 2px; background: #111614; color: #e9e8de; }
.conversation-form input::placeholder { color: #89938b; }
.send-button { border-color: #56654e; border-radius: 2px; background: #252d20; color: #d1ff45; }
.send-button:hover:not(:disabled) { border-color: #d1ff45; background: #303d25; }
.send-button:disabled, .local-note, .local-messages p, .task-query { color: #929b94; }
.task-state { color: #aab2aa; font-family: 'DM Mono', monospace; font-size: 10px; }
.task-indicator { background: #929b94; }
.task-running { background: #d1ff45; }
.task-completed { background: #6ed4bc; }
.task-failed { background: #ff735e; }
.task-version { color: #929b94; }
button:focus-visible, input:focus-visible, a:focus-visible { outline-color: #d1ff45; }

@media (prefers-reduced-motion: reduce) {
  .map-node { transition: border-color 120ms ease, background-color 120ms ease; }
  .map-node .node-content { transition: none; }
  .map-node:hover .node-content { transform: none; }
}

@media (max-width: 980px) {
  .app-shell { padding-right: 18px; padding-left: 18px; }
  .workspace-grid { grid-template-columns: minmax(0, 1fr) 300px; }
}

@media (max-width: 700px) {
  .app-shell { padding-right: 16px; padding-left: 16px; }
  .workspace-grid { display: flex; flex-direction: column; }
  .map-panel { min-height: 450px; }
  .detail-panel { min-height: 0; }
  .map-node { width: min(190px, 40%); min-height: 70px; padding: 10px 9px; }
  .node-text { font-size: 12px; }
  .node-kind { font-size: 9px; }
  .question-form input { font-size: 20px; }
}
</style>

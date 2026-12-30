<script setup lang="ts">
/** 基于 Bangumi 标签计算六维类型倾向；无 Bangumi 数据或无可映射标签时不绘制假数据（#20）。 */
const props = defineProps<{
  tags: string[]
  metadataSource?: string | null
}>()

interface Dimension {
  label: string
  keywords: string[]
}

const DIMENSIONS: Dimension[] = [
  {
    label: '战斗',
    keywords: ['热血', '战斗', '格斗', '动作', '武侠', '忍', '机战', '冒险', '运动', '竞技', '战争', '超能力', '异能', '剑戟', '王道', '拳击', '少年'],
  },
  {
    label: '恋爱感情',
    keywords: ['恋爱', '爱情', '百合', '耽美', 'bl', 'gl', '后宫', '纯爱', '校园恋爱', '甜', '青梅', '婚姻', '暗恋', '虐恋', '情感', '胃痛', '乙女', '少女'],
  },
  {
    label: '悬疑推理',
    keywords: ['悬疑', '推理', '侦探', '惊悚', '恐怖', '犯罪', '黑暗', '致郁', '智斗', '心理', '猎奇', '生存', '谋杀', '密室', '黑道', '复仇', '罪案'],
  },
  {
    label: '日常治愈',
    keywords: ['日常', '治愈', '温馨', '慢生活', '校园', '美食', '萌', '家庭', '亲情', '友情', '音乐', '社团', '乡下', '芳文', '温暖', '生活', '成长'],
  },
  {
    label: '搞笑',
    keywords: ['搞笑', '喜剧', '沙雕', '吐槽', '恶搞', '幽默', '颜艺', '无厘头', '荒诞', '欢乐', '四格', '轻松', '玩梗', '段子'],
  },
  {
    label: '奇幻世界观',
    keywords: ['奇幻', '异世界', '科幻', '魔幻', '魔法', '赛博', '末世', '废土', '灵异', '妖怪', '神话', '架空', '穿越', '龙', '时空', '蒸汽', '克苏鲁', '超自然', '西幻', '转生'],
  },
]

const rawScores = computed(() => {
  const tags = (props.tags || []).map(t => t.toLowerCase())
  return DIMENSIONS.map(dim => {
    let hits = 0
    for (const tag of tags) {
      if (dim.keywords.some(k => tag.includes(k))) hits += 1
    }
    return { label: dim.label, hits }
  })
})

const totalHits = computed(() => rawScores.value.reduce((sum, d) => sum + d.hits, 0))
const isBangumi = computed(() => (props.metadataSource || '').toLowerCase() === 'bangumi')
const hasData = computed(() => isBangumi.value && totalHits.value > 0)

const normalized = computed(() => {
  const maxHits = Math.max(1, ...rawScores.value.map(d => d.hits))
  return rawScores.value.map(d => ({
    label: d.label,
    hits: d.hits,
    ratio: d.hits === 0 ? 0.06 : Math.min(1, 0.25 + (d.hits / maxHits) * 0.75),
    score: Math.round((d.hits / maxHits) * 100),
  }))
})

const CX = 150
const CY = 132
const R = 82

function point(index: number, scale: number): [number, number] {
  const angle = -Math.PI / 2 + (index * Math.PI * 2) / 6
  return [CX + Math.cos(angle) * R * scale, CY + Math.sin(angle) * R * scale]
}

function polygonPoints(scale: number | number[]): string {
  return DIMENSIONS.map((_, i) => {
    const s = Array.isArray(scale) ? scale[i] : scale
    const [x, y] = point(i, s)
    return `${x.toFixed(1)},${y.toFixed(1)}`
  }).join(' ')
}

const dataPoints = computed(() => polygonPoints(normalized.value.map(d => d.ratio)))
const vertices = computed(() =>
  normalized.value.map((d, i) => {
    const [x, y] = point(i, d.ratio)
    const [lx, ly] = point(i, 1.28)
    return { ...d, x, y, lx, ly }
  }),
)
</script>

<template>
  <section class="radar-panel" aria-label="类型六维图">
    <div class="radar-head">
      <h3>类型倾向六维图</h3>
      <span v-if="hasData" class="radar-source">来源：Bangumi 标签</span>
    </div>

    <div v-if="hasData" class="radar-body">
      <svg viewBox="0 0 300 264" class="radar-svg" role="img" aria-label="六维类型雷达图">
        <defs>
          <pattern id="mp-radar-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
            <line x1="0" y1="0" x2="0" y2="6" stroke="currentColor" stroke-width="1.6" stroke-opacity="0.42" />
          </pattern>
        </defs>
        <polygon v-for="step in [0.33, 0.66, 1]" :key="step" :points="polygonPoints(step)" class="radar-grid" />
        <line
          v-for="(_, i) in DIMENSIONS"
          :key="`axis-${i}`"
          :x1="CX"
          :y1="CY"
          :x2="point(i, 1)[0]"
          :y2="point(i, 1)[1]"
          class="radar-axis"
        />
        <polygon :points="dataPoints" fill="url(#mp-radar-hatch)" class="radar-shape" />
        <circle v-for="v in vertices" :key="`dot-${v.label}`" :cx="v.x" :cy="v.y" r="3.2" class="radar-dot" />
        <text
          v-for="v in vertices"
          :key="`lbl-${v.label}`"
          :x="v.lx"
          :y="v.ly"
          text-anchor="middle"
          dominant-baseline="middle"
          class="radar-label"
        >
          {{ v.label }}
        </text>
      </svg>

      <div class="radar-scores">
        <div v-for="d in normalized" :key="d.label" class="radar-score-row">
          <span class="radar-score-name">{{ d.label }}</span>
          <div class="radar-score-track">
            <span class="radar-score-fill" :style="{ width: `${d.score}%` }" />
          </div>
          <b class="num radar-score-val">{{ d.hits }}</b>
        </div>
      </div>
    </div>

    <div v-else class="radar-empty">
      {{ isBangumi ? '当前 Bangumi 标签不足以生成六维倾向' : '未关联 Bangumi 元数据，刮削后将按标签生成六维倾向' }}
    </div>
  </section>
</template>

<style scoped>
.radar-panel {
  border-top: 1px solid var(--mp-ink-soft);
  padding: 16px 0;
  margin-bottom: 12px;
}
.radar-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 8px;
  margin-bottom: 12px;
  border-bottom: 4px solid transparent;
  background-image: var(--mp-tone-line);
  background-repeat: repeat-x;
  background-position: bottom;
  background-size: 8px 4px;
}
.radar-head h3 {
  font-size: 1rem;
  font-weight: 800;
  margin: 0;
}
.radar-source {
  font-size: 0.74rem;
  color: var(--mp-muted-fg);
}
.radar-body {
  display: grid;
  grid-template-columns: minmax(220px, 300px) minmax(0, 1fr);
  align-items: center;
  gap: 20px;
}
.radar-svg {
  width: 100%;
  max-width: 300px;
  height: auto;
  color: var(--mp-ink, #111);
  margin-inline: auto;
}
.radar-grid {
  fill: none;
  stroke: var(--mp-ink-soft);
  stroke-width: 1;
}
.radar-axis {
  stroke: var(--mp-ink-soft);
  stroke-width: 1;
  stroke-dasharray: 2 2;
}
.radar-shape {
  stroke: var(--mp-ink, #111);
  stroke-width: 2;
}
.radar-dot {
  fill: var(--mp-ink, #111);
}
.radar-label {
  fill: var(--mp-ink, #111);
  font-size: 11.5px;
  font-weight: 700;
}
.radar-scores {
  display: grid;
  gap: 10px;
}
.radar-score-row {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr) 26px;
  align-items: center;
  gap: 10px;
  font-size: 0.82rem;
}
.radar-score-name {
  font-weight: 700;
}
.radar-score-track {
  height: 8px;
  border: 1px solid var(--mp-ink, #111);
  background: var(--mp-paper, #fff);
  overflow: hidden;
}
.radar-score-fill {
  display: block;
  height: 100%;
  background: var(--mp-hatch-bar);
}
.radar-score-val {
  text-align: end;
}
.radar-empty {
  font-size: 0.85rem;
  color: var(--mp-muted-fg);
  padding: 16px;
  border: 1px dashed var(--mp-ink-soft);
  background-image: var(--mp-tone-soft);
}
@media (max-width: 640px) {
  .radar-body {
    grid-template-columns: 100%;
  }
}
</style>

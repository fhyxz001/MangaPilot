<script setup lang="ts">
/** 基于 Bangumi 标签计算六维类型倾向；支持右上角紧凑模式（#23），无数据时不画假数据（#20）。 */
const props = withDefaults(
  defineProps<{
    tags: string[]
    metadataSource?: string | null
    compact?: boolean
  }>(),
  { compact: false },
)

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
    label: '恋爱',
    keywords: ['恋爱', '爱情', '百合', '耽美', 'bl', 'gl', '后宫', '纯爱', '校园恋爱', '甜', '青梅', '婚姻', '暗恋', '虐恋', '情感', '胃痛', '乙女', '少女'],
  },
  {
    label: '悬疑',
    keywords: ['悬疑', '推理', '侦探', '惊悚', '恐怖', '犯罪', '黑暗', '致郁', '智斗', '心理', '猎奇', '生存', '谋杀', '密室', '黑道', '复仇', '罪案'],
  },
  {
    label: '日常',
    keywords: ['日常', '治愈', '温馨', '慢生活', '校园', '美食', '萌', '家庭', '亲情', '友情', '音乐', '社团', '乡下', '芳文', '温暖', '生活', '成长'],
  },
  {
    label: '搞笑',
    keywords: ['搞笑', '喜剧', '沙雕', '吐槽', '恶搞', '幽默', '颜艺', '无厘头', '荒诞', '欢乐', '四格', '轻松', '玩梗', '段子'],
  },
  {
    label: '奇幻',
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

const CX = 120
const CY = 104
const R = 66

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
  <section class="radar-panel" :class="{ 'radar-panel--compact': compact }" aria-label="类型六维图">
    <div class="radar-head">
      <h3>类型倾向</h3>
      <span v-if="hasData" class="radar-source">Bangumi</span>
    </div>

    <svg v-if="hasData" viewBox="0 0 240 208" class="radar-svg" role="img" aria-label="六维类型雷达图">
      <defs>
        <pattern id="mp-radar-hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
          <line x1="0" y1="0" x2="0" y2="5" stroke="currentColor" stroke-width="1.5" stroke-opacity="0.45" />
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
      <circle v-for="v in vertices" :key="`dot-${v.label}`" :cx="v.x" :cy="v.y" r="3" class="radar-dot" />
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

    <div v-else class="radar-empty">
      {{ isBangumi ? '标签不足' : '刮削 Bangumi 后生成' }}
    </div>
  </section>
</template>

<style scoped>
.radar-panel {
  border: 1.5px solid var(--mp-ink, #111);
  background: var(--mp-paper, #fff);
  padding: 10px 12px;
  min-width: 0;
}
.radar-panel--compact {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  max-width: 240px;
  margin-inline-start: auto;
  box-shadow: 3px 3px 0 var(--mp-ink, #111);
}
.radar-head {
  width: 100%;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px;
  padding-bottom: 5px;
  margin-bottom: 4px;
  border-bottom: 1.5px solid var(--mp-ink, #111);
}
.radar-head h3 {
  font-size: var(--mp-text-caption);
  font-weight: 900;
  margin: 0;
  letter-spacing: 0.04em;
}
.radar-source {
  font-size: var(--mp-text-micro);
  color: var(--mp-muted-fg);
}
.radar-svg {
  display: block;
  width: 100%;
  max-width: 205px;
  height: auto;
  color: var(--mp-ink, #111);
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
  font-size: var(--mp-text-caption);
  font-weight: 800;
}
.radar-empty {
  display: grid;
  place-items: center;
  width: 100%;
  min-height: 112px;
  font-size: var(--mp-text-caption);
  text-align: center;
  color: var(--mp-muted-fg);
  padding: 10px;
  background-image: var(--mp-tone-soft);
  border: 1px dashed var(--mp-ink-soft);
}
@media (max-width: 960px) {
  .radar-panel--compact {
    max-width: 240px;
    margin-inline: auto;
  }
}
</style>

import type { BayConfig, ShelfBookData } from './types'

export const LEFT_BAY_LABELS: [string, string, string, string] = ['恋爱日常', '绅士向', '心理悬疑', '奇幻异世界']

export const DEFAULT_BAY_RULES: [string, string, string, string] = [
  '恋爱, 爱情, 纯爱, 日常, 校园, 百合, 青春, 治愈, 甜, 喜剧, 搞笑, 美食, 家庭, ラブコメ, 恋愛, 日常系, romance, slice of life, school, yuri, comedy, wholesome, romcom',
  '绅士, 福利, 卖肉, 色气, 肉番, 后宫, 成人, 工口, 官能, 诱惑, 性感, エロ, ハーレム, r18, 18x, nsfw, ecchi, adult, hentai, lewd, erotic, harem, fetish, mature',
  '心理, 悬疑, 推理, 惊悚, 恐怖, 黑暗, 致郁, 智斗, 犯罪, 侦探, 猎奇, 生存, 诡异, 郁, ミステリー, サスペンス, ホラー, psychological, mystery, thriller, horror, suspense, crime, detective, dark, survival, gore, tragedy',
  '奇幻, 异世界, 转生, 穿越, 魔法, 冒险, 魔物, 勇者, 魔王, 地下城, 精灵, 剑与魔法, ファンタジー, 異世界, 転生, fantasy, isekai, magic, adventure, dungeon, demon, elf, reincarnation, supernatural',
]

export const DEFAULT_BAY_CONFIG: BayConfig = {
  labels: [...LEFT_BAY_LABELS],
  rules: [...DEFAULT_BAY_RULES],
  defaultBay: 0,
}

function clampBay(bay: number): 0 | 1 | 2 | 3 {
  if (!Number.isFinite(bay)) return 0
  return Math.min(3, Math.max(0, Math.trunc(bay))) as 0 | 1 | 2 | 3
}

/** 将 4 组逗号分隔规则字符串解析为小写关键词列表。 */
export function parseBayRules(rules?: readonly string[]): readonly (readonly string[])[] {
  const source = rules && rules.length > 0 ? rules : DEFAULT_BAY_RULES
  return [0, 1, 2, 3].map(index =>
    (source[index] ?? '')
      .split(/[,，;；\n]+/)
      .map(item => item.trim().toLowerCase())
      .filter(Boolean),
  )
}

/** 优先尊重后端返回的 bayIndex；否则按标签权重 3、标题/副标题/简介权重 1 分类，零分回落至 defaultBay。 */
export function classifyLeftBay(book: ShelfBookData, rules?: readonly string[], defaultBay = 0): number {
  if (
    typeof book.bayIndex === 'number' &&
    Number.isInteger(book.bayIndex) &&
    book.bayIndex >= 0 &&
    book.bayIndex <= 3
  ) {
    return book.bayIndex
  }
  const parsedRules = parseBayRules(rules)
  const tagsText = (book.tags ?? []).join(' ').toLowerCase()
  const metaText = [book.title, book.subtitle, book.summary].filter(Boolean).join(' ').toLowerCase()
  let bestIdx = -1
  let bestScore = 0
  parsedRules.forEach((keywords, idx) => {
    let score = 0
    for (const kw of keywords) {
      if (tagsText.includes(kw)) score += 3
      else if (metaText.includes(kw)) score += 1
    }
    if (score > bestScore) {
      bestScore = score
      bestIdx = idx
    }
  })
  return bestIdx >= 0 ? bestIdx : clampBay(defaultBay)
}

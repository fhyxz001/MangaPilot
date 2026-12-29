import type { CoverArtKind, ShelfBookData } from './types'

const FRONT_W = 600
const FRONT_H = 860
const SPINE_W = 128
const SPINE_H = 860
const BACK_W = 600
const BACK_H = 860

export const SHOWCASE_MANGA_BOOKS: ShelfBookData[] = [
  {
    id: 'showcase-01',
    isShowcase: true,
    title: '星蚀纪元',
    subtitle: '星蝕のクロニクル',
    volumeLabel: 'VOL.07',
    volumeNumber: '07',
    author: '黑崎 凛',
    publisher: 'ASTRA PRESS',
    year: 2025,
    rating: 9.4,
    status: 'ongoing',
    itemCountLabel: '连载至第 07 卷',
    tags: ['科幻史诗', '宇宙', '群像', '悬疑'],
    summary: '当第七颗恒星被人工日冕吞噬，流亡在轨环带上的观测者必须在十二小时内改写引力航图。',
    obiTagline: '第 14 届星云漫画奖大赏提名 · 累计突破 180 万册',
    accent: '#f59e0b',
    secondaryAccent: '#fde68a',
    bgPrimary: '#080b14',
    bgSecondary: '#2d1c0c',
    artKind: 'eclipse',
    sampleChapters: ['第 25 话 零度日冕', '第 26 话 寂静航标', '第 27 话 越过星环', '第 28 话 黑昼宣言'],
  },
  {
    id: 'showcase-02',
    isShowcase: true,
    title: '绯红残影',
    subtitle: '緋色の残響',
    volumeLabel: 'VOL.12',
    volumeNumber: '12',
    author: '神谷 凪',
    publisher: 'AKANE COMICS',
    year: 2024,
    rating: 9.1,
    status: 'completed',
    itemCountLabel: '全 12 卷完结',
    tags: ['奇幻', '和风', '刀剑', '燃系'],
    summary: '血月升起之时，被遗忘在山雾里的绯色鸟居再次开启，斩断因果的少年踏上终幕之战。',
    obiTagline: '堂堂完结！最终卷附 32P 彩页设定集',
    accent: '#ef4444',
    secondaryAccent: '#fca5a5',
    bgPrimary: '#14080c',
    bgSecondary: '#47121b',
    artKind: 'torii',
    sampleChapters: ['第 51 话 雾尽鸟居', '第 52 话 残锋余温', '第 53 话 红月落幕', '最终话 黎明回响'],
  },
  {
    id: 'showcase-03',
    isShowcase: true,
    title: '赛博夜雨',
    subtitle: 'ネオン・レイン 2099',
    volumeLabel: 'VOL.04',
    volumeNumber: '04',
    author: '九条 拓真',
    publisher: 'NOIR LAB',
    year: 2026,
    rating: 9.3,
    status: 'ongoing',
    itemCountLabel: '连载至第 04 卷',
    tags: ['赛博朋克', '侦探', '都市', '霓虹'],
    summary: '永不停雨的新九龙上空，记忆走私贩与失控仿生人共谋一场关于真实黄昏的逆向追缉。',
    obiTagline: '全网热议近未来硬核科幻 · 动画化企划进行中',
    accent: '#22d3ee',
    secondaryAccent: '#f472b6',
    bgPrimary: '#060f1e',
    bgSecondary: '#20103a',
    artKind: 'cyber',
    sampleChapters: ['第 13 话 雨幕代码', '第 14 话 霓虹折射', '第 15 话 幽灵楼层', '第 16 话 午夜回放'],
  },
  {
    id: 'showcase-04',
    isShowcase: true,
    title: '深渊航路',
    subtitle: '蒼海のレヴィアタン',
    volumeLabel: 'VOL.09',
    volumeNumber: '09',
    author: '藤崎 辽',
    publisher: 'MARINE EDITION',
    year: 2023,
    rating: 8.9,
    status: 'ongoing',
    itemCountLabel: '连载至第 09 卷',
    tags: ['航海冒险', '海洋', '治愈', '幻想'],
    summary: '绘制失落海图的少女驶入永夜巨浪带，在荧光礁石与旧灯塔之间追寻父亲留下的最后一页。',
    obiTagline: '浮世绘风格浪潮构图 · 收藏级哑光特装版',
    accent: '#3b82f6',
    secondaryAccent: '#bae6fd',
    bgPrimary: '#071429',
    bgSecondary: '#113a63',
    artKind: 'wave',
    sampleChapters: ['第 33 话 苍蓝潮眼', '第 34 话 漂流信笺', '第 35 话 鲸落灯塔', '第 36 话 深海星图'],
  },
  {
    id: 'showcase-05',
    isShowcase: true,
    title: '翠影森林',
    subtitle: '翡翠の守り人',
    volumeLabel: 'VOL.03',
    volumeNumber: '03',
    author: '森川 柚',
    publisher: 'VERDANT',
    year: 2025,
    rating: 9.0,
    status: 'ongoing',
    itemCountLabel: '连载至第 03 卷',
    tags: ['自然', '奇谭', '治愈', '画集感'],
    summary: '每逢初夏，山谷深处的古树会吐出微光孢子。守林人聆听风穿过针叶的声音，修补破碎的边界。',
    obiTagline: '年度最治愈自然系画风 · 首刷赠送透明书签',
    accent: '#10b981',
    secondaryAccent: '#a7f3d0',
    bgPrimary: '#061914',
    bgSecondary: '#144434',
    artKind: 'forest',
    sampleChapters: ['第 09 话 苔原低语', '第 10 话 翡翠晨光', '第 11 话 雾中鹿影', '第 12 话 萤火归途'],
  },
  {
    id: 'showcase-06',
    isShowcase: true,
    title: '白昼幻花',
    subtitle: '白昼夢の花園',
    volumeLabel: 'VOL.05',
    volumeNumber: '05',
    author: '绫濑 诗音',
    publisher: 'ROSE ARCHIVE',
    year: 2024,
    rating: 8.8,
    status: 'completed',
    itemCountLabel: '全 05 卷完结',
    tags: ['青春', '浪漫', '文艺', '日常'],
    summary: '在四季不败的玻璃温室里，两位素不相识的插画师借由褪色信封交换着彼此未曾说出的季节。',
    obiTagline: '玫瑰金烫印装帧 · 全彩拉页收录',
    accent: '#f472b6',
    secondaryAccent: '#fce7f3',
    bgPrimary: '#24111c',
    bgSecondary: '#58223d',
    artKind: 'sakura',
    sampleChapters: ['第 17 话 春分邮戳', '第 18 话 樱落窗台', '第 19 话 半夏花影', '最终话 白昼终章'],
  },
  {
    id: 'showcase-07',
    isShowcase: true,
    title: '机甲零式',
    subtitle: '零式・ヴァルキリー',
    volumeLabel: 'VOL.08',
    volumeNumber: '08',
    author: '武藤 刚志',
    publisher: 'IRON WORKS',
    year: 2025,
    rating: 9.2,
    status: 'ongoing',
    itemCountLabel: '连载至第 08 卷',
    tags: ['机甲', '热血', '战术', '工业风'],
    summary: '重力失效的赤道轨道防线上，退役试作机零式重启神经接驳，直面突破音障的轨道舰群。',
    obiTagline: '重工业机械设定大作 · 累计销量破 240 万',
    accent: '#f97316',
    secondaryAccent: '#fed7aa',
    bgPrimary: '#14100d',
    bgSecondary: '#47220d',
    artKind: 'mecha',
    sampleChapters: ['第 29 话 熔炉点火', '第 30 话 超音突入', '第 31 话 零式觉醒', '第 32 话 赤道防线'],
  },
  {
    id: 'showcase-08',
    isShowcase: true,
    title: '紫晶咏叹',
    subtitle: '紫水晶のレクイエム',
    volumeLabel: 'VOL.11',
    volumeNumber: '11',
    author: '橘 苍依',
    publisher: 'VESPER BOOKS',
    year: 2024,
    rating: 9.5,
    status: 'ongoing',
    itemCountLabel: '连载至第 11 卷',
    tags: ['哥特', '魔法', '音乐', '史诗'],
    summary: '彩绘玻璃下的无声管风琴再次鸣响，以晶石为乐谱的咏唱者唤醒了沉睡三百年的钟楼盟约。',
    obiTagline: '现象级暗黑奇幻连载 · 精装硬壳典藏封面',
    accent: '#a855f7',
    secondaryAccent: '#e9d5ff',
    bgPrimary: '#110920',
    bgSecondary: '#3b185f',
    artKind: 'crystal',
    sampleChapters: ['第 41 话 玫瑰花窗', '第 42 话 紫晶裂音', '第 43 话 钟楼回声', '第 44 话 终曲序奏'],
  },
  {
    id: 'showcase-09',
    isShowcase: true,
    title: '风之折纸',
    subtitle: '風を折る少年',
    volumeLabel: 'VOL.02',
    volumeNumber: '02',
    author: '早川 晴斗',
    publisher: 'HORIZON',
    year: 2026,
    rating: 8.9,
    status: 'ongoing',
    itemCountLabel: '连载至第 02 卷',
    tags: ['天空', '成长', '清澈', '奇想'],
    summary: '在悬浮岛群间递送急信的少年拥有让纸鹤乘风飞翔的绝技，这一次他要穿过从未有人折返的云墙。',
    obiTagline: '新人赏金奖得主长篇首作 · 清爽透亮全彩封面',
    accent: '#14b8a6',
    secondaryAccent: '#99f6e4',
    bgPrimary: '#081d22',
    bgSecondary: '#15505a',
    artKind: 'origami',
    sampleChapters: ['第 05 话 高空信使', '第 06 话 逆风翼展', '第 07 话 云隙晴空', '第 08 话 千纸归航'],
  },
  {
    id: 'showcase-10',
    isShowcase: true,
    title: '余烬剑歌',
    subtitle: '灰燼のブレイド',
    volumeLabel: 'VOL.14',
    volumeNumber: '14',
    author: '真壁 健',
    publisher: 'BLADE JUMP',
    year: 2023,
    rating: 9.6,
    status: 'completed',
    itemCountLabel: '全 14 卷完结',
    tags: ['动作', '王道', '暗黑', '高燃'],
    summary: '锈火燃尽的古老锻造之城，孤身持断刃的旅人以最后一道雷光斩开漫长冬夜。',
    obiTagline: '口碑神作全卷再版 · 黑金浮雕特别版',
    accent: '#eab308',
    secondaryAccent: '#fef08a',
    bgPrimary: '#11100a',
    bgSecondary: '#3b2e07',
    artKind: 'katana',
    sampleChapters: ['第 60 话 锻火重燃', '第 61 话 雷光一闪', '第 62 话 断刃成诗', '最终话 破晓余烬'],
  },
  {
    id: 'showcase-11',
    isShowcase: true,
    title: '幽蓝天文台',
    subtitle: '蒼い観測所',
    volumeLabel: 'VOL.06',
    volumeNumber: '06',
    author: '白石 悠',
    publisher: 'CELESTIA',
    year: 2025,
    rating: 9.0,
    status: 'hiatus',
    itemCountLabel: '更新至第 06 卷',
    tags: ['星空', '推理', '复古', '诗意'],
    summary: '高耸于雪线之上的古老观测站每十年只迎来一次访客，黄铜星盘的指针却指向了不存在的日期。',
    obiTagline: '精密星盘烫印装帧 · 读者票选年度封面',
    accent: '#6366f1',
    secondaryAccent: '#c7d2fe',
    bgPrimary: '#0a0f24',
    bgSecondary: '#1f2861',
    artKind: 'astrolabe',
    sampleChapters: ['第 21 话 午夜刻度', '第 22 话 缺失星座', '第 23 话 极光透镜', '第 24 话 黄铜誓言'],
  },
  {
    id: 'showcase-12',
    isShowcase: true,
    title: '赤砂列车',
    subtitle: '紅砂の銀河鉄道',
    volumeLabel: 'VOL.10',
    volumeNumber: '10',
    author: '高杉 遥',
    publisher: 'DUNE HOUSE',
    year: 2024,
    rating: 9.1,
    status: 'ongoing',
    itemCountLabel: '连载至第 10 卷',
    tags: ['公路片', '沙漠', '幻想', '怀旧'],
    summary: '横跨无尽红砂盆地的高架夜行列车从不在同一座站台停留第二次，车窗外永远悬着巨大的落日。',
    obiTagline: '电影感宽幅分镜代表作 · 附赠明信片套组',
    accent: '#fb7185',
    secondaryAccent: '#fed7aa',
    bgPrimary: '#1d0d12',
    bgSecondary: '#5e231e',
    artKind: 'train',
    sampleChapters: ['第 37 话 锈红站台', '第 38 话 暮色高架', '第 39 话 车票密码', '第 40 话 沙海终站'],
  },
  {
    id: 'showcase-13',
    isShowcase: true,
    title: '墨竹奇谭',
    subtitle: '墨竹異聞録',
    volumeLabel: 'VOL.01',
    volumeNumber: '01',
    author: '水墨 砚',
    publisher: 'INK STUDIO',
    year: 2026,
    rating: 9.3,
    status: 'ongoing',
    itemCountLabel: '第 01 卷新刊',
    tags: ['水墨', '志怪', '短篇集', '艺术'],
    summary: '以宣纸留白写尽山野百态。一笔墨竹折出四季风骨，一枚朱印启封百年奇闻。',
    obiTagline: '特种宣纸触感封面 · 年度新锐视觉力作',
    accent: '#dc2626',
    secondaryAccent: '#f5f0e4',
    bgPrimary: '#f2ece0',
    bgSecondary: '#ddd4c3',
    artKind: 'bamboo',
    sampleChapters: ['第一卷 听雨竹林', '第二卷 朱砂旧梦', '第三卷 山寺抄经', '第四卷 清风归客'],
  },
]

function mulberry32(seed: number) {
  let a = seed >>> 0
  return () => {
    a |= 0
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function hashString(str: string): number {
  let h = 2166136261
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return h >>> 0
}

function createCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d')!
  return [canvas, ctx]
}

function drawPaperGrain(ctx: CanvasRenderingContext2D, w: number, h: number, seed: number, alpha = 0.045) {
  const rand = mulberry32(seed)
  ctx.save()
  for (let i = 0; i < 2400; i += 1) {
    const x = rand() * w
    const y = rand() * h
    const bright = rand() > 0.5
    ctx.fillStyle = bright ? `rgba(255,255,255,${alpha})` : `rgba(0,0,0,${alpha * 1.15})`
    ctx.fillRect(x, y, rand() * 2 + 0.6, rand() * 2 + 0.6)
  }
  ctx.restore()
}

function drawHalftoneCorner(
  ctx: CanvasRenderingContext2D,
  originX: number,
  originY: number,
  radius: number,
  color: string,
  step = 14,
  alpha = 0.25,
) {
  ctx.save()
  ctx.fillStyle = color
  ctx.globalAlpha = alpha
  for (let y = originY - radius; y <= originY + radius; y += step) {
    for (let x = originX - radius; x <= originX + radius; x += step) {
      const dist = Math.hypot(x - originX, y - originY)
      if (dist < radius) {
        const r = Math.max(0.8, (1 - dist / radius) * (step * 0.32))
        ctx.beginPath()
        ctx.arc(x, y, r, 0, Math.PI * 2)
        ctx.fill()
      }
    }
  }
  ctx.restore()
}

function drawArtwork(ctx: CanvasRenderingContext2D, kind: CoverArtKind, book: ShelfBookData, w: number, h: number) {
  const rand = mulberry32(hashString(book.id))
  const isLightCover = kind === 'bamboo'

  // Background gradient
  const grad = ctx.createLinearGradient(0, 0, w * 0.4, h)
  grad.addColorStop(0, book.bgPrimary)
  grad.addColorStop(0.55, book.bgSecondary)
  grad.addColorStop(1, isLightCover ? '#e6dfd0' : '#05060a')
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, w, h)

  switch (kind) {
    case 'eclipse': {
      // Stars
      for (let i = 0; i < 160; i += 1) {
        const sx = rand() * w
        const sy = rand() * h * 0.85
        const sr = rand() * 1.9 + 0.3
        ctx.fillStyle = `rgba(255,244,214,${0.2 + rand() * 0.75})`
        ctx.beginPath()
        ctx.arc(sx, sy, sr, 0, Math.PI * 2)
        ctx.fill()
      }
      // Corona glow
      const cx = w * 0.54
      const cy = h * 0.4
      const corona = ctx.createRadialGradient(cx, cy, 80, cx, cy, 310)
      corona.addColorStop(0, 'rgba(255,214,102,0.92)')
      corona.addColorStop(0.28, 'rgba(245,158,11,0.52)')
      corona.addColorStop(0.6, 'rgba(180,83,9,0.14)')
      corona.addColorStop(1, 'rgba(0,0,0,0)')
      ctx.fillStyle = corona
      ctx.fillRect(0, 0, w, h)
      // Orbital rings
      ctx.save()
      ctx.translate(cx, cy)
      ctx.rotate(-0.42)
      ctx.strokeStyle = 'rgba(253,230,138,0.5)'
      ctx.lineWidth = 2.5
      ctx.beginPath()
      ctx.ellipse(0, 0, 260, 56, 0, 0, Math.PI * 2)
      ctx.stroke()
      ctx.strokeStyle = 'rgba(245,158,11,0.85)'
      ctx.lineWidth = 4
      ctx.beginPath()
      ctx.ellipse(0, 0, 210, 42, 0, Math.PI * 0.15, Math.PI * 1.45)
      ctx.stroke()
      ctx.restore()
      // Dark eclipse moon
      ctx.fillStyle = '#070910'
      ctx.beginPath()
      ctx.arc(cx, cy, 108, 0, Math.PI * 2)
      ctx.fill()
      // Rim flare
      ctx.strokeStyle = '#fef3c7'
      ctx.lineWidth = 4
      ctx.beginPath()
      ctx.arc(cx, cy, 109, -0.8, 1.1)
      ctx.stroke()
      // Diamond ring flare
      const flareX = cx + Math.cos(-0.4) * 109
      const flareY = cy + Math.sin(-0.4) * 109
      const flare = ctx.createRadialGradient(flareX, flareY, 2, flareX, flareY, 58)
      flare.addColorStop(0, '#ffffff')
      flare.addColorStop(0.25, '#fde68a')
      flare.addColorStop(1, 'rgba(245,158,11,0)')
      ctx.fillStyle = flare
      ctx.beginPath()
      ctx.arc(flareX, flareY, 58, 0, Math.PI * 2)
      ctx.fill()
      // Minimal silhouette ridge at bottom
      ctx.fillStyle = '#06070c'
      ctx.beginPath()
      ctx.moveTo(0, h * 0.72)
      ctx.lineTo(w * 0.28, h * 0.65)
      ctx.lineTo(w * 0.56, h * 0.69)
      ctx.lineTo(w * 0.85, h * 0.61)
      ctx.lineTo(w, h * 0.66)
      ctx.lineTo(w, h)
      ctx.lineTo(0, h)
      ctx.closePath()
      ctx.fill()
      drawHalftoneCorner(ctx, w, 0, 210, '#f59e0b', 16, 0.22)
      break
    }

    case 'torii': {
      // Giant crimson moon
      const mx = w * 0.5
      const my = h * 0.36
      const mg = ctx.createRadialGradient(mx, my, 40, mx, my, 270)
      mg.addColorStop(0, 'rgba(254,202,202,0.5)')
      mg.addColorStop(0.45, 'rgba(239,68,68,0.35)')
      mg.addColorStop(1, 'rgba(0,0,0,0)')
      ctx.fillStyle = mg
      ctx.fillRect(0, 0, w, h)
      ctx.fillStyle = '#dc2626'
      ctx.beginPath()
      ctx.arc(mx, my, 165, 0, Math.PI * 2)
      ctx.fill()
      // Dramatic diagonal slash across moon
      ctx.save()
      ctx.strokeStyle = '#fff1f2'
      ctx.lineWidth = 10
      ctx.beginPath()
      ctx.moveTo(w * 0.05, h * 0.58)
      ctx.quadraticCurveTo(w * 0.52, h * 0.35, w * 0.96, h * 0.14)
      ctx.stroke()
      ctx.strokeStyle = '#ef4444'
      ctx.lineWidth = 22
      ctx.globalAlpha = 0.35
      ctx.stroke()
      ctx.restore()
      // Torii silhouette
      ctx.fillStyle = '#090406'
      // Top kasagi beam
      ctx.beginPath()
      ctx.moveTo(w * 0.12, h * 0.44)
      ctx.quadraticCurveTo(w * 0.5, h * 0.49, w * 0.88, h * 0.44)
      ctx.lineTo(w * 0.85, h * 0.485)
      ctx.quadraticCurveTo(w * 0.5, h * 0.52, w * 0.15, h * 0.485)
      ctx.closePath()
      ctx.fill()
      // Lower nuki beam
      ctx.fillRect(w * 0.18, h * 0.535, w * 0.64, 24)
      // Pillars
      ctx.fillRect(w * 0.27, h * 0.47, 36, h * 0.36)
      ctx.fillRect(w * 0.67, h * 0.47, 36, h * 0.36)
      // Embers
      for (let i = 0; i < 48; i += 1) {
        ctx.fillStyle = rand() > 0.4 ? '#fca5a5' : '#fb923c'
        ctx.globalAlpha = 0.4 + rand() * 0.6
        ctx.beginPath()
        ctx.arc(rand() * w, h * 0.1 + rand() * h * 0.72, rand() * 4.2 + 1.2, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.globalAlpha = 1
      // Dark hill base
      ctx.fillStyle = '#070305'
      ctx.beginPath()
      ctx.moveTo(0, h * 0.74)
      ctx.quadraticCurveTo(w * 0.5, h * 0.68, w, h * 0.76)
      ctx.lineTo(w, h)
      ctx.lineTo(0, h)
      ctx.closePath()
      ctx.fill()
      break
    }

    case 'cyber': {
      // Neon sky grid horizon
      const hy = h * 0.58
      const neonGlow = ctx.createRadialGradient(w * 0.5, hy, 20, w * 0.5, hy, 360)
      neonGlow.addColorStop(0, 'rgba(244,114,182,0.55)')
      neonGlow.addColorStop(0.45, 'rgba(34,211,238,0.22)')
      neonGlow.addColorStop(1, 'rgba(0,0,0,0)')
      ctx.fillStyle = neonGlow
      ctx.fillRect(0, 0, w, h)
      // Perspective floor grid
      ctx.save()
      ctx.strokeStyle = 'rgba(34,211,238,0.42)'
      ctx.lineWidth = 1.5
      for (let i = -8; i <= 8; i += 1) {
        ctx.beginPath()
        ctx.moveTo(w * 0.5 + i * 24, hy)
        ctx.lineTo(w * 0.5 + i * 115, h)
        ctx.stroke()
      }
      for (let r = 0; r < 10; r += 1) {
        const yy = hy + Math.pow(r / 9, 1.8) * (h - hy)
        ctx.beginPath()
        ctx.moveTo(0, yy)
        ctx.lineTo(w, yy)
        ctx.stroke()
      }
      ctx.restore()
      // Sun disc stripes
      ctx.save()
      ctx.beginPath()
      ctx.arc(w * 0.5, h * 0.37, 138, 0, Math.PI * 2)
      ctx.clip()
      const sunG = ctx.createLinearGradient(0, h * 0.2, 0, h * 0.54)
      sunG.addColorStop(0, '#fde047')
      sunG.addColorStop(0.48, '#f472b6')
      sunG.addColorStop(1, '#22d3ee')
      ctx.fillStyle = sunG
      ctx.fillRect(w * 0.2, h * 0.15, w * 0.6, h * 0.45)
      ctx.fillStyle = book.bgPrimary
      for (let s = 0; s < 6; s += 1) {
        ctx.fillRect(0, h * 0.36 + s * 24, w, 4 + s * 1.9)
      }
      ctx.restore()
      // Skyline buildings
      for (let b = 0; b < 11; b += 1) {
        const bw = 42 + rand() * 34
        const bx = b * 52 - 10
        const bh = 130 + rand() * 230
        ctx.fillStyle = b % 2 === 0 ? '#070b18' : '#0f1026'
        ctx.fillRect(bx, hy - bh, bw, bh + 10)
        // Windows
        for (let wy = hy - bh + 16; wy < hy - 12; wy += 18) {
          for (let wx = bx + 8; wx < bx + bw - 8; wx += 12) {
            if (rand() > 0.45) {
              ctx.fillStyle = rand() > 0.45 ? 'rgba(34,211,238,0.75)' : 'rgba(244,114,182,0.75)'
              ctx.fillRect(wx, wy, 5, 8)
            }
          }
        }
      }
      // Diagonal rain streaks
      ctx.strokeStyle = 'rgba(186,230,253,0.34)'
      ctx.lineWidth = 1.6
      for (let i = 0; i < 60; i += 1) {
        const rx = rand() * w
        const ry = rand() * h
        ctx.beginPath()
        ctx.moveTo(rx, ry)
        ctx.lineTo(rx - 18, ry + 68)
        ctx.stroke()
      }
      break
    }

    case 'wave': {
      // Glowing full moon
      ctx.fillStyle = '#dbeafe'
      ctx.beginPath()
      ctx.arc(w * 0.72, h * 0.25, 68, 0, Math.PI * 2)
      ctx.fill()
      // Layered stylized great waves
      const waveConfigs = [
        { y: 0.46, amp: 56, freq: 0.011, color: '#1d4ed8', alpha: 0.55 },
        { y: 0.55, amp: 70, freq: 0.013, color: '#2563eb', alpha: 0.78 },
        { y: 0.63, amp: 86, freq: 0.015, color: '#0c4a6e', alpha: 0.92 },
        { y: 0.72, amp: 60, freq: 0.018, color: '#082f49', alpha: 1 },
      ]
      waveConfigs.forEach((wc, idx) => {
        ctx.save()
        ctx.globalAlpha = wc.alpha
        ctx.fillStyle = wc.color
        ctx.beginPath()
        ctx.moveTo(0, h)
        for (let x = 0; x <= w; x += 12) {
          const y = h * wc.y + Math.sin(x * wc.freq + idx * 1.6) * wc.amp - Math.cos(x * 0.025) * 18
          ctx.lineTo(x, y)
        }
        ctx.lineTo(w, h)
        ctx.closePath()
        ctx.fill()
        // White foam crest
        ctx.strokeStyle = 'rgba(224,242,254,0.85)'
        ctx.lineWidth = idx === 1 ? 6 : 3
        ctx.beginPath()
        for (let x = 0; x <= w; x += 12) {
          const y = h * wc.y + Math.sin(x * wc.freq + idx * 1.6) * wc.amp - Math.cos(x * 0.025) * 18
          if (x === 0) ctx.moveTo(x, y)
          else ctx.lineTo(x, y)
        }
        ctx.stroke()
        ctx.restore()
      })
      // Bioluminescent curling splash arc
      ctx.save()
      ctx.strokeStyle = '#7dd3fc'
      ctx.lineWidth = 10
      ctx.beginPath()
      ctx.arc(w * 0.3, h * 0.48, 128, Math.PI * 0.95, Math.PI * 1.88)
      ctx.stroke()
      for (let i = 0; i < 42; i += 1) {
        ctx.fillStyle = rand() > 0.3 ? '#e0f2fe' : '#38bdf8'
        ctx.beginPath()
        ctx.arc(w * 0.16 + rand() * 340, h * 0.3 + rand() * 210, rand() * 6 + 1.5, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.restore()
      break
    }

    case 'forest': {
      // Sunbeams piercing canopy
      const sunX = w * 0.62
      const sunY = h * 0.16
      const sg = ctx.createRadialGradient(sunX, sunY, 10, sunX, sunY, 390)
      sg.addColorStop(0, 'rgba(209,250,229,0.92)')
      sg.addColorStop(0.28, 'rgba(16,185,129,0.45)')
      sg.addColorStop(1, 'rgba(6,25,20,0)')
      ctx.fillStyle = sg
      ctx.fillRect(0, 0, w, h)
      // Diagonal shafts
      for (let i = 0; i < 5; i += 1) {
        ctx.fillStyle = 'rgba(167,243,208,0.11)'
        ctx.beginPath()
        ctx.moveTo(sunX - 40 + i * 32, 0)
        ctx.lineTo(sunX + 10 + i * 32, 0)
        ctx.lineTo(i * 110 - 90, h)
        ctx.lineTo(i * 110 - 170, h)
        ctx.closePath()
        ctx.fill()
      }
      // Layered ink mountains & pine silhouettes
      const layers = [
        { y: 0.48, color: '#0e4738', count: 8 },
        { y: 0.58, color: '#083328', count: 10 },
        { y: 0.68, color: '#041f18', count: 12 },
      ]
      layers.forEach(layer => {
        ctx.fillStyle = layer.color
        ctx.beginPath()
        ctx.moveTo(0, h)
        ctx.lineTo(0, h * layer.y)
        for (let x = 0; x <= w; x += w / layer.count) {
          ctx.lineTo(x, h * layer.y + (rand() - 0.5) * 62)
        }
        ctx.lineTo(w, h)
        ctx.closePath()
        ctx.fill()
        // Sharp pine trunks
        for (let t = 0; t < layer.count; t += 1) {
          const tx = (t + rand() * 0.6) * (w / layer.count)
          const tw = 16 + rand() * 20
          ctx.fillRect(tx, h * (layer.y - 0.14) - rand() * 70, tw * 0.4, h)
        }
      })
      // Glowing emerald spores
      for (let i = 0; i < 55; i += 1) {
        const spx = rand() * w
        const spy = rand() * h * 0.85
        const sr = rand() * 5.5 + 1.5
        const sp = ctx.createRadialGradient(spx, spy, 0, spx, spy, sr * 2.8)
        sp.addColorStop(0, '#ecfdf5')
        sp.addColorStop(0.5, 'rgba(52,211,153,0.75)')
        sp.addColorStop(1, 'rgba(16,185,129,0)')
        ctx.fillStyle = sp
        ctx.beginPath()
        ctx.arc(spx, spy, sr * 2.8, 0, Math.PI * 2)
        ctx.fill()
      }
      break
    }

    case 'sakura': {
      // Soft rose-gold geometric disc
      const g = ctx.createRadialGradient(w * 0.5, h * 0.36, 40, w * 0.5, h * 0.36, 260)
      g.addColorStop(0, '#fdf2f8')
      g.addColorStop(0.55, '#f9a8d4')
      g.addColorStop(1, 'rgba(244,114,182,0)')
      ctx.fillStyle = g
      ctx.fillRect(0, 0, w, h)
      ctx.fillStyle = '#fce7f3'
      ctx.beginPath()
      ctx.arc(w * 0.5, h * 0.38, 152, 0, Math.PI * 2)
      ctx.fill()
      // Editorial gold frame circle
      ctx.strokeStyle = 'rgba(253,230,138,0.68)'
      ctx.lineWidth = 2.5
      ctx.beginPath()
      ctx.arc(w * 0.5, h * 0.38, 178, 0, Math.PI * 2)
      ctx.stroke()
      // Sweeping dark branch
      ctx.strokeStyle = '#2e1021'
      ctx.lineWidth = 14
      ctx.lineCap = 'round'
      ctx.beginPath()
      ctx.moveTo(-20, h * 0.25)
      ctx.bezierCurveTo(w * 0.28, h * 0.32, w * 0.45, h * 0.26, w * 0.85, h * 0.45)
      ctx.stroke()
      ctx.lineWidth = 8
      ctx.beginPath()
      ctx.moveTo(w * 0.3, h * 0.29)
      ctx.quadraticCurveTo(w * 0.45, h * 0.48, w * 0.72, h * 0.56)
      ctx.stroke()
      // Blossoms & drifting petals
      for (let i = 0; i < 65; i += 1) {
        const px = rand() * w
        const py = rand() * h * 0.78
        ctx.save()
        ctx.translate(px, py)
        ctx.rotate(rand() * Math.PI * 2)
        ctx.fillStyle = i % 3 === 0 ? '#ffffff' : i % 3 === 1 ? '#fbcfe8' : '#f472b6'
        ctx.globalAlpha = 0.6 + rand() * 0.4
        ctx.beginPath()
        ctx.ellipse(0, 0, 12 + rand() * 9, 6 + rand() * 4, 0, 0, Math.PI * 2)
        ctx.fill()
        ctx.restore()
      }
      ctx.globalAlpha = 1
      drawHalftoneCorner(ctx, 0, h, 220, '#f472b6', 16, 0.2)
      break
    }

    case 'mecha': {
      // Kinetic diagonal speed lines
      ctx.save()
      ctx.strokeStyle = 'rgba(249,115,22,0.28)'
      for (let i = 0; i < 28; i += 1) {
        ctx.lineWidth = 2 + rand() * 14
        const y0 = rand() * h
        ctx.beginPath()
        ctx.moveTo(-40, y0 + 180)
        ctx.lineTo(w + 40, y0 - 200)
        ctx.stroke()
      }
      ctx.restore()
      // Bold industrial chevrons
      ctx.save()
      ctx.translate(w * 0.5, h * 0.34)
      ctx.fillStyle = '#0d0d12'
      ctx.beginPath()
      ctx.moveTo(-200, -165)
      ctx.lineTo(208, -110)
      ctx.lineTo(142, 185)
      ctx.lineTo(-132, 215)
      ctx.closePath()
      ctx.fill()
      // Steel armor plates
      ctx.fillStyle = '#27272a'
      ctx.beginPath()
      ctx.moveTo(-150, -110)
      ctx.lineTo(152, -72)
      ctx.lineTo(104, 96)
      ctx.lineTo(-96, 122)
      ctx.closePath()
      ctx.fill()
      // Glowing amber visor V-eye
      ctx.fillStyle = '#fb923c'
      ctx.shadowColor = '#f97316'
      ctx.shadowBlur = 30
      ctx.beginPath()
      ctx.moveTo(-118, -18)
      ctx.lineTo(0, 22)
      ctx.lineTo(122, -26)
      ctx.lineTo(106, 8)
      ctx.lineTo(0, 52)
      ctx.lineTo(-104, 12)
      ctx.closePath()
      ctx.fill()
      ctx.shadowBlur = 0
      // Crest fin
      ctx.fillStyle = '#f97316'
      ctx.beginPath()
      ctx.moveTo(0, -175)
      ctx.lineTo(26, -50)
      ctx.lineTo(0, 12)
      ctx.lineTo(-26, -50)
      ctx.closePath()
      ctx.fill()
      ctx.restore()
      // Hazard stripe bar
      ctx.save()
      ctx.beginPath()
      ctx.rect(0, h * 0.11, w, 24)
      ctx.clip()
      ctx.fillStyle = '#f97316'
      ctx.fillRect(0, h * 0.11, w, 24)
      ctx.fillStyle = '#18181b'
      for (let x = -40; x < w + 40; x += 36) {
        ctx.beginPath()
        ctx.moveTo(x, h * 0.11)
        ctx.lineTo(x + 18, h * 0.11)
        ctx.lineTo(x + 4, h * 0.11 + 24)
        ctx.lineTo(x - 14, h * 0.11 + 24)
        ctx.closePath()
        ctx.fill()
      }
      ctx.restore()
      break
    }

    case 'crystal': {
      // Cathedral rose window mandala
      const cx = w * 0.5
      const cy = h * 0.37
      const halo = ctx.createRadialGradient(cx, cy, 20, cx, cy, 280)
      halo.addColorStop(0, 'rgba(233,213,255,0.68)')
      halo.addColorStop(0.5, 'rgba(168,85,247,0.34)')
      halo.addColorStop(1, 'rgba(0,0,0,0)')
      ctx.fillStyle = halo
      ctx.fillRect(0, 0, w, h)
      ctx.save()
      ctx.translate(cx, cy)
      ctx.strokeStyle = 'rgba(233,213,255,0.7)'
      ctx.lineWidth = 3
      ctx.beginPath()
      ctx.arc(0, 0, 175, 0, Math.PI * 2)
      ctx.stroke()
      ctx.beginPath()
      ctx.arc(0, 0, 128, 0, Math.PI * 2)
      ctx.stroke()
      for (let i = 0; i < 12; i += 1) {
        const ang = (i / 12) * Math.PI * 2
        ctx.rotate(Math.PI / 6)
        ctx.fillStyle = i % 2 === 0 ? 'rgba(192,132,252,0.45)' : 'rgba(233,213,255,0.22)'
        ctx.beginPath()
        ctx.moveTo(0, 0)
        ctx.lineTo(-22, -110)
        ctx.lineTo(0, -168)
        ctx.lineTo(22, -110)
        ctx.closePath()
        ctx.fill()
        ctx.strokeStyle = 'rgba(243,232,255,0.55)'
        ctx.lineWidth = 1.5
        ctx.stroke()
        void ang
      }
      ctx.restore()
      // Floating crystal shards
      for (let i = 0; i < 14; i += 1) {
        const sx = rand() * w
        const sy = h * 0.14 + rand() * h * 0.62
        const sh = 38 + rand() * 72
        const sw = 12 + rand() * 18
        ctx.save()
        ctx.translate(sx, sy)
        ctx.rotate((rand() - 0.5) * 0.8)
        const cg = ctx.createLinearGradient(0, -sh / 2, sw, sh / 2)
        cg.addColorStop(0, '#f3e8ff')
        cg.addColorStop(0.5, '#a855f7')
        cg.addColorStop(1, '#3b0764')
        ctx.fillStyle = cg
        ctx.beginPath()
        ctx.moveTo(0, -sh / 2)
        ctx.lineTo(sw, 0)
        ctx.lineTo(0, sh / 2)
        ctx.lineTo(-sw, 0)
        ctx.closePath()
        ctx.fill()
        ctx.restore()
      }
      break
    }

    case 'origami': {
      // Bright turquoise atmospheric sky & sunlit clouds
      const sky = ctx.createLinearGradient(0, 0, 0, h)
      sky.addColorStop(0, '#0f766e')
      sky.addColorStop(0.45, '#14b8a6')
      sky.addColorStop(0.85, '#99f6e4')
      sky.addColorStop(1, '#083344')
      ctx.fillStyle = sky
      ctx.fillRect(0, 0, w, h)
      // Stylized cumulus cloud puffs
      ctx.fillStyle = 'rgba(255,255,255,0.86)'
      for (let i = 0; i < 7; i += 1) {
        ctx.beginPath()
        ctx.arc(80 + i * 80, h * 0.66 - Math.sin(i) * 45, 72 + (i % 3) * 26, 0, Math.PI * 2)
        ctx.fill()
      }
      // Geometric soaring origami crane
      const drawCrane = (x: number, y: number, scale: number, rot: number, tint: string) => {
        ctx.save()
        ctx.translate(x, y)
        ctx.rotate(rot)
        ctx.scale(scale, scale)
        ctx.fillStyle = '#ffffff'
        ctx.beginPath()
        ctx.moveTo(-120, -20)
        ctx.lineTo(15, -5)
        ctx.lineTo(-20, -145)
        ctx.closePath()
        ctx.fill()
        ctx.fillStyle = tint
        ctx.beginPath()
        ctx.moveTo(15, -5)
        ctx.lineTo(145, -72)
        ctx.lineTo(48, 30)
        ctx.closePath()
        ctx.fill()
        ctx.fillStyle = '#ccfbf1'
        ctx.beginPath()
        ctx.moveTo(-120, -20)
        ctx.lineTo(48, 30)
        ctx.lineTo(-28, 72)
        ctx.closePath()
        ctx.fill()
        ctx.fillStyle = '#f97316'
        ctx.beginPath()
        ctx.moveTo(145, -72)
        ctx.lineTo(175, -56)
        ctx.lineTo(132, -46)
        ctx.closePath()
        ctx.fill()
        ctx.restore()
      }
      drawCrane(w * 0.54, h * 0.36, 1.35, -0.18, '#e2e8f0')
      drawCrane(w * 0.24, h * 0.22, 0.58, -0.35, '#99f6e4')
      drawCrane(w * 0.78, h * 0.52, 0.48, -0.06, '#fed7aa')
      break
    }

    case 'katana': {
      // Gold lightning backdrop
      const glow = ctx.createRadialGradient(w * 0.5, h * 0.42, 20, w * 0.5, h * 0.42, 320)
      glow.addColorStop(0, 'rgba(254,240,138,0.45)')
      glow.addColorStop(0.45, 'rgba(234,179,8,0.18)')
      glow.addColorStop(1, 'rgba(0,0,0,0)')
      ctx.fillStyle = glow
      ctx.fillRect(0, 0, w, h)
      // Crossed diagonal gleaming blades
      const drawBlade = (angle: number) => {
        ctx.save()
        ctx.translate(w * 0.5, h * 0.42)
        ctx.rotate(angle)
        const bg = ctx.createLinearGradient(-280, -8, 280, 8)
        bg.addColorStop(0, '#52525b')
        bg.addColorStop(0.45, '#fef9c3')
        bg.addColorStop(0.65, '#facc15')
        bg.addColorStop(1, '#ffffff')
        ctx.fillStyle = bg
        ctx.beginPath()
        ctx.moveTo(-310, -7)
        ctx.lineTo(290, -14)
        ctx.lineTo(340, 0)
        ctx.lineTo(290, 12)
        ctx.lineTo(-310, 7)
        ctx.closePath()
        ctx.fill()
        // Hilt & tsuba
        ctx.fillStyle = '#09090b'
        ctx.fillRect(-350, -10, 110, 20)
        ctx.fillStyle = '#eab308'
        ctx.fillRect(-244, -36, 12, 72)
        ctx.restore()
      }
      drawBlade(-0.62)
      drawBlade(2.52)
      // Gold spark arcs
      for (let i = 0; i < 65; i += 1) {
        ctx.fillStyle = i % 2 === 0 ? '#fef08a' : '#f59e0b'
        ctx.globalAlpha = 0.35 + rand() * 0.65
        ctx.beginPath()
        ctx.ellipse(
          w * 0.5 + (rand() - 0.5) * 440,
          h * 0.42 + (rand() - 0.5) * 380,
          2 + rand() * 14,
          1.5 + rand() * 2,
          -0.62,
          0,
          Math.PI * 2,
        )
        ctx.fill()
      }
      ctx.globalAlpha = 1
      drawHalftoneCorner(ctx, w, h, 240, '#eab308', 15, 0.2)
      break
    }

    case 'astrolabe': {
      // Starfield & constellations
      const pts: Array<[number, number]> = []
      for (let i = 0; i < 24; i += 1) {
        const px = 40 + rand() * (w - 80)
        const py = 50 + rand() * (h * 0.68)
        pts.push([px, py])
        ctx.fillStyle = '#e0e7ff'
        ctx.beginPath()
        ctx.arc(px, py, 1.5 + rand() * 2.5, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.strokeStyle = 'rgba(165,180,252,0.34)'
      ctx.lineWidth = 1.4
      for (let i = 0; i < pts.length - 1; i += 3) {
        ctx.beginPath()
        ctx.moveTo(pts[i][0], pts[i][1])
        ctx.lineTo(pts[i + 1][0], pts[i + 1][1])
        ctx.stroke()
      }
      // Brass astrolabe rings
      const cx = w * 0.5
      const cy = h * 0.38
      ctx.save()
      ctx.translate(cx, cy)
      ;[210, 174, 128, 86].forEach((r, idx) => {
        ctx.strokeStyle = idx % 2 === 0 ? 'rgba(253,230,138,0.78)' : 'rgba(129,140,248,0.78)'
        ctx.lineWidth = idx === 1 ? 4 : 2
        ctx.beginPath()
        ctx.arc(0, 0, r, 0, Math.PI * 2)
        ctx.stroke()
      })
      for (let a = 0; a < 24; a += 1) {
        const ang = (a / 24) * Math.PI * 2
        ctx.strokeStyle = 'rgba(253,230,138,0.5)'
        ctx.lineWidth = a % 3 === 0 ? 2.5 : 1
        ctx.beginPath()
        ctx.moveTo(Math.cos(ang) * 162, Math.sin(ang) * 162)
        ctx.lineTo(Math.cos(ang) * 184, Math.sin(ang) * 184)
        ctx.stroke()
      }
      // Crescent moon inside
      ctx.fillStyle = '#e0e7ff'
      ctx.beginPath()
      ctx.arc(0, 0, 56, 0, Math.PI * 2)
      ctx.fill()
      ctx.fillStyle = book.bgPrimary
      ctx.beginPath()
      ctx.arc(22, -12, 48, 0, Math.PI * 2)
      ctx.fill()
      ctx.restore()
      break
    }

    case 'train': {
      // Huge sunset orb
      const sunGrad = ctx.createRadialGradient(w * 0.5, h * 0.44, 30, w * 0.5, h * 0.44, 240)
      sunGrad.addColorStop(0, '#fef08a')
      sunGrad.addColorStop(0.45, '#fb7185')
      sunGrad.addColorStop(1, 'rgba(251,113,133,0)')
      ctx.fillStyle = sunGrad
      ctx.fillRect(0, 0, w, h)
      ctx.fillStyle = '#fde68a'
      ctx.beginPath()
      ctx.arc(w * 0.5, h * 0.45, 138, 0, Math.PI * 2)
      ctx.fill()
      // Distant dunes
      ctx.fillStyle = '#7c2d12'
      ctx.beginPath()
      ctx.moveTo(0, h * 0.63)
      ctx.quadraticCurveTo(w * 0.3, h * 0.52, w * 0.65, h * 0.64)
      ctx.quadraticCurveTo(w * 0.85, h * 0.57, w, h * 0.62)
      ctx.lineTo(w, h)
      ctx.lineTo(0, h)
      ctx.closePath()
      ctx.fill()
      // Elevated viaduct silhouette
      ctx.fillStyle = '#18090d'
      ctx.fillRect(0, h * 0.53, w, 16)
      for (let x = 28; x < w; x += 92) {
        ctx.fillRect(x, h * 0.54, 18, h * 0.24)
        ctx.beginPath()
        ctx.arc(x + 54, h * 0.59, 34, Math.PI, 0)
        ctx.lineTo(x + 88, h * 0.54)
        ctx.lineTo(x + 20, h * 0.54)
        ctx.closePath()
        ctx.fill()
      }
      // Night train silhouette with glowing windows
      ctx.fillStyle = '#090406'
      for (let c = 0; c < 4; c += 1) {
        const cx = 36 + c * 136
        ctx.fillRect(cx, h * 0.488, 124, 42)
        for (let win = 0; win < 5; win += 1) {
          ctx.fillStyle = '#fef08a'
          ctx.fillRect(cx + 12 + win * 22, h * 0.503, 14, 14)
        }
        ctx.fillStyle = '#090406'
      }
      break
    }

    case 'bamboo': {
      // Elegant washi paper wash circle
      ctx.fillStyle = '#e7dfd0'
      ctx.beginPath()
      ctx.arc(w * 0.58, h * 0.34, 165, 0, Math.PI * 2)
      ctx.fill()
      // Sumi-e bamboo stalks
      const drawStalk = (x: number, tilt: number, width: number, alpha: number) => {
        ctx.save()
        ctx.strokeStyle = `rgba(24,24,27,${alpha})`
        ctx.lineWidth = width
        ctx.beginPath()
        ctx.moveTo(x, h * 0.85)
        ctx.lineTo(x + tilt, h * 0.08)
        ctx.stroke()
        // Nodes
        for (let n = 0; n < 5; n += 1) {
          const t = 0.16 + n * 0.15
          const nx = x + tilt * t
          const ny = h * 0.85 - (h * 0.77) * t
          ctx.fillStyle = `rgba(24,24,27,${alpha})`
          ctx.fillRect(nx - width * 0.85, ny - 3, width * 1.7, 6)
        }
        ctx.restore()
      }
      drawStalk(w * 0.25, 42, 16, 0.85)
      drawStalk(w * 0.38, -28, 10, 0.45)
      drawStalk(w * 0.78, -56, 14, 0.72)
      // Bamboo leaves
      ctx.fillStyle = 'rgba(24,24,27,0.82)'
      const leafClusters = [
        [w * 0.3, h * 0.28],
        [w * 0.33, h * 0.44],
        [w * 0.72, h * 0.24],
        [w * 0.7, h * 0.48],
      ]
      leafClusters.forEach(([lx, ly]) => {
        for (let l = 0; l < 5; l += 1) {
          ctx.save()
          ctx.translate(lx, ly)
          ctx.rotate((l - 2) * 0.38 + (rand() - 0.5) * 0.25)
          ctx.beginPath()
          ctx.ellipse(46, 0, 52, 8, 0, 0, Math.PI * 2)
          ctx.fill()
          ctx.restore()
        }
      })
      // Crisp vermilion hanko seal stamp
      ctx.fillStyle = '#dc2626'
      ctx.fillRect(w * 0.74, h * 0.56, 56, 56)
      ctx.strokeStyle = '#f5f0e4'
      ctx.lineWidth = 2.5
      ctx.strokeRect(w * 0.74 + 5, h * 0.56 + 5, 46, 46)
      ctx.fillStyle = '#f5f0e4'
      ctx.font = 'bold 26px serif'
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText('墨', w * 0.74 + 28, h * 0.56 + 29)
      break
    }
  }
}

export function generateFrontCoverCanvas(book: ShelfBookData): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(FRONT_W, FRONT_H)
  const isLight = book.artKind === 'bamboo'

  drawArtwork(ctx, book.artKind || 'eclipse', book, FRONT_W, FRONT_H)

  // Subtle spine hinge shadow & specular lip
  const hinge = ctx.createLinearGradient(0, 0, 38, 0)
  hinge.addColorStop(0, 'rgba(0,0,0,0.48)')
  hinge.addColorStop(0.28, 'rgba(255,255,255,0.12)')
  hinge.addColorStop(0.55, 'rgba(0,0,0,0.12)')
  hinge.addColorStop(1, 'rgba(0,0,0,0)')
  ctx.fillStyle = hinge
  ctx.fillRect(0, 0, 38, FRONT_H)

  // Top & bottom contrast scrim for crisp typography
  if (!isLight) {
    const topScrim = ctx.createLinearGradient(0, 0, 0, 170)
    topScrim.addColorStop(0, 'rgba(0,0,0,0.62)')
    topScrim.addColorStop(1, 'rgba(0,0,0,0)')
    ctx.fillStyle = topScrim
    ctx.fillRect(0, 0, FRONT_W, 170)

    const botScrim = ctx.createLinearGradient(0, FRONT_H * 0.52, 0, FRONT_H)
    botScrim.addColorStop(0, 'rgba(0,0,0,0)')
    botScrim.addColorStop(0.65, 'rgba(0,0,0,0.72)')
    botScrim.addColorStop(1, 'rgba(0,0,0,0.9)')
    ctx.fillStyle = botScrim
    ctx.fillRect(0, FRONT_H * 0.52, FRONT_W, FRONT_H * 0.48)
  }

  // Publisher top row
  ctx.save()
  ctx.fillStyle = isLight ? 'rgba(24,24,27,0.78)' : 'rgba(255,255,255,0.85)'
  ctx.font = '700 18px "Inter", "Segoe UI", sans-serif'
  ctx.textAlign = 'left'
  ctx.textBaseline = 'middle'
  ctx.fillText(book.publisher.toUpperCase(), 38, 44)

  // Volume pill badge (top-right)
  const pillText = book.volumeLabel
  ctx.font = '800 19px "Inter", "Segoe UI", sans-serif'
  const pillW = Math.max(96, ctx.measureText(pillText).width + 28)
  ctx.fillStyle = book.accent
  ctx.beginPath()
  ctx.roundRect(FRONT_W - pillW - 32, 26, pillW, 36, 18)
  ctx.fill()
  ctx.fillStyle = '#09090b'
  ctx.textAlign = 'center'
  ctx.fillText(pillText, FRONT_W - pillW / 2 - 32, 45)
  ctx.restore()

  // Main title block (editorial manga layout)
  ctx.save()
  ctx.textAlign = 'left'
  ctx.textBaseline = 'alphabetic'

  const titleY = FRONT_H - 208
  if (book.subtitle) {
    ctx.fillStyle = isLight ? 'rgba(24,24,27,0.72)' : book.secondaryAccent
    ctx.shadowColor = isLight ? 'transparent' : 'rgba(0,0,0,0.85)'
    ctx.shadowBlur = isLight ? 0 : 12
    ctx.font = '700 22px "Yu Gothic", "Noto Sans SC", "Microsoft YaHei", sans-serif'
    ctx.fillText(book.subtitle, 38, titleY - 68)
    ctx.shadowBlur = 0
  }

  // Bold title
  ctx.fillStyle = isLight ? '#18181b' : '#ffffff'
  ctx.shadowColor = isLight ? 'rgba(255,255,255,0.35)' : 'rgba(0,0,0,0.65)'
  ctx.shadowBlur = isLight ? 0 : 18
  const titleLen = book.title.length
  const fontSize = titleLen <= 4 ? 76 : titleLen <= 7 ? 62 : 48
  ctx.font = `900 ${fontSize}px "Noto Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif`
  ctx.fillText(book.title, 38, titleY, FRONT_W - 76)
  ctx.shadowBlur = 0

  // Author line
  ctx.fillStyle = isLight ? 'rgba(24,24,27,0.72)' : 'rgba(255,255,255,0.78)'
  ctx.font = '500 22px "Noto Sans SC", "Microsoft YaHei", sans-serif'
  ctx.fillText(`著 · ${book.author}`, 38, titleY + 42)
  ctx.restore()

  // Obi belly-wrap band (bottom Japanese collector strip!)
  const obiY = FRONT_H - 138
  const obiH = 112
  ctx.save()
  ctx.fillStyle = isLight ? '#18181b' : 'rgba(250, 248, 244, 0.96)'
  ctx.fillRect(0, obiY, FRONT_W, obiH)
  // Accent stripe along top edge of obi
  ctx.fillStyle = book.accent
  ctx.fillRect(0, obiY, FRONT_W, 8)
  // Small vertical bar + obi tagline
  ctx.fillStyle = book.accent
  ctx.fillRect(34, obiY + 26, 6, 56)
  ctx.fillStyle = isLight ? '#f4f4f5' : '#18181b'
  ctx.font = '700 21px "Noto Sans SC", "Microsoft YaHei", sans-serif'
  ctx.textAlign = 'left'
  ctx.textBaseline = 'middle'
  ctx.fillText(book.obiTagline, 54, obiY + 46, FRONT_W - 155)
  ctx.fillStyle = isLight ? 'rgba(244,244,245,0.68)' : 'rgba(24,24,27,0.62)'
  ctx.font = '600 16px "Inter", "Noto Sans SC", sans-serif'
  ctx.fillText(`${book.tags.slice(0, 3).join(' · ')}   ${book.year || ''}`, 54, obiY + 78, FRONT_W - 155)
  // Rating stamp right side of obi
  if (book.rating) {
    ctx.fillStyle = book.accent
    ctx.font = '900 32px "Inter", sans-serif'
    ctx.textAlign = 'right'
    ctx.fillText(book.rating.toFixed(1), FRONT_W - 30, obiY + 48)
    ctx.fillStyle = isLight ? 'rgba(244,244,245,0.72)' : 'rgba(24,24,27,0.58)'
    ctx.font = '700 13px "Inter", sans-serif'
    ctx.fillText('SCORE', FRONT_W - 30, obiY + 78)
  }
  ctx.restore()

  // Thin metallic hairline border
  ctx.strokeStyle = isLight ? 'rgba(24,24,27,0.28)' : 'rgba(255,255,255,0.2)'
  ctx.lineWidth = 3.5
  ctx.strokeRect(1.75, 1.75, FRONT_W - 3.5, FRONT_H - 3.5)

  drawPaperGrain(ctx, FRONT_W, FRONT_H, hashString(book.id), 0.04)
  return canvas
}

export function generateSpineCanvas(book: ShelfBookData): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(SPINE_W, SPINE_H)
  const isLight = book.artKind === 'bamboo'

  const grad = ctx.createLinearGradient(0, 0, SPINE_W, 0)
  grad.addColorStop(0, isLight ? '#d8d0c0' : '#08090e')
  grad.addColorStop(0.18, isLight ? '#f4eee2' : book.bgSecondary)
  grad.addColorStop(0.5, isLight ? '#f8f3e8' : book.bgPrimary)
  grad.addColorStop(0.84, isLight ? '#ede5d5' : book.bgSecondary)
  grad.addColorStop(1, isLight ? '#cfc6b6' : '#05060a')
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, SPINE_W, SPINE_H)

  // Top accent bar
  ctx.fillStyle = book.accent
  ctx.fillRect(0, 0, SPINE_W, 24)

  // Volume circle badge near top
  ctx.fillStyle = book.accent
  ctx.beginPath()
  ctx.arc(SPINE_W / 2, 82, 30, 0, Math.PI * 2)
  ctx.fill()
  ctx.fillStyle = '#09090b'
  ctx.font = '900 28px "Inter", sans-serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(book.volumeNumber, SPINE_W / 2, 83)

  // Vertical title (CJK stacked cleanly!)
  ctx.fillStyle = isLight ? '#18181b' : '#f8fafc'
  const chars = [...book.title]
  const maxChars = Math.min(chars.length, 10)
  const charSize = maxChars <= 5 ? 46 : maxChars <= 7 ? 38 : 30
  ctx.font = `900 ${charSize}px "Noto Sans SC", "Microsoft YaHei", sans-serif`
  const startY = 178
  const stepY = charSize * 1.18
  for (let i = 0; i < maxChars; i += 1) {
    ctx.fillText(chars[i], SPINE_W / 2, startY + i * stepY)
  }

  // Author rotated or short tag above obi
  ctx.save()
  ctx.fillStyle = isLight ? 'rgba(24,24,27,0.7)' : book.secondaryAccent
  ctx.translate(SPINE_W / 2, SPINE_H - 220)
  ctx.rotate(Math.PI / 2)
  ctx.font = '600 18px "Noto Sans SC", "Microsoft YaHei", sans-serif'
  ctx.textAlign = 'center'
  ctx.fillText(book.author, 0, 0, 150)
  ctx.restore()

  // Obi continuation strip at bottom
  const obiY = SPINE_H - 138
  ctx.fillStyle = isLight ? '#18181b' : 'rgba(250, 248, 244, 0.96)'
  ctx.fillRect(0, obiY, SPINE_W, 112)
  ctx.fillStyle = book.accent
  ctx.fillRect(0, obiY, SPINE_W, 8)
  ctx.fillStyle = isLight ? '#f4f4f5' : '#18181b'
  ctx.font = '800 18px "Inter", sans-serif'
  ctx.fillText('MP', SPINE_W / 2, obiY + 46)
  ctx.font = '700 13px "Inter", sans-serif'
  ctx.fillStyle = book.accent
  ctx.fillText(book.volumeLabel, SPINE_W / 2, obiY + 76)

  drawPaperGrain(ctx, SPINE_W, SPINE_H, hashString(book.id) + 17, 0.035)
  return canvas
}

export function generateBackCoverCanvas(book: ShelfBookData): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(BACK_W, BACK_H)
  const isLight = book.artKind === 'bamboo'

  const grad = ctx.createLinearGradient(0, 0, BACK_W, BACK_H)
  grad.addColorStop(0, isLight ? '#ece5d6' : book.bgPrimary)
  grad.addColorStop(1, isLight ? '#ddd4c3' : '#090a10')
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, BACK_W, BACK_H)

  // Subtle decorative emblem
  ctx.strokeStyle = isLight ? 'rgba(24,24,27,0.14)' : 'rgba(255,255,255,0.12)'
  ctx.lineWidth = 2
  ctx.beginPath()
  ctx.arc(BACK_W / 2, BACK_H * 0.32, 110, 0, Math.PI * 2)
  ctx.stroke()

  ctx.fillStyle = book.accent
  ctx.font = '900 40px "Noto Sans SC", "Microsoft YaHei", sans-serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(book.title.slice(0, 2), BACK_W / 2, BACK_H * 0.32)

  // Synopsis lines
  ctx.fillStyle = isLight ? '#27272a' : 'rgba(248,250,252,0.78)'
  ctx.font = '500 22px "Noto Sans SC", "Microsoft YaHei", sans-serif'
  ctx.textAlign = 'left'
  const words = [...book.summary]
  let line = ''
  let y = BACK_H * 0.54
  for (const ch of words) {
    if (ctx.measureText(line + ch).width > BACK_W - 120) {
      ctx.fillText(line, 60, y)
      line = ch
      y += 34
      if (y > BACK_H * 0.72) break
    } else {
      line += ch
    }
  }
  if (line && y <= BACK_H * 0.72) ctx.fillText(line, 60, y)

  // Barcode box bottom-right
  const bx = BACK_W - 210
  const by = BACK_H - 110
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(bx, by, 160, 74)
  ctx.fillStyle = '#111827'
  const rand = mulberry32(hashString(book.id) + 99)
  let xx = bx + 12
  while (xx < bx + 148) {
    const bw = rand() > 0.5 ? 2 : 4
    ctx.fillRect(xx, by + 10, bw, 42)
    xx += bw + (rand() > 0.45 ? 3 : 5)
  }
  ctx.font = '600 11px monospace'
  ctx.textAlign = 'center'
  ctx.fillText(`ISBN 978-4-${String(hashString(book.id)).slice(0, 6)}`, bx + 80, by + 64)

  drawPaperGrain(ctx, BACK_W, BACK_H, hashString(book.id) + 41, 0.03)
  return canvas
}

export function generatePaperEdgeCanvas(isTop = false): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(isTop ? 256 : 128, isTop ? 128 : 512)
  ctx.fillStyle = '#ebe4d5'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  const rand = mulberry32(isTop ? 1234 : 5678)

  if (isTop) {
    for (let y = 0; y < canvas.height; y += 2) {
      const shade = 206 + Math.floor(rand() * 34)
      ctx.fillStyle = `rgb(${shade},${shade - 6},${shade - 16})`
      ctx.fillRect(0, y, canvas.width, 1.5)
    }
  } else {
    for (let x = 0; x < canvas.width; x += 2) {
      const shade = 208 + Math.floor(rand() * 34)
      ctx.fillStyle = `rgb(${shade},${shade - 7},${shade - 17})`
      ctx.fillRect(x, 0, 1.5, canvas.height)
    }
  }
  return canvas
}

/** 合成真实后端封面到高质感单行本贴图上，并提取主色调 */
export function drawRealImageOnFrontCover(
  canvas: HTMLCanvasElement,
  img: HTMLImageElement,
  book: ShelfBookData,
): string | null {
  const ctx = canvas.getContext('2d')
  if (!ctx) return null

  const iw = img.naturalWidth || img.width
  const ih = img.naturalHeight || img.height
  if (!iw || !ih) return null

  // Cover-fit crop
  const scale = Math.max(FRONT_W / iw, FRONT_H / ih)
  const dw = iw * scale
  const dh = ih * scale
  const dx = (FRONT_W - dw) / 2
  const dy = (FRONT_H - dh) / 2

  ctx.clearRect(0, 0, FRONT_W, FRONT_H)
  ctx.drawImage(img, dx, dy, dw, dh)

  // Extract dominant saturated accent color from downsampled cover
  let extractedAccent: string | null = null
  try {
    const sample = document.createElement('canvas')
    sample.width = 24
    sample.height = 32
    const sctx = sample.getContext('2d')
    if (sctx) {
      sctx.drawImage(img, 0, 0, 24, 32)
      const data = sctx.getImageData(0, 0, 24, 32).data
      let bestScore = -1
      let rBest = 141
      let gBest = 81
      let bBest = 249
      for (let i = 0; i < data.length; i += 4) {
        const r = data[i]
        const g = data[i + 1]
        const b = data[i + 2]
        const max = Math.max(r, g, b)
        const min = Math.min(r, g, b)
        const sat = max === 0 ? 0 : (max - min) / max
        const lum = (max + min) / 510
        const score = sat * (1 - Math.abs(lum - 0.56) * 1.4)
        if (score > bestScore) {
          bestScore = score
          rBest = r
          gBest = g
          bBest = b
        }
      }
      extractedAccent = `#${[rBest, gBest, bBest].map(v => v.toString(16).padStart(2, '0')).join('')}`
    }
  } catch {
    extractedAccent = null
  }

  const accent = extractedAccent || book.accent

  // Spine hinge shading
  const hinge = ctx.createLinearGradient(0, 0, 34, 0)
  hinge.addColorStop(0, 'rgba(0,0,0,0.42)')
  hinge.addColorStop(0.28, 'rgba(255,255,255,0.12)')
  hinge.addColorStop(1, 'rgba(0,0,0,0)')
  ctx.fillStyle = hinge
  ctx.fillRect(0, 0, 34, FRONT_H)

  // Minimal translucent bottom gradient so title remains legible without obscuring art
  const scrim = ctx.createLinearGradient(0, FRONT_H - 180, 0, FRONT_H)
  scrim.addColorStop(0, 'rgba(0,0,0,0)')
  scrim.addColorStop(0.55, 'rgba(0,0,0,0.48)')
  scrim.addColorStop(1, 'rgba(0,0,0,0.82)')
  ctx.fillStyle = scrim
  ctx.fillRect(0, FRONT_H - 180, FRONT_W, 180)

  // Accent hairline top & bottom badge
  ctx.fillStyle = accent
  ctx.fillRect(0, FRONT_H - 6, FRONT_W, 6)

  ctx.save()
  const label = book.volumeLabel
  ctx.font = '800 18px "Inter", "Noto Sans SC", sans-serif'
  const pillW = Math.max(88, ctx.measureText(label).width + 26)
  ctx.fillStyle = 'rgba(10,12,18,0.78)'
  ctx.beginPath()
  ctx.roundRect(FRONT_W - pillW - 22, 22, pillW, 34, 17)
  ctx.fill()
  ctx.strokeStyle = accent
  ctx.lineWidth = 2
  ctx.stroke()
  ctx.fillStyle = '#ffffff'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(label, FRONT_W - pillW / 2 - 22, 40)

  ctx.fillStyle = '#ffffff'
  ctx.font = '800 32px "Noto Sans SC", "Microsoft YaHei", sans-serif'
  ctx.textAlign = 'left'
  ctx.textBaseline = 'alphabetic'
  ctx.fillText(book.title, 26, FRONT_H - 34, FRONT_W - 52)
  ctx.restore()

  ctx.strokeStyle = 'rgba(255,255,255,0.2)'
  ctx.lineWidth = 3
  ctx.strokeRect(1.5, 1.5, FRONT_W - 3, FRONT_H - 3)

  return extractedAccent
}

/** 四边可裁去的比例，取值 0 到 1。 */
export interface Margins {
  left: number
  top: number
  right: number
  bottom: number
}

const SAMPLE_WIDTH = 220
/** 单边最多裁去四分之一，避免把大面积留白的画面裁坏。 */
const MAX_MARGIN = 0.25
/** 保留少量边距，防止网点和细线贴边。 */
const PADDING = 0.008
const MIN_GAIN = 0.03
const BLANK_RATIO = 0.995
const TOLERANCE = 28
/** iOS 画布上限约 1600 万像素，超出时保留原图。 */
const MAX_PIXELS = 16_000_000

/** 每一边独立判断底色，只认接近纯白或纯黑的连续空白行列。 */
export function findMargins(data: Uint8ClampedArray, width: number, height: number): Margins {
  const light = (x: number, y: number) => {
    const i = (y * width + x) * 4
    return data[i] * 0.299 + data[i + 1] * 0.587 + data[i + 2] * 0.114
  }
  function scan(lines: number, span: number, at: (line: number, offset: number) => number) {
    let sum = 0
    for (let i = 0; i < span; i++) sum += at(0, i)
    const mean = sum / span
    const base = mean >= 235 ? 255 : mean <= 20 ? 0 : undefined
    if (base === undefined) return 0
    const limit = Math.floor(lines * MAX_MARGIN)
    let line = 0
    for (; line < limit; line++) {
      let blank = 0
      for (let i = 0; i < span; i++) if (Math.abs(at(line, i) - base) <= TOLERANCE) blank++
      if (blank / span < BLANK_RATIO) break
    }
    return Math.max(0, line / lines - PADDING)
  }
  return {
    left: scan(width, height, (x, y) => light(x, y)),
    right: scan(width, height, (x, y) => light(width - 1 - x, y)),
    top: scan(height, width, (y, x) => light(x, y)),
    bottom: scan(height, width, (y, x) => light(x, height - 1 - y)),
  }
}

/** 返回裁边后的对象地址；没有明显边距或浏览器无法处理时返回 undefined，由调用方释放地址。 */
export async function cropImage(image: HTMLImageElement): Promise<string | undefined> {
  const { naturalWidth: width, naturalHeight: height } = image
  if (!width || !height || width * height > MAX_PIXELS) return undefined
  try {
    const scale = Math.min(1, SAMPLE_WIDTH / width)
    const sample = document.createElement('canvas')
    sample.width = Math.max(1, Math.round(width * scale))
    sample.height = Math.max(1, Math.round(height * scale))
    const probe = sample.getContext('2d', { willReadFrequently: true })
    if (!probe) return undefined
    probe.drawImage(image, 0, 0, sample.width, sample.height)
    const { data } = probe.getImageData(0, 0, sample.width, sample.height)
    const margin = findMargins(data, sample.width, sample.height)
    if (margin.left + margin.right < MIN_GAIN && margin.top + margin.bottom < MIN_GAIN) return undefined
    const x = Math.round(width * margin.left)
    const y = Math.round(height * margin.top)
    const output = document.createElement('canvas')
    output.width = width - x - Math.round(width * margin.right)
    output.height = height - y - Math.round(height * margin.bottom)
    const context = output.getContext('2d')
    if (!context) return undefined
    context.drawImage(image, x, y, output.width, output.height, 0, 0, output.width, output.height)
    const blob = await new Promise<Blob | null>(resolve => output.toBlob(resolve, 'image/jpeg', 0.93))
    return blob ? URL.createObjectURL(blob) : undefined
  } catch {
    return undefined
  }
}

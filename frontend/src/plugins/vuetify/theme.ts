import { getGlassThemePalette } from '@/utils/themePalette'
import type { VuetifyOptions } from 'vuetify'

/** 界面固定使用 plain；glass 已停用，仅为仍按名称引用它的插件保留同色定义。 */
const theme: VuetifyOptions['theme'] = {
  defaultTheme: 'plain',
  themes: { glass: getGlassThemePalette(), plain: getGlassThemePalette() },
}

export default theme

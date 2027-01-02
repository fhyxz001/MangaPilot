# MangaPilot 视觉设计

改动用户看得到的界面之前先读本文。这里记录 MangaPilot v3 前端的视觉方向、全局设计令牌与七类业务表面的统一规范，令牌真值定义在 `src/styles/tokens.scss`、`src/styles/manga-theme.scss`、`src/utils/themePalette.ts` 与 `tailwind.config.js`，本文说明每个令牌用在哪里、为什么这样定。

## 方向

MangaPilot 同时承载影视海报浏览与全天候自动化运维。封面、海报与剧照负责视觉温度，导航、管理卡片、表格与表单保持安静克制，靠表面明度阶梯、留白与细线分组。界面本身只用纸色与墨色，彩色只留给错误与警告，让用户一眼看到颜色就知道哪里需要处理。

界面只有「纸墨」一套主题（`data-theme="plain"`），支持浅色、深色与跟随系统，原来的玻璃主题已停用。网页端、独立 PWA 与移动端原生套壳共用同一套页面令牌与卡片结构，原生套壳只接管系统顶栏、底部标签栏、操作菜单与弹出层容器，不在业务组件里分支第二套视觉样式。

## 令牌

全局令牌统一在 `src/styles/tokens.scss` 定义，并映射到 `tailwind.config.js` 的语义类名（`bg-background`、`bg-card`、`bg-muted`、`text-foreground`、`text-muted-foreground`、`text-faint`、`border-border`）。新增或修改组件一律消费语义令牌类或 `--mp-*` 变量，不在业务组件里硬编码十六进制色值、Tailwind 静态灰阶（如 `text-gray-200`、`bg-gray-800`）或脱离影像底图的 `text-white`。

| 令牌 | 浅色 | 深色 | 用在 |
| --- | --- | --- | --- |
| `background`（`--mp-bg`） | `#F6F6F3` | `#151515` | 页面画布底 |
| `surface` / `card`（`--mp-card`，同 `--mp-paper`） | `#FFFFFD` | `#222222` | 卡片、列表面板、菜单与弹窗 |
| `muted`（`--mp-muted`） | `#E4E4E2` | `#383838` | 卡片内部的嵌套分组衬底 |
| `reading-surface`（`--mp-reading-surface`） | 复用 `--mp-muted` | 复用 `--mp-muted` | 紧凑页签栏、插件动态表单与读数胶囊 |
| `foreground`（`--mp-fg`，同 `--mp-ink`） | `#141414` | `#F2F2F2` | 标题、正文、线条与实底 |
| `muted-foreground`（`--mp-muted-fg`） | `#525252` | `#BBBBBB` | 简介、副标题、表单说明与次要统计 |
| `faint`（`--mp-faint`） | 墨色 46% | 墨色 46% | 占位文字与非关键元信息 |
| `on-media` / `media-scrim` | `#F8FAFC` / 深色渐变遮罩 | 同浅色 | 仅用于压在海报、剧照或截图上的文字与遮罩，不随明暗反转 |
| `filter-pill`（`--mp-filter-pill-*`） | `#FFFFFF` | `#17181C` | 探索与订阅筛选轨道内的胶囊与评分舱 |
| `primary` / `success` / `info` | 墨色 | 墨色 | 主操作、选中态、正常与中性状态，靠图标、文字和线条区分 |
| `destructive` / `error`（`--mp-danger`） | 朱红 `#A83226` | `#F08070` | 错误、失败、删除与卸载，浅底用 `--mp-danger-soft` |
| `warning`（`--mp-warn`） | 赭黄 `#8A5A0C` | `#E2B258` | 需要注意，浅底用 `--mp-warn-soft` |
| `border` / `border-subtle` / `input` | 深墨 8% / 5% / 14% | 纯白 8% / 5.5% / 14% | 内部分隔线与轻量描边；主要边框用 `--mp-frame-border` 与 `--mp-thin-border` |
| `ring`（`--mp-ring`） | 墨色 68% | 墨色 68% | 键盘可见焦点环 |
| `bottom-clearance`（`--mp-bottom-clearance`） | 按壳模式计算 | 按壳模式计算 | 列表底部避让高度，适配悬浮按钮、PWA 底部导航栏与系统安全区 |

## 主题与颜色

- 明暗模式提供浅色、深色与跟随系统三项，在「主题定制」抽屉里切换。用户选的主题色只影响图表等直接读取 Vuetify 色板的位置，界面控件统一用墨色。
- 层次靠线条、印刷网点（`--mp-tone*`）、斜线（`--mp-hatch-*`）和硬边偏移投影表达。卡片、按钮与输入框固定直角，不用模糊、渐变光晕和大范围柔影，压在内容上方的顶栏渐隐与底部悬浮导航除外。
- 彩色只有两种：错误与删除用朱红，警告用赭黄。下载箭头、分类图标、图表配色这类装饰一律用墨色，不借用 `error` / `warning`。
- 不能只靠颜色传达状态：错误与警告同时要有图标或文字，提示条分别用实线和双线左边框区分，正文保持墨色。
- 组件用 `color="error"` / `color="warning"`、`text-error` / `text-warning` 或 `--mp-danger*` / `--mp-warn*`，不要写死色值。两种颜色的文字在纸底上的对比度不低于 4.5:1。

## 字体与数字

- 界面字体使用 `Inter`，中文依次回落到苹方、冬青黑、思源黑体与微软雅黑。正文开启 `text-wrap: pretty`，标题开启 `text-wrap: balance`。
- 根节点 `html` 保持 `font-size: 100%`（跟随浏览器与操作系统字号缩放），全站字号与可缩放 UI 元素（按钮、输入框、胶囊、图标、圆角、表格行高、卡片尺寸）一律基于 `rem` 派生，严禁写死固定 `px` 字号或随意发明零散字号。字号只用 `--mp-text-*`（或对应的 `text-mp-*` 类名），`clamp()` 流式标题、图标、Logo 与装饰数字除外。
- 字重控制在 `400`（正文）、`500`（标签与次级操作）、`600`（卡片标题与核心指标），不用粗重字重堆砌层级，字间距保持 `0`。
- 全站所有页面与组件统一从 `src/styles/tokens.scss` 定义的九档语义字号序列（同步映射为 `tailwind.config.js` 的 `text-mp-*` 类名与 Vuetify `$typography`）中选取，最低可读字号不得低于 `--mp-text-micro`（`0.6875rem` / `11px`）：

| 令牌（`tokens.scss`）  | Tailwind 类名        | 缩放值（`rem`） | 16px 基准 | 适用场景                                                         |
| ---------------------- | -------------------- | --------------- | --------- | ---------------------------------------------------------------- |
| `--mp-text-micro`      | `text-mp-micro`      | `0.6875rem`     | `11px`    | 最弱角标、微型计数、海报顶角徽标、代码标识（可读下限）           |
| `--mp-text-caption`    | `text-mp-caption`    | `0.75rem`       | `12px`    | 辅助说明、表头、时间戳、紧凑元信息、状态胶囊、日历卡片副行       |
| `--mp-text-subbody`    | `text-mp-subbody`    | `0.8125rem`     | `13px`    | 筛选胶囊、卡片简介、高密度列表次要文本、提示标题、日志行         |
| `--mp-text-body`       | `text-mp-body`       | `0.875rem`      | `14px`    | 全站默认正文、表格与列表主文字、按钮、表单输入、日历卡片主标题   |
| `--mp-text-title`      | `text-mp-title`      | `1rem`          | `16px`    | 卡片主标题、设置行标题、折叠面板标题、弹窗副标题                 |
| `--mp-text-heading`    | `text-mp-heading`    | `1.125rem`      | `18px`    | 区块/分组标题、弹窗主标题、抽屉子标题、中等统计指标              |
| `--mp-text-page-title` | `text-mp-page-title` | `1.25rem`       | `20px`    | 页面与工具栏主标题、日历月份标题、滑块栏标题（移动端）、核心指标 |
| `--mp-text-display`    | `text-mp-display`    | `1.5rem`        | `24px`    | 展示级大标题、滑块栏标题（桌面端）、登录欢迎标题、关键 KPI 数字  |
| `--mp-text-hero`       | `text-mp-hero`       | `2rem`          | `32px`    | 媒体/音乐详情页桌面 Hero 主标题、首页推荐横幅、大号空态文字      |

- 图标尺寸同步从 `--mp-icon-xs`（`0.875rem`）、`--mp-icon-sm`（`1rem`）、`--mp-icon-md`（`1.25rem`）、`--mp-icon-lg`（`1.5rem`）、`--mp-icon-xl`（`1.75rem`）序列中选取。
- 所有版本号、下载次数、评分、速率、文件体积与统计计数一律挂载 `.num`（`font-variant-numeric: tabular-nums`），保证上下对齐且刷新不跳动。

## 七类表面原型

全站页面与 32 类业务卡片统一归入七种表面原型，后续新增或调优页面必须复用对应原型，不在全局主题文件里追加私有选择器

1. **海报与封面媒体卡**（`MediaCard`、`PosterCard`、`BackdropCard`、`PlayingBackdropCard` 等全铺实图卡；双栏横向信息卡 `MusicCard` 沿用常规一级 `card` 表面） 实图底部叠 `media-scrim` 渐变遮罩，文字固定使用 `on-media`。
2. **影像底图运维卡**（`SubscribeCard`、`DownloadingCard`、`LibraryCard` 等） 剧照加载成功时走 `media-scrim`、`on-media` 与深色镜头徽标，未加载或无图态回退到标准 `card` 与语义前景。
3. **品牌色与全彩主题卡**（`PluginCard`、`PluginAppCard`、`WorkflowTaskCard`、`WorkflowShareCard`） 插件卡保持整卡纸底，创作者铭牌栏靠留白与字阶分层；无图标的工作流双卡采用饱满彩色渐变卡身配 `on-media` 浅白文字。
4. **彩色配置摘要卡**（存储、下载器、媒体服务器、通知、规则组卡片） 沿用 `.app-card-colorful` 紧凑摘要骨架与统一内边距。
5. **高密度工作台与资源面板**（资源搜索种子行、整理历史、文件浏览、日志、缓存） 面板外框复用 `card`，工具栏与表头复用 `muted`，种子属性标签统一消费语义柔和胶囊（`*-soft` 与 `*-border`），不硬编码实底彩色色块。
6. **分组设置卡片**（各系统设置页与 `.app-grouped-list`） 桌面端使用标准 `card` 表面与内部分隔线，移动端小屏表单行使用 `.app-responsive-input` 左说明右控件紧凑排版。
7. **弹出层与浮动导航**（对话框、底部抽屉、菜单、快捷面板、悬浮按钮） 统一使用纸底、墨线边框、硬边投影与 `--mp-ring` 焦点环。

## 验收

凡涉及布局、令牌、主题或卡片交互的改动，在完成类型检查、代码规范检查与受影响单测后，必须在真实浏览器中同时核验桌面宽度与手机宽度，并覆盖浅色与深色两组状态，确认无文字隐身、无截断吞字、无圆角撞边且底部最后一张卡片不被悬浮栏遮挡。

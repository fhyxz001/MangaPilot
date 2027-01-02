# UI 收敛设计与变更说明（Issues #35 / #36 / #37）

## 1. 管理入口收敛与命名统一（#37）

- **损坏文件命名统一**：全站将「坏包」统一为「损坏文件」（`api/manga.ts` `availabilityLabels.corrupt`、`pages/manga/index.vue`、`pages/manga/detail.vue`、`components/manga/SmartShelves.vue`、`components/manga/LibraryHealth.vue`、`pages/manga/manage.vue`）。
- **入口分工**：
  - `库设置`：集中于 `/setting`（`library` / `doujin` / `ai` / `mcp` / `reading` / `site` / `search` / `system`）。
  - `管理工具`：集中于 `/manga/manage`（`health` 待处理事项 / `stats` 书库统计 / `collection` 封面与备份 / `identify` 辅助识别）。
  - `队列与临时工作台`：`/manga?tab=review|corrupt|duplicates|tasks`（通过 `manage.vue`「全库任务」进入，名称与队列页保持一致）。

## 2. 左侧菜单遗产项评估结论（#37）

当前左菜单中与漫画主线弱相关的 4 项 MoviePilot 遗产：

| 菜单项 | 路由 | 建议去留 | 理由 |
| --- | --- | --- | --- |
| 资源搜索 | `/resource` | 保留并收敛 | 详情页「查找资源」、缺卷补齐与探索页「搜索该漫画资源」仍强依赖此页；后续与顶栏搜索合并为单框范围切换。 |
| 下载管理 | `/downloading` | 移入「更多 / 系统」 | 仅追更自动提交或资源下载后低频查看进度，不必占用主导航首屏。 |
| 文件管理 | `/filemanager` | 移入「系统工具」 | 与「书库管理 → 批量整理」职责重叠，主要供管理员兜底排障。 |
| 站点管理 | `/site` | 移入「设置 → 站点」 | 属低频系统配置，与漫画阅读无日常交互。 |

本轮保持现有路由与权限门控不变，避免破坏已有用户书签和权限测试；菜单归组调整可在后续版本配合导航重排落地。

## 3. 搜索入口收敛设计说明（#37，后续独立迭代）

当前存在顶栏全局搜索（`SearchBarDialog`）、本地书架搜索、全部书架搜索、同人志语法搜索、115 索引搜索、Suwayomi 在线检索与资源搜索。建议收敛方案：

1. 顶栏统一搜索框支持范围胶囊切换：`本地书架` / `115 云` / `同人志` / `Suwayomi` / `外部资源`。
2. 各页面保留轻量级「当前列表过滤」输入，不重复构建完整搜索弹窗。
3. URL 查询参数统一为 `q` 与 `scope`，便于浏览器后退与分享。

## 4. 弹窗与 `window.confirm` 处理说明（#35）

- 已将 **Suwayomi 详情** 拆分为独立页面路由：`/manga/suwayomi/detail?id=`。在线章节使用主阅读器 `/manga/reader?source=suwayomi&cid=&id=`，旧地址 `/manga/suwayomi/reader` 自动跳转。
- 已将 **同人志作品详情** 拆分为独立页面路由：`/manga/doujin/detail?id=`。
- 全仓 **21 处 `window.confirm` 已清零**，漫画范围与 AI 设置全部改为按钮二次确认或页内确认条。
- 旧业务弹窗残留清单（非漫画主线，暂保留并记录后续治理）：
  - `components/dialog/ChannelRuleDialog.vue`（外层嵌套 `ChannelRuleFilterDialog` 与规则编辑弹窗）
  - `components/dialog/NotificationRuleDialog.vue`（外层嵌套 `ChannelRuleFilterDialog` 与规则编辑弹窗）
  - `components/dialog/SiteResourceDialog.vue`（外层嵌套 `AddDownloadDialog`）
  - `components/dialog/AboutDialog.vue`（外层嵌套更新日志弹窗）

## 5. `VAlert` 与文案瘦身（#36）

- 漫画与探索范围 `VAlert` 数量从 **82 处降至 61 处**；移除了纯提示型 `info` / `success` 框，保留 `warning` / `error` 以及必要安全/风险提示（MCP 一次性令牌与读写风险、OPDS 令牌与 HTTPS 提示、删除/归档/合并不可逆提示、EH 刮削发送范围说明）。
- 已清理 `ClassificationRules.vue` 与 `MangaMcpSettings.vue` 的 `primary` 左边框，以及 `styles/common.scss` 中 Toast 的 135° 彩色渐变底与 `primary` 左边框。
- 已删除 `locales/zh-CN.ts` 死文案 `login.tagline`（「你的智能影视媒体库」）及同义反复副标题，并将 `annualReport.automation.subtitle` 改写为平实中文。
- 已移除 `AccountSettingSystem.vue`、`AccountSettingSite.vue`、`AccountSettingSearch.vue`、`LibrarySettings.vue`、`DoujinEhSettings.vue`、`cloud115.vue` 中的常驻 `persistent-hint`，改为聚焦时按需展示。

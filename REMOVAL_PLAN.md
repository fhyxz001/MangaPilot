# MangaPilot 第一批去除计划

> 目标：MangaPilot v3 → 漫画版 MangaPilot。第一步去掉：作者认证、插件、订阅、电影、电视剧、音乐、工作流、日历、媒体整理。
> 基线 HEAD：backend `0c67650d6bacf1623ac8bc3c9e86fccb2d3a2dfa`（v3），frontend `0ce86b6045f13f6af695f3490b41af65e7fbee35`（v3）。不 commit、不 push，改动留工作区，可用 git checkout 回滚。
> 后端约 1305 个 .py / 54 万行，分层 `api → application → chain/domain` + `startup/composition` 组合根 + `runtime/extensions`（宿主模块/插件双运行时）。**先摘路由/调度/组合根，再删业务，最后删模型**，直接删目录必爆 import。

## 口径决定（本批执行口径，待主人复核项见末尾）

- **保留**：系统设置、下载器管理、存储/文件管理、通知、日志、仪表盘骨架、站点管理（最小骨架：CRUD+Cookie+连通测试+索引器，摘插件刷新/订阅连带/音乐过滤）。
- **保留骨架**：站点资源搜索（后端 `search.py/torrent.py/rule.py`、前端 `/resource`）——漫画下载入口；`history` 的下载历史部分；`message/webhook`；`github` 主路由（仓库/Release 查询）。
- **认证**：默认管理员桩。后端在依赖函数内部短路（485 处 Depends 不逐个改）：`verify_token` 返回固定管理员 payload，`get_current_user` 返回固定管理员（id=1, name=admin, is_superuser=True, 全权限），权限工厂全部放行；只保留 `GET /user/current`。前端 auth/user store 改桩（superUser=true 全权限），去守卫/登录页/初始化页，401 不再跳登录。**无鉴权，只能本机/内网部署。**
- **灰区先摘路由、代码保留待决定**：Agent/MCP/LLM（后端 `app/agent/`、`agent/mcp/mcpkey/openai/anthropic/llm` endpoint，前端 agent 组件/store、设置页 Agent 区块）。其对已删功能的 import 可能悬空，列遗留问题。
- **前端连带删**：`/user` 用户管理、`/apps` 应用中心、年度报告（去认证后无存在意义）。
- **数据库**：漫画版视为新产品，重置 Alembic 基线（清空 `database/versions/` 历史迁移，保留 env 脚手架），不兼容旧 MangaPilot 库。删 model 同步删 `db/models/__init__.py:_MODEL_EXPORTS`、`oper/`、`adapters/`。

## 后端去除映射

### 认证
- 路由摘除：`login.py`(/login)、`auth.py`(/auth)、`mfa.py`(/mfa)、`authorization.py`(/authorization)、`github.py` 的 initialization_router；`user.py` 只留 `/user/current`。
- 短路：`app/adapters/web/security/access.py`、`app/api/dependencies/auth.py`；`startup/composition/security.py` 改固定 payload 或删注册。
- 删：`application/security/{auth,user,passkey,otp,twofactor,token,userconfig,authorization}.py`（**保留**同目录 cookie/url/image/secrets/address/throttle——站点/图片代理在用）、`chain/user.py`、`application/github_auth.py`、schemas `{user,token,mfa,authorization}`、`user_auth` 定时 job。
- 模型：`models/{user,userconfig,passkey,authorization}` + oper/adapters；注意 webpush/widget/mcpkey 的 `ForeignKey("user.id")`——webpush 随通知保留，其 FK 改为无 FK 的 user_id 常量列或保留 user 表桩，执行时选改动小者并注明。
- `domain/authorization.py` 权限表：先保留文件、权限判定恒真（前端菜单过滤依赖权限字段），二阶段再删。

### 插件
- 路由摘除：`plugin/pluginclone/plugininstance/pluginloglevel/plugintarget/pluginfolder` 全部 `/plugin`；factory 动态插件路由注册 `configure_plugin_routes`。
- 删：`application/plugin/`、`runtime/extensions/plugin/`、`sdk/plugin/`+`sdk/_legacy/`、`db/plugin/`、`adapters/{system/plugin,web/plugin,external/plugin}/`、`domain/plugin.py`、`api/dependencies/plugin.py`、`startup/composition/plugin.py`、`startup/initializers/plugins.py`、`application/messaging/plugin.py`、schemas/plugin、事件 Plugin*、`plugin_market_refresh` job + `init_plugin_jobs`、`command.py` 插件命令。
- 解耦：`chain/base.py` pluginmanager/execute_plugin_modules 给空桩（dispatcher 返回空）；`site.py` 插件刷新摘除；`system.py` 插件市场同步摘除；通知模板插件类型摘除。**宿主模块运行时 `runtime/extensions/module/` 保留**（下载器/通知/存储靠它）。
- 模型：`models/{plugindata,pluginidentity,plugininstallation,plugininstance}` + oper/adapters。

### 订阅（含日历）
- 路由摘除：`subscribe/subexecution/submaintenance`(/subscribe，含 calendar/share/follow/popular)。
- 删：`chain/subscribe/`、`application/subscription/`、`api/dependencies/subscription.py`、`startup/composition/subscription.py`、`application/messaging/subscribe.py`、schemas `{subscribe,calendar}`、7 个 subscribe_* 定时 job、`command.py` 订阅命令。
- 解耦：`application/site/mutation.py` 删站点连带删订阅摘除；`chain/torrents.py` 订阅候选/刷新摘除；下载订阅治理摘除。`application/rss.py` 站点也用，保留。
- 模型：`models/{subscribe,subscribeactivity,subscribehistory,subscriptionsearch}` + oper/adapters。
- 日历无独立模块，随订阅消失（另 `recommend:/bangumi_calendar` 随影视删）。

### 电影/电视剧（影视媒体）
- 路由摘除：`media/classification/tmdb/douban/bangumi/anilist/discover/recommend/mediaserver/danmaku/annualreport`、`api/servarr.py`(/api/v3)。`search.py` 保留骨架（摘字幕/媒体识别分支）。
- 删：`chain/media/`、`chain/{tmdb,tvdb,douban,bangumi,anilist,recommend,mediaserver,scraping}.py`、`application/{classification/,mediaserver.py,mediaserverfavorite.py,recognition.py,playback.py,danmaku.py,localrefresh.py,localwatch.py}`、`startup/composition/{classification,enrichment}.py`、modules 识别源 `{themoviedb,thetvdb,douban,bangumi,anilist,imdb,fanart}` 与媒体服务器 `{emby,jellyfin,plex,trimemedia,ugreen,zspace,vyo,localmedia}`、`_base/{media,mediaserver,embybrowse,plexbrowse}`、schemas `{media,tmdb,recommend,mediaserver,danmaku,category,mapping}`（media 身份类型如被下载引用则保留最小桩并注明）、`mediaserver_sync`/本地索引/`recommend_refresh`/`random_wallpager` job。
- 解耦（最重）：`download.py`/`chain/download/*` 的 MediaChain、媒体存在性检查、下载后整理改桩/删除，下载改通用种子任务；`storage.py` 手动整理/按路径识别摘除；`system.py` MediaChain/规则测试摘除（rule 保留则改桩）；`dashboard.py` 媒体统计改桩。
- 保留共享：`domain/context.py`、`domain/metainfo.py`（下载/站点共用）先保留，后续瘦身。
- 模型：`models/{mediaserver,mediaserverfavorite,searchsession}` + oper/adapters。

### 音乐
- 路由摘除：`music.py`(/music) 及 recommend/mediaserver/subscribe/download 里的音乐分支。
- 删：`chain/{_music,musicbrainz,acoustid,listenbrainz,lyrics,theaudiodb}.py`、`chain/music_interaction/`、`chain/{subscribe,transfer,search}/music.py`、`chain/media/album.py`、`application/music/`、`application/audio.py`、modules `{musicbrainz,theaudiodb,acoustid,listenbrainz,amll,lrclib,navidrome}`、`domain/{music.py,meta/metamusic.py}`、schemas/music、`models/musicartistalias`+oper/adapters。`MUSIC_ENABLE` 默认关。

### 工作流
- 路由摘除：`workflow.py`(/workflow)；lifecycle `init_workflow` 组件；scheduler `init_workflow_jobs`。
- 删：`app/workflow/`、`chain/workflow.py`、`application/workflow.py`、`api/dependencies/workflow.py`、`startup/initializers/workflow.py`、schemas/workflow、`models/workflow`+oper/adapters、EventType.WorkflowExecute。

### 媒体整理（Transfer）
- 路由摘除：`transfer.py`(/transfer)；`history.py` 整理历史部分（下载历史保留）；`dashboard:/transfer` 统计改桩；`transfer` 定时 job；`command.py:/transfer`。
- 删：`chain/transfer/`、`application/transfer/`、`app/monitor/`、schemas/transfer（`DownloaderTorrent` 被下载引用，迁移或保留该类）、`startup/initializers/{transfer,monitor}.py`。
- 拆：`modules/filemanager/` 保留 `storages/`（存储/文件管理依赖），删 `transhandler.py` 及整理入口。
- 模型：`models/{transferhistory,transferpending,transferexecutionstep,transfersettlementreceipt}` + oper/adapters。

### 后端共享/收尾
- `startup/composition/*`、`startup/initializers/*`、`startup/lifecycle/__init__.py` 组件表逐个摘已删功能装配。
- `scheduler/catalog.py`+`services.py` 摘已删 job 与 callable。
- `schemas/exports.py` 同步（删 schema 同步清单）；`api/deps.py`、`db/models/__init__.py` 清单同步。
- `schemas/types.py:EventType`、`schemas/event.py`、`runtime/event/contracts.py` 删已删功能事件。
- `runtime/config.py` 无用配置先保留不删（删配置易连带设置契约报错），标注二阶段清理。
- `tests/` 对应目录本批不动（1670 个测试文件，删功能后必然大面积失效，列遗留）。

## 前端去除映射

### 认证
- 改桩：`stores/user.ts`（superUser=true 全权限）、`stores/auth.ts`（token 占位、守卫不查）；`router/index.ts` 根重定向改 `/dashboard`，beforeEach 只留 service-status 兜底，删 requiresAuth/permission/music/mediaSource 分支；`api/index.ts` 401 改空操作/toast。
- 删：`pages/login.vue`、`pages/initialize.vue` 及路由、`components/auth/`、OTP/Passkey/UserAuth/VerifyPassword 对话框、`native-passkey/`+`native-passkey.html`+vite 入口、UserProfile logout 入口、`/user` 用户管理与 `views/user/`、`/apps` 应用中心。

### 插件
- 删页面/组件：`pages/plugin/`、`views/plugin/`、Plugin* 卡片与 14 个 Plugin*Dialog、`components/plugin-sdk/`、`layouts/default/components/QuickAccess.vue`、`components/render/`（确认无保留引用后）。
- 删运行时：`src/sdk/`、`src/plugin-shell/`+`plugin-shell.html`+`vite.plugin-shell.config.ts`、`utils/federation*.ts`、`pluginStyleGuard/pluginSidebarNav`、`stores/{pluginRuntime,pluginSidebarNav}`、`composables/usePlugin*.ts`+`useRecentPlugins/useRetryableRemoteComponent`、`api/plugin*.ts`、`api/index.ts` 的 pluginApi/window.MangaPilotAPI、`main.ts` 登录后 loadRemoteComponents、`App.vue` 插件预加载、DefaultLayout 插件侧栏追加、DashboardElement 远程组件加载。
- 构建层：`vite.config.ts` 去 federation 插件 + 清 manualChunks 写死的已删路径；`package.json` 去 predev/prebuild 插件钩子与 `@module-federation/*` 依赖。`utils/pluginIcon.ts` 被 AccountSettingNotification 引用，摘引用后删。

### 订阅（含日历）
- 删：路由 `/subscribe/{movie,tv,music}`、`/subscribe-share`、`/calendar`；`pages/subscribe/`、`views/subscribe/`（含 FullCalendarView）、Subscribe* 卡片/11 个对话框、`api/subscription.ts`、`composables/useMediaSubscribe.ts`、相关 utils、`views/setting/AccountSettingSubscribe.vue` + setting subscribe tab。`@fullcalendar/*` 依赖可去。

### 电影/电视剧/音乐
- 删路由：`/recommend /discover /browse /credits /person /media /media-library/* /search /music*`；菜单 recommend/explore/mediaInfo 项。
- 删：`pages/discover/`、`pages/media-library/`、`pages/music/`、`pages/native-search.vue`、`views/discover/` 整目录、仪表盘 Media* 组件、Media/Backdrop/Poster/Person/Library 等卡片、`components/slide/`、Media* 对话框、`components/classification/`（摘 AccountSettingDirectory 引用）、`components/music/`、Music* 卡片、`features/annual-report/`、`api/{mediaServer,mediaClassification*,localEpisodes}`、相关 composables/utils（`mediaId/localLibrary/musicFeature` 被保留壳引用，逐处摘引用后删）。
- 设置页摘区块：AccountSettingSystem 的 MediaServerCard/LocalLibrarySettings/TransferHistoryMaintenancePanel；AccountSettingClassification；各设置页 musicFeature import。AccountSettingSearch/Rule 本批保留（资源搜索骨架）。
- DashboardElement 注册表删 media 五项，保留 Analytics 本地注册表。

### 工作流
- 删：路由 `/workflow`、`pages/workflow.vue`、`views/workflow/`、`components/workflow/` 整目录、Workflow* 卡片/对话框、`composables/useWorkflowPreview.ts`、`@core/utils/workflow*.ts`、`@vue-flow/*` 依赖。

### 媒体整理
- 删：路由 `/history`（整理历史）、`pages/reorganize/history.vue`、`views/reorganize/TransferHistoryView.vue`、Transfer*/Reorganize 对话框、`components/system/TransferHistoryMaintenancePanel.vue`。**保留**同目录 `downloading.vue`、`filemanager.vue` 及对应 views。

### 前端共享/收尾
- 不动：`api/types.ts`（3321 行被 223 处引用）、`@core/@layouts`、`locales` 文案键（留着无害）、`utils/permission.ts`（靠 user 桩全权限）。
- 菜单：`router/i18n-menu.ts` 删待去菜单项/tabs，保持返回类型不变（DefaultLayout/Footer 依赖）。
- 连带删被删功能的 `__tests__`（共 458 个 spec 中对应部分）。
- `auto-imports.d.ts/components.d.ts` 为生成文件，构建刷新，勿手改。

## 执行顺序

1. 认证短路/改桩（前后端）→ 2. 菜单与路由瘦身 → 3. 叶子整块删（日历/工作流/订阅/媒体整理/音乐）→ 4. 电影电视剧 → 5. 插件（最深，最后）→ 6. 模型/事件/清单收尾、重置迁移基线。
每步验证：后端 `python -m compileall` + grep 已删模块残留 import；前端 grep 已删 view 残留引用，能 build 就 build。

## 待主人决定

- Agent/MCP/LLM 去留（本批摘路由、代码保留）。
- 资源搜索骨架是否保留（本批保留）。
- 后端 `runtime/config.py` 无用配置、`domain/authorization.py` 权限表、`api/types.ts` 无用类型：二阶段清理。
- tests 目录处置。
- 无鉴权部署范围（本机/内网；公网需至少加固定 API_TOKEN）。

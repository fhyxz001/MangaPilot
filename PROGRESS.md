# MangaPilot 改造进展记录

> 记录日期：2026-12-29。目标：把 MoviePilot v3 改造成漫画版 MangaPilot。
> 主人指令：先去掉作者认证、插件、订阅、电影、电视剧、音乐、工作流、日历、媒体整理；按理解删除代码，不需要构建和验证；保持现状，记录进展并推送。
> 去除映射与口径见 [REMOVAL_PLAN.md](REMOVAL_PLAN.md)。

## 基线与结构

- 上游：后端 `jxxghp/MoviePilot` v3 分支 `0c67650`（GPL-3.0），前端 `jxxghp/MoviePilot-Frontend` v3 分支 `0ce86b6`（MIT）。上游 LICENSE 均保留在 `backend/LICENSE`、`frontend/LICENSE`。
- 仓库结构：`backend/`（FastAPI/Python）、`frontend/`（Vue3/Vite）、`REMOVAL_PLAN.md`、`PROGRESS.md`。

## 已删除（第一批）

### 后端（删除约 658 个文件，git 变更约 798 项）
- **认证**：login/auth/mfa/authorization endpoint、security 业务（auth/user/passkey/otp/twofactor/token/userconfig/authorization）、chain/user、github_auth、相关 schema 与 user 等模型/oper/adapter、`user_auth` 调度。改为默认管理员桩：依赖函数内部短路恒返回管理员（id=1, name=admin, is_superuser），只保留 `GET /user/current`。webpush/widget/mcpkey 的 user FK 改为普通 user_id 列 default=1。**无鉴权，只能本机/内网部署。**
- **插件**：全部 plugin endpoint、`application/plugin/`、`runtime/extensions/plugin/`、`app/sdk/`、`db/plugin/`、三处 plugin adapter、factory 动态插件路由、插件调度/命令。ChainBase 插件调用改空桩。
- **订阅/日历**：subscribe 相关 endpoint、`chain/subscribe/`、`application/subscription/`、schemas、模型、调度与组合根装配。日历随订阅消失。
- **电影/电视剧**：media/tmdb/douban/bangumi/anilist/discover/recommend/mediaserver/danmaku/classification/annualreport endpoint、`/api/v3` servarr、chain/media 与识别源/媒体服务器 chain、识别源与媒体服务器 modules、相关 schema/模型。识别链改为空识别桩。
- **音乐**：music endpoint、音乐 chain/application/modules/domain/schema/模型。
- **工作流**：workflow endpoint、`app/workflow/`、chain/application workflow、模型/schema。
- **媒体整理**：transfer endpoint、`chain/transfer/`、`application/transfer/`、`app/monitor/`、整理模型/schema；`modules/filemanager/storages/` 保留。
- **数据库**：`database/versions/` 110 个历史迁移已清空（保留 env 脚手架），漫画版视为新产品、不兼容旧库；模型清单已同步到现存模型。
- 路由现只保留：`/user /site /message /webhook /search /history /rule /system /github /notification /widget /download /dashboard /storage /torrent`。Agent/MCP/LLM endpoint 文件保留但不挂载。

### 前端（删除 508 个文件、修改 54 个文件）
- **认证**：login/initialize 页面、用户管理、应用中心、年度报告、native-passkey、OTP/Passkey 等对话框。auth/user store 改管理员桩（superUser=true 全权限），路由根重定向 `/dashboard`，守卫只留 service-status 兜底，401 不跳登录。
- **插件**：pages/views plugin、plugin-sdk、sdk、plugin-shell、federation 运行时、usePlugin*、api/plugin*、QuickAccess；vite 去 federation，package.json 去插件钩子与 `@module-federation/*` 依赖。
- **订阅/日历**：pages/views subscribe（含 FullCalendarView）、AccountSettingSubscribe、api/subscription；去 `@fullcalendar/*`。
- **电影/电视剧/音乐**：discover/media-library/music 页面与 views、媒体/音乐卡片与对话框、classification、annual-report、相关 api/composables/utils；仪表盘只留本地 Analytics 注册表；设置页摘媒体服务器/分类/整理区块。
- **工作流**：pages/views/components workflow；去 `@vue-flow/*`。
- **媒体整理**：history 整理页、TransferHistoryView、Transfer*/Reorganize 对话框；保留 downloading/filemanager。
- 路由现只保留：dashboard / resource / downloading / site / setting / filemanager + service-status + 404。连带删除约 140 个已删功能测试文件。

## 保留骨架

系统设置、下载器管理、存储/文件管理、通知、日志（ShortcutBar 入口）、仪表盘骨架、站点管理（最小骨架）、站点资源搜索（后端 search/torrent/rule、前端 /resource）、下载历史、message/webhook、github 主路由、宿主模块运行时（下载器/通知/存储靠它）、`domain/context.py` 与 `metainfo.py`（已瘦身）、前端 `api/types.ts`/locales/@core/@layouts（未清理）。

## 未做构建验证（主人要求）

按主人 2026-12-29 指令「只需要按照自己理解删除代码，不需要构建和验证」，本批**未做构建验证**：后端未跑全量 compileall/import 主入口（本机 Python 3.12，上游要求 ≥3.14 且无 fastapi 等依赖；删除过程中多数改过文件逐个 py_compile 过，静态 import 检查悬空从 133 降到约 31 个保留模块后按指令停止）；前端 `yarn install` 多次网络中断，未跑 build/typecheck/test，`yarn.lock` 未同步。**当前代码不保证能启动。**

## 已完成（第二批：后端非 Agent 悬空引用解耦）

已对 `backend/app/` 下所有非 Agent 的运行时悬空导入进行解耦（保留最小空桩，避免大面积重写上游文件）：
- `api/endpoints/download.py`：移除 `organize_existing_source`、`MediaChain`、`_SchemaMusicInfo` 悬空导入，`MediaChain` 改为空桩，`classify_source` 返回未启用提示。
- `api/endpoints/storage.py`：移除 `MediaChain`、`TransferChain` 悬空导入，`recursive` 识别重命名返回未启用提示。
- `chain/interaction.py`：`MediaChain` 与 `music_interaction` 相关函数改为空桩。
- `chain/message.py`：`PluginInputInteractionHandler`、`subscribe_interaction_manager`、`SubscribeChain`、`TransferChain` 改为空桩。
- `chain/search/{execution,facade,manual,plan,provider,result,scan}.py`：`subscription`、`media`、`music`、`recommend`、`subtitle`、`metamusic` 相关导入改为空桩。
- `modules/filemanager/module.py`：`transfer`、`metamusic`、`transhandler`、`mediaserver`、`tmdb` 相关导入改为空桩。
- 复扫结果（`backend/app/`，Python 3.11 AST 扫描，含 `.pyi` 识别）：**非 Agent 运行时悬空导入 0 处**；仅余 `adapters/external/server.py` 的 3 处 `if TYPE_CHECKING:` 引用，以及 `app/agent/**` 下的 27 处悬空引用（未挂载，待主人决定去留）。

## 已完成（第三批：移除 Agent、删除 tests、硬编码鉴权）

按主人 2026-12-29 指令完成以下精简：
- **移除后端 Agent/AI 代码**：删除 `backend/app/agent/` 整目录及未挂载的 `api/endpoints/{agent,anthropic,llm,mcp,mcpkey,openai}.py`。
- **清理 `server.py` 类型悬空引用**：移除 `adapters/external/server.py` 中的 3 处 `if TYPE_CHECKING:` 悬空导入（`server.report`、`server.share`、`workflow`）。
- **移除前端 Agent 组件**：删除 `frontend/src/components/agent/` 目录。
- **删除全部测试目录**：删除 `backend/tests/`、`frontend/tests/` 以及 `frontend/src/**/__tests__/`。
- **硬编码临时鉴权**：在 `backend/app/api/endpoints/user.py` 新增 `POST /user/login`，写死账号密码均为 `admin` / `admin`，校验通过返回固定管理员 token 与资料；保留 `GET /user/current`。
- **资源搜索骨架**：按指令暂时保持现状。

## 遗留待办

- 后端 `app/` 全量 AST 静态扫描悬空导入已清零（**0 处**）。
  - 本批已清理 `startup/composition/{agent,cliagent,system}.py`、`startup/initializers/{agent,modules}.py`、`application/messaging/webagent/stream.py` 的 22 处 `app.agent.*` 引用（保留最小空桩）。
- 前端 `src/api/types.ts`、`locales/` 及部分引用 `components/agent` 的页面/设置区块待同步清理后跑 `yarn install` + `build`。
- 下一步建议：清理前端 Agent 残留引用并跑构建验证，之后开始设计漫画订阅/下载/阅读功能。

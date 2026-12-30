# MangaPilot 改造进展记录

> 记录日期：2026-12-29。目标：把 MangaPilot v3 改造成漫画版 MangaPilot。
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

## 已完成（第四批：漫画核心功能 + Docker ACR 工作流）

- **书架扫描**（`backend/app/application/manga/{parser,archive,scanner}.py`）：扫描 NAS Manga 目录，识别系列/卷/话/作者/社团，支持 `cbz/zip/cbr/rar/pdf/图片文件夹`；自动抽封面缩略图（Pillow 缩放缓存至 `{CONFIG_DIR}/manga_covers`）、增量扫描（`mtime_ns + file_size`）、坏包检测（Zip CRC/空包/RAR 头与 CLI 列表/PDF 头尾与页数）、重复检测（快速内容指纹 + 同系列同卷话号分组）、缺失记录标记与清理。
- **元数据刮削与 ComicInfo.xml**（`backend/app/application/manga/{metadata,comicinfo}.py`）：集成 Bangumi / MangaDex / AniList 三源检索，归一化中日英别名、作者/社团、标签、连载状态，支持手动纠错匹配与锁定防覆盖；完整读写兼容 Komga/Kavita/LocalViewer 的 `ComicInfo.xml`（CBZ/ZIP 内嵌原子写入，RAR/PDF/文件夹写 sidecar）。
- **下载与整理入库**（`backend/app/application/manga/ingest.py`）：复用现有 `QbittorrentModule` 下载器骨架（支持 Docker 路径前缀映射、标签筛选、回写 `已入库` 标签），下载完成后自动解压嵌套合集包、转标准 CBZ、写 `ComicInfo.xml`、按「系列/卷」模板归位（支持 `hardlink/copy/move`），并支持手动路径入库；已在 `scheduler/catalog.py` 注册 5 分钟周期检查任务。
- **数据库与 API**（`backend/app/db/models/manga.py`、`backend/app/api/endpoints/manga.py`）：新增 `MangaSeries` / `MangaItem` / `MangaIngestRecord` 三表并修复空 Alembic 迁移目录启动兜底；全套 REST API 挂载于 `/api/v1/manga`。
- **前端界面**（`frontend/src/api/manga.ts`、`frontend/src/pages/manga/{index,detail,ingest}.vue`）：新增书架总览与扫描/坏包/重复/设置页、系列详情与在线刮削/手动编辑/ComicInfo.xml 编辑器、qBittorrent 下载整理入库页，并注册路由与多语言菜单。
- **Docker 与 GitHub Actions**：新增根目录 `Dockerfile`、`.dockerignore`、`docker/{nginx.conf,supervisord.conf,entrypoint.sh}` 与 `.github/workflows/docker-publish.yml`，推送至 `registry.cn-hangzhou.aliyuncs.com/docker-hexb/mangapilot`。
- **验证与顺手修复**：
  - 修复 `backend/app/startup/composition/system.py` 一处缩进错误与 `backend/app/chain/download/submission.py` 最后 1 处 `app.chain.media` 悬空引用。
  - 修复 `frontend/src/views/setting/AccountSettingSearch.vue` 第 298 行残留的失效闭合标签。
  - Python 3.14.7 全量扫描：**647 个文件，0 语法错误，0 悬空导入**；解析器与 `ComicInfo.xml` 读写测试通过；前端 `npx vite build` **构建成功（exit code 0）**。

## 已完成（第五批：Bangumi 刮削功能增强）

- **Bangumi 专用刮削客户端**（`backend/app/application/manga/bangumi.py`）：
  - 封装 Bangumi Open API：v0 书籍检索（仅在 v0 接口报错时回退旧版 `/search/subject`，空结果直接返回）、`/v0/subjects/{id}` 详情、`/v0/subjects/{id}/persons` 制作人员；带全局请求限速、429/5xx 退避重试与友好错误信息，支持可选 Token，并兼容系统级 `BANGUMI_PROXY_ENABLE`/`BANGUMI_API_DOMAIN`/`BANGUMI_IMAGE_DOMAIN`（自动补全协议头）。
  - 完整归一化条目数据：中日英标题与别名（含「版本:xx」嵌套版本名）、作者/社团、出版社/连载杂志、标签 Top20、册数/话数、年份、评分/排名/评分数、简介；连载状态结合 `连载状态` infobox、`结束`/`开始` 日期与标签综合判断（修复此前状态恒为 unknown 的问题）。
  - 标题匹配评分（精确/包含/编辑距离 + 单卷后缀降权），供候选排序与自动刮削阈值过滤。
  - 统一封面拉取 helper（`fetch_cover_image`）：仅允许 Bangumi/AniList/MangaDex 图片域名下载，支持 `PROXY_HOST` 与 `BANGUMI_IMAGE_DOMAIN`，逐跳校验重定向防 SSRF，原子写入封面缓存目录 `bangumi-{series_id}-{url摘要}.{ext}`，替换封面时清理旧缓存。
- **刮削服务与多源支持**（`backend/app/application/manga/metadata.py`、`metadata_sources.py`）：当前支持 Bangumi / AniList / MangaDex 三源（默认优先 `["bangumi"]`）；应用候选前按条目 ID 重新拉取最新详情；自动刮削最低匹配分 0.82 防误配，支持多次候选标题检索（主标题/中文名/日文名）；`scrape-all` 改为后台任务执行并暴露 `scrape` 进度（total/processed/matched/missed/current_title/details），支持 `force=true` 刷新全部未锁定系列。
- **API 扩展**（`backend/app/api/endpoints/manga.py`）：新增 `GET /metadata/subject/{subject_id}`（支持 `source` 参数按条目 ID 精确匹配）、`GET /metadata/scrape/status`；`/metadata/search` 支持 `limit` 与 `sources`；`/metadata/scrape-all` 改为异步启动；`/stats` 增加 `scrape` 状态；`/proxy-image` 复用 `fetch_cover_image` 统一代理、域名白名单与逐跳重定向校验；设置默认数据源为 `["bangumi"]`。
- **前端界面**：
  - 详情页（`frontend/src/pages/manga/detail.vue`）：刮削弹窗改为 Bangumi 候选卡片（封面、中文/日文标题、年份、状态、卷/话数、评分排名、作者、出版社、标签、简介、Bangumi 页面外链），支持输入 Bangumi 条目 ID 精确匹配，应用按钮带 loading 防重复提交，标题显示来源条目链接。
  - 书架页（`frontend/src/pages/manga/index.vue`）：新增刮削进度条并随统计轮询自动刷新书架；按钮改为「刮削未匹配（Bangumi）」。
  - API 层（`frontend/src/api/manga.ts`）同步 `ScrapeStatus`、候选扩展字段及新接口。
- **验证**：后端语法编译与模块导入通过；真实 Bangumi API 检索/详情/封面下载通过；SQLite 内存库验证候选解析、匹配评分、自动刮削阈值过滤（命中/低置信跳过）、手动锁定应用；前端 `vite build` 构建成功。

## 遗留待办

- GitHub 仓库需在 `Settings → Secrets and variables → Actions` 配置 `ACR_USERNAME` 与 `ACR_PASSWORD` 后即可自动推送镜像到阿里云 ACR。
- 待提交并推送本批改动到 GitHub 触发首次 Docker 自动构建。

# MangaPilot 书库扩展 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 在保持漫画、同人志和 115 阅读空间隔离的前提下交付 #25–29。

**Architecture:** 选择扩展现有同人志独立 SQLite，而非合并到系列模型；扫描仅发布索引快照，人工锁定优先于刮削及文件名。沿用 OPDS 路由；MCP 独立鉴权，不能复用默认管理员桩作为外部访问凭据。

**Tech Stack:** FastAPI、SQLite FTS5、Vue 3、Vuetify、nginx、Docker、fnOS。

---

### 1. 独立索引和阅读（#25、#27）

- 在 `backend/tests/api/` 以临时目录复现文件名解析、重扫覆盖、组合过滤、不可读文件与分页边界。
- 扩展 `backend/app/db/adapters/doujin.py`、`backend/app/api/endpoints/doujin.py`、`backend/app/application/manga/reader.py`，按读者投影进度，不更改源文件。
- 在 `frontend/src/pages/manga/doujin.vue` 与 `frontend/src/components/manga3d/GlobalShelfOverlay.vue` 对接作者汇总与服务端分页，验证切换作者、筛选、直达阅读。

### 2. 刮削队列（#26）

- 测试低置信候选、限流、暂停恢复和手动覆盖，隔离外部请求。
- 由 `backend/app/api/endpoints/doujin_eh.py` 提供队列接口，`frontend/src/pages/setting.vue` 懒加载设置；翻译不修改搜索键。

### 3. 主库和分发（#28）

- 扩展 `backend/app/adapters/external/manga_metadata.py` 和主库搜索，验证中文、短词、锁定和候选排名。
- 在 `backend/app/api/endpoints/manga_social.py` 复用目录鉴权，测试 PSE 链接、页码、令牌和来源隔离。
- 独立打包飞牛应用，校验目录授权、镜像、入口和脚本，保留 compose。

### 4. 外部接入（#29）

- 在 `backend/app/api/endpoints/manga_mcp.py` 验证默认关闭、来源限制、权限、撤销与审计脱敏。
- 在 `backend/app/api/routers.py` 和 `docker/nginx.conf` 注册并限制入口，设置页分离 MCP 和同人志凭据。

### 5. 集成验证与交付

- 后端临时 `CONFIG_DIR` 下运行 `uv run --locked --no-sync python -m pytest tests/api -k 'manga or doujin'`，检查新增接口与原有书架行为。
- 前端运行 `yarn typecheck`、`yarn test:run --serial`、`yarn vite build`，核对真实浏览器桌面和移动布局。
- 审查拟提交的改动与密钥边界，`git diff --cached --check` 后提交、推送、核对远端 SHA，按实际验证情况更新各 Issue。

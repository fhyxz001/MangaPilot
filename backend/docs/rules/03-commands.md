# 03 — Commands

This document is the project command reference, not an exhaustive shell allowlist. Prefer these commands and their documented variants. Standard inspection, Git, GitHub, and focused verification commands may also be used when necessary, scoped to the current task, and allowed by the active workflow and maintainer authorization. Do not assume destructive or environment-specific flags.

---

## Development Environment Setup

```bash
# 在独立检出目录中创建与锁文件一致的开发和测试环境
uv sync --locked

# 创建仅包含运行依赖的环境
uv sync --locked --no-dev --no-install-project
```

Shared workspaces may map the environment to an explicit absolute path as documented in `docs/development-setup.md`. Choose the environment before running these commands; a runtime environment and an isolated test environment need not be the same directory.

---

## Dependency Management

```bash
# 检查项目依赖声明与锁文件是否一致
uv lock --check

# 修改 pyproject.toml 后更新锁文件
uv lock

# 按锁文件检查当前环境中已安装的依赖
uv sync --locked --offline --inexact --no-dev --check
```

**Rules:**
- Runtime dependencies belong in `[project].dependencies` in `pyproject.toml`.
- Test, coverage, lint, and explicit build tooling belong in `[dependency-groups].dev`.
- Commit the updated `uv.lock`; do not maintain or generate main-program requirements files.
- `uv pip check` is diagnostic only because unmaintained third-party metadata may name a compatible superseded distribution.
- Use uv 0.12.5+ and Python 3.14+; prefer the latest stable uv release.

---

## Testing

```bash
# 运行指定测试文件
uv run --locked --no-sync pytest tests/application/plugin/test_admission.py

# 运行全部测试
uv run --locked --no-sync pytest

# 运行测试并显示详细结果
uv run --locked --no-sync pytest -v tests/application/plugin/test_admission.py

# 运行指定测试函数
uv run --locked --no-sync pytest tests/application/plugin/test_admission.py::test_same_source_update_preserves_binding_and_advances_payload
```

**Rules:**
- Contributor preparation runs related tests and expands to the full suite for the shared-impact triggers in `docs/testing.md`. Maintainer execution arrangements follow `AGENTS.md`.
- For documentation tasks, report actual text/structure checks and documentation contract tests separately from unrun product tests. Do not claim checks that were not executed.

---

## Static Analysis

```bash
# 检查整个应用包的代码质量
uv run --locked --no-sync pylint app/

# 检查指定模块的代码质量
uv run --locked --no-sync pylint app/chain/download.py

# 检查全宿主类型及精确兼容例外，禁止新增豁免
uv run --locked --no-sync python scripts/architecture/mypy_policy.py
uv run --locked --no-sync mypy --config-file mypy.ini
uv run --locked --no-sync python scripts/architecture/mypy_ratchet.py
```

**Rules:**
- After Python code changes, ensure no new error-level issues are introduced.
- Use the changed-file selection and preparation arrangement in `AGENTS.md`; the workflow's configured changed-file result is the gate, while the full application report is advisory for ordinary scoped changes.

---

## Security Scan

```bash
uv export --quiet --locked --no-dev --no-emit-project \
  --output-file /tmp/mangapilot-audit-requirements.txt
uvx --from pip-audit pip-audit \
  --require-hashes --disable-pip --strict --progress-spinner off \
  --requirement /tmp/mangapilot-audit-requirements.txt
```

**Rules:**
- Run after runtime dependency changes; the release workflow enforces the same audit before publishing images.
- Any Python vulnerability reported by this audit blocks publishing until the dependency or explicit audit policy is updated.

---

## Local CLI — Service Management

```bash
mangapilot start
mangapilot start --timeout 60
mangapilot stop
mangapilot stop --timeout 30 --force
mangapilot restart
mangapilot restart --start-timeout 60 --stop-timeout 30
mangapilot status
mangapilot version
mangapilot doctor
mangapilot doctor --json
mangapilot doctor --fix
mangapilot doctor --deep
mangapilot doctor --json --fix
mangapilot start --safe
```

```bash
mangapilot logs
mangapilot logs --lines 100
mangapilot logs --stdio
mangapilot logs --frontend
mangapilot logs --follow
mangapilot logs --frontend --follow
mangapilot logs --stdio --follow
```

---

## Local CLI — Installation and Setup

```bash
# 下载并运行本地安装引导脚本
curl -fsSL https://raw.githubusercontent.com/jxxghp/MoviePilot/v3/scripts/bootstrap-local.sh | bash

# 安装后端依赖
mangapilot install deps
mangapilot install deps --python python3.12
mangapilot install deps --venv /path/to/venv
mangapilot install deps --recreate

# 安装前端发布包
mangapilot install frontend
mangapilot install frontend --version latest
mangapilot install frontend --version v3.0.0

# 安装运行所需的资源文件
mangapilot install resources

# 初始化本地配置
mangapilot init
mangapilot init --wizard
mangapilot init --force-token
mangapilot init --superuser admin --superuser-password 'ChangeMe123!'

# 完成依赖、资源和配置的一体化安装
mangapilot setup
mangapilot setup --wizard
mangapilot setup --recreate
mangapilot setup --superuser admin --superuser-password 'ChangeMe123!'

# 卸载本地安装
mangapilot uninstall
```

---

## Local CLI — Update

```bash
mangapilot update backend
mangapilot update backend --ref latest
mangapilot update backend --ref v3.0.0

mangapilot update frontend
mangapilot update frontend --frontend-version latest

mangapilot update all
mangapilot update all --ref latest --frontend-version latest
mangapilot update all --skip-resources
```

`MANGAPILOT_AUTO_UPDATE` is a boolean (default `false`): `true` enables the background Release check and version reminders, and `false` disables application checks and reminders. `AUTO_UPDATE_RESOURCE` independently enables resource checks and reminders; the scheduled service exists when either switch is enabled and checks only enabled targets. The scheduler hot-reloads this switch. `MANGAPILOT_UPDATE_DEV` is an independent boolean (default `false`) that enables development-branch updates during `start/restart`. Legacy `dev`/`release` values of `MANGAPILOT_AUTO_UPDATE` normalize to `true`; legacy `dev` also preserves Dev tracking when the new switch is not explicitly configured.

---

## Local CLI — Startup on Boot

```bash
mangapilot startup status
mangapilot startup enable
mangapilot startup disable
mangapilot startup enable --venv /path/to/venv
```

---

## Local CLI — Configuration

```bash
mangapilot config path
mangapilot config list
mangapilot config list --show-secrets
mangapilot config get PORT
mangapilot config set PORT 3001
mangapilot config keys
mangapilot config keys DB_
mangapilot config keys --show-current
mangapilot config describe PORT
mangapilot config describe API_TOKEN --show-secrets
```

---

## Local CLI — Tools and Scheduler

```bash
# 列出全部 MCP 工具
mangapilot tool list

# 查看工具参数
mangapilot tool show mangapilot_api
mangapilot tool show agent_task

# 直接调用工具
mangapilot tool run mangapilot_api operation_id=scheduler.list
mangapilot tool run mangapilot_api operation_id=media.search 'query={"title":"流浪地球","type":"media"}'

# 列出定时任务
mangapilot scheduler list

# 立即执行指定定时任务
mangapilot scheduler run subscribe_refresh
```

**Tool catalog rule:** MangaPilot business operations use `mangapilot_api` with a
fixed `operation_id`; old business tool names are not registered. Structured
`query`, `body`, arrays, and booleans are passed as JSON values in `key=value`
arguments. Media operations use the complete `media_source` + `media_id` pair
returned by media search. Built-in sources use `MediaSource` constants; plugins
may register a schema-valid extension identifier. A
source-owned tool such as `query_episode_schedule` may retain its native ID
parameter because its schema and implementation are single-source.

---

## Local CLI — Agent

```bash
mangapilot agent "Help me analyze the last search failure"
mangapilot agent --user-id admin "Check the current downloader configuration"
mangapilot agent --session cli-debug-1 "Why was the last transfer not triggered?"
mangapilot agent --new-session "Summarize any obvious problems with the current system config"
```

**Prerequisites:** `AI_AGENT_ENABLE` must be set to true, and LLM provider settings (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`) must be configured.

---

## Docker CLI — Doctor

```bash
docker exec -it <container> mangapilot doctor
docker exec -it <container> mangapilot doctor --json
docker run --rm --entrypoint python -v <config-dir>:/config <image> -m app.cli doctor
```

---

## Local CLI — Help Discovery

```bash
mangapilot --help
mangapilot help
mangapilot commands
mangapilot help install
mangapilot help init
mangapilot help setup
mangapilot help update
mangapilot help agent
mangapilot help config
mangapilot help tool
mangapilot help scheduler
```

---

## Site Adapter Capture — macOS / Linux

```bash
# 在独立的 MoviePilot-Site-Collector 检出目录中运行，复用其虚拟环境
cd /path/to/MoviePilot-Site-Collector
bash scripts/collect-site-adapter.sh
```

**Rules:**
- The default collector asks only for the site HTTPS address, opens an isolated local Chrome/Edge profile, and reads the completed search page after the user confirms.
- Users must not be asked to inspect HTML or copy Cookie/User-Agent values in the default flow. `--manual-cookie` is an advanced fallback only.
- Run only the collector from a trusted local [MoviePilot-Site-Collector checkout](https://github.com/jxxghp/MoviePilot-Site-Collector) or its [official Release](https://github.com/jxxghp/MoviePilot-Site-Collector/releases/latest). Do not pipe a remote branch script into a shell.
- Never put a Cookie or other credential in command arguments or shell history.
- Feature Request attachments are public. Review all four files in the generated ZIP before attaching it, and never attach raw HTML, HAR, or browser network archives.

---

## Plugin Market Release Default

```bash
# 激活项目虚拟环境后运行
python -m scripts.generate_plugin_market_default \
  --wiki-file /path/to/MoviePilot-Wiki/plugin.md \
  --config-file app/runtime/config.py
```

**Rules:**
- The Wiki document must contain exactly one `plugin-market-repos:start/end` marker pair.
- The marked list must be nonempty and include `jxxghp/MoviePilot-Plugins`.
- This command rewrites only `ConfigModel.PLUGIN_MARKET`; inspect the resulting diff before committing or packaging.

*Last Updated: 2026-08-19*

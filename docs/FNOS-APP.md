# MangaPilot 飞牛 fnOS 应用包

适用于 **x86_64** 的飞牛设备。先从应用中心安装 Docker，确认 NAS 能拉取 `ghcr.io/fhyxz001/mangapilot:latest`，并留出 TCP 6262。当前镜像发布流程只有 `linux/amd64`，不支持 ARM。FPK 只包含容器编排、向导、图标和生命周期脚本，不内置镜像，不能离线安装。

已部署的用户可以继续使用[原来的 Compose](../docker-compose.yml)。两个部署的数据库相互独立；不要让两套应用同时写同一份书库或占用同一端口。迁移前先停止旧容器并备份配置、数据库和原始书库。

## 安装和使用

1. 管理员在应用中心选择「手动安装」，选择构建的 `.fpk`。未签名包只用于支持本地调试的设备，不能上架。安装向导填写**目录最后一级名称**，例如主库 `漫画`、同人志 `Doujinshi`；名称不等于授权，不能填绝对路径。
2. 停止应用，打开飞牛的应用设置，分别授权目标文件夹，例如 `/vol1/1000/漫画`、`/vol1/1000/Doujinshi`，以及需要的远程挂载目录。不要授权整卷、系统目录、软链接或重叠的父子目录。授权后保存 MangaPilot 的配置向导，再启动应用，使容器按新挂载重建。修改或撤销授权也按此顺序操作，不要只在 Docker 面板重启旧容器。
3. 从应用中心卡片或桌面图标打开，或访问 `http://NAS地址:6262/`。完成 MangaPilot 自身的账号设置。管理员入口仅控制图标显示，不限制局域网内对该端口的访问，请勿将端口直接映射到公网。
4. 在漫画设置中确认主库目录为 `/data/library`。同人志页扫描 `/doujin`。额外授权的远程目录按原路径加入漫画书库设置，例如 `/vol2/1000/115`；不需要编辑 Compose。轻小说目录同样先授权，再把原路径填入「设置 → 书库」的轻小说目录。115 的 API 登录和云书架索引仍在应用内单独配置，文件夹授权不会代替登录。

| 来源 | 容器路径 | 规则 |
| --- | --- | --- |
| 名称匹配主库的授权目录，默认 `Manga` | `/data/library` | 默认只读；仅在确实需要写入原文件时，在飞牛授权写权限且选择「读写」 |
| 名称匹配同人志的授权目录，默认 `Doujinshi` | `/doujin` | 只读，独立索引 |
| 其余授权的 `/vol数字/...` 目录 | 原绝对路径 | 只读；可用于挂载的云盘 |
| `${TRIM_PKGVAR}/config` | `/config` | 配置、数据库和封面缓存，定期备份 |
| `${TRIM_PKGVAR}/data` | `/data` | 私有下载、暂存、隔离和备用书库目录 |

安装、升级、配置回调和启动脚本读取 `TRIM_DATA_ACCESSIBLE_PATHS`，只绑定系统传入且存在的规范目录。挂载使用长格式 `propagation: rslave`（等价于 `:rslave`），禁止 Docker 在源目录消失时自动新建它。若读不到远程子挂载，检查宿主挂载传播方式、目录访问权和网盘在线状态。目录名不能含冒号或控制字符；同一主库名或同人志名不能匹配多个目录。

没有匹配到主库或同人志时，应用只使用对应的私有备用目录，不猜测授权顺序。**书架意外为空时，先核对挂载再扫描**，以免把失联书库当作空库。应用包不删除外部目录；卸载前请备份私有数据，并留意飞牛卸载界面的数据保留选项。

## 本地构建

安装 Python 3.10+、Pillow 和[官方 fnpack 1.3.4](https://developer.fnnas.com/docs/cli/fnpack/)。仓库后端虚拟环境已包含 Pillow 及测试所需的 PyYAML。以下命令在仓库根目录执行：

```sh
python scripts/fpk/test_fpk.py -v
python scripts/fpk/build.py --fnpack /path/to/fnpack
# 默认输出 scripts/fpk/dist/mangapilot-debug.fpk，使用 --nosign，仅供调试
```

Windows 可设置 `$env:BASH_EXE='C:\Program Files\Git\bin\bash.exe'` 指向 Git Bash 来执行测试；打包无需 Bash。若 fnpack 无法创建临时目录，检查 `TMP`、`TEMP` 是否指向可写的本地目录。

正式分发前，在受信任的发布环境中按[官方签名指南](https://developer.fnnas.com/docs/quick-started/app-signing/)导入开发者证书，调整 [manifest](../scripts/fpk/package/manifest) 的包版本后执行 `python scripts/fpk/build.py --signed`，输出 `scripts/fpk/dist/mangapilot.fpk`。不要把私钥放进包模板或提交到仓库。FPK 版本与 GHCR 的 `latest` 标签相互独立，升级时还需确认 Docker 已拉取目标镜像。

## 真机验收清单

- 在无授权的干净设备上安装，确认应用中心状态、桌面打开、容器健康检查、停止和再次启动均正常。
- 授权不同的主库和同人志目录，保存并启动，检查 `docker inspect mangapilot-fnos --format '{{json .Mounts}}'` 中的源路径、目标、`RW` 与 `Propagation`；两页各扫描并阅读一本，验证书架隔离。
- 挂载 115 后验证子目录可见；停止应用，撤销额外授权并重新保存、启动，确认容器不再包含原挂载。
- 修改阅读进度后升级应用，核验 `/config` 中的进度和索引仍存在。卸载前备份，核验外部书库未被改动。

本地脚本测试不等价于真实 fnOS 安装。参考飞牛官方 [Docker 应用案例](https://developer.fnnas.com/docs/examples/docker/)、[环境变量](https://developer.fnnas.com/docs/core-concepts/environment-variables/)和[授权目录开关](https://developer.fnnas.com/docs/core-concepts/manifest/)。

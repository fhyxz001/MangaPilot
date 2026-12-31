# MangaPilot 中心依赖清理 Implementation Plan

**Goal:** 移除官网请求和旧入口，115 只走官方直连二维码流程。

**Architecture:** 删除中心适配器及调用链，不使用假服务或空 URL 替代。保留本地漫画数据、独立服务和通用身份校验。

**Tech Stack:** Python / Vue / TypeScript

1. 以现有域名、配置键、中心客户端和 OAuth state 引用为失败基线。检查 backend/app/modules/filemanager/storages/u115.py 和前端存储登录入口，删除中转分支并验证二维码轮询。
2. 从 backend/app/startup、scheduler、api、modules 和 frontend/src 分别删除消费端，再删除 backend/app/adapters/external/server.py 等专用实现和 runtime/config.py 中的失效配置。
3. 检查域名与活跃调用残留；在临时配置目录做后端导入验证，前端运行 vue-tsc --noEmit，检查 git diff --check。不提交。

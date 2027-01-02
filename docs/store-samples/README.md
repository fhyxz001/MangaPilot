# 第五阶段 · 日式陈列对照

[返回开发路线](../../MANGA_3D_REFACTOR.md#phase-5) · [改造前数据](before.json) · [改造后数据](after.json)

2027-01-02，Windows，Chrome 159 无头模式，DPR 1。独立运行 `createStoreScene`，对照组来自 `824355d`，实验组开启「日式陈列」。标准画质、日间、橡木、默认三张墙贴；同一批 24 本模拟书（无真实封面，第 2 本精选）。桌面 1348 × 800，窄屏 390 × 844。截图不包含应用工具栏，点击查看原图。仅采集画面，尚未人工判读遮挡、日文字形和清晰度。

| 视角 | 第四阶段 | 第五阶段 | 单帧调用数（前 → 后） |
| --- | --- | --- | ---: |
| 入口 | [![入口前](before-1348-entry.jpg)](before-1348-entry.jpg) | [![入口后](after-1348-entry.jpg)](after-1348-entry.jpg) | 27 → 33 |
| 左侧柜 | [![左侧柜前](before-1348-left.jpg)](before-1348-left.jpg) | [![左侧柜后](after-1348-left.jpg)](after-1348-left.jpg) | 25 → 30 |
| 右侧柜 | [![右侧柜前](before-1348-right.jpg)](before-1348-right.jpg) | [![右侧柜后](after-1348-right.jpg)](after-1348-right.jpg) | 24 → 30 |
| 平铺台 | [![平铺前](before-1348-island.jpg)](before-1348-island.jpg) | [![叠放后](after-1348-island.jpg)](after-1348-island.jpg) | 101 → 107 |
| 精选台 | [![精选前](before-1348-featured.jpg)](before-1348-featured.jpg) | [![精选后](after-1348-featured.jpg)](after-1348-featured.jpg) | 74 → 80 |
| 吊顶 | [![吊顶前](before-1348-ceiling.jpg)](before-1348-ceiling.jpg) | [![吊顶后](after-1348-ceiling.jpg)](after-1348-ceiling.jpg) | 23 → 29 |
| 地面 | [![地面前](before-1348-floor.jpg)](before-1348-floor.jpg) | [![地面后](after-1348-floor.jpg)](after-1348-floor.jpg) | 21 → 25 |
| 窄屏入口 | [![窄屏前](before-390-entry.jpg)](before-390-entry.jpg) | [![窄屏后](after-390-entry.jpg)](after-390-entry.jpg) | 27 → 33 |

## 采样解释

- 用 `controls.restore` 固定视角，缩放均为 1。入口、左柜、右柜、顶面、地面采用 overview，偏航/俯仰弧度分别为 `(0,-0.3547)`、`(0.78,-0.21)`、`(-0.78,-0.21)`、`(0,0.34)`、`(0,-1.37)`；两台分别采用 island `(0,-1.035)` 和 featured `(0,-0.344)`。每个视角通过 `afterFrame` 请求 27 帧，在最后一帧提交时截取画布，停止请求后再记录新增帧。
- 入口单帧三角形 4,020 → 11,778，纹理 13 → 18，几何体 13 → 19。背景书墙等物件合批控制了绘制调用，但三角形数量上升，不代表帧率提升。
- 实验组桌面、窄屏入口各静置 10 秒，新增主动绘制均为 0 帧。其余机位及对照组的 `extra` 仅观察 350ms。`first` 为每个视口从独立场景构建到首次提交的单次毫秒值，复用于同一视口各行；不含应用启动、取目录和墙贴解码，未控制冷暖缓存，不能据此推断首屏改善。
- 实验组桌面依次观察各机位后，在入口关闭再开启陈列共 10 轮。`cycles` 按关闭、开启交错记录，首轮和末轮关闭均为 57 张纹理、13 个几何体，开启均为 62 张纹理、19 个几何体。此时保留了展台书衣缓存，不能与初次入口直接比较。这不是四种布局往返测试，也不是显存泄漏证明。
- 待确认：真实封面与弱网、操作工具栏和用户墙贴遮挡、触摸与拿放、四模式往返、真实移动 GPU 的帧率和帧间隔分位数。使用设置中的「日式陈列」切换两种布局复核。

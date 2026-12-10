# 全站统一进度条验收记录

日期：2026-12-11（Asia/Shanghai）
执行人：Codex；业务 Agent 未指派，未启动业务模型中继。
分支：`main`；生产服务尚未热重启。

## 实现与接口

- `web/app.js` 提供 `window.ProgressUI.run / loading / focus`。操作使用原生 `<progress>`、百分比、最多四个核心阶段、每秒更新的已用时、实际子项计数与可测算 ETA；页面与打开的 dialog 同时获得全局横幅，局部容器重绘后自动恢复。失败保留原因，完成后清理轮询及横幅。
- `web/style.css` 定义浅色、深色与窄屏样式；390px 步骤条改为两列。没有修改 `web/index.html`，进度组件没有内联 `style`。
- 所有前端业务写请求经统一 API 接入；已有全片拆解 `watch / watch-file` 保留 `.ref-progress-card` 专用通道和原选择器。Production14 与 NewsWorkspace 的 `aria-busy` 契约保留。
- 工坊、原创融合、音视频渲染、参考池、声音核验、跨平台检索、三路抖音检索、资讯、结构拆解、优先池选题、内容制作、事件重算和标注抽样在实际节点更新阶段。浏览器 FileReader 与逐帧 Canvas 抽样使用客户端真实读入/完成计数。
- 新增 `GET /api/progress/<op_id>`：鉴权与同源检查后纯内存查询，不访问 SQLite 或 audit；未初始化返回 HTTP 200 `pending`，非法 ID 返回 400，未登录返回 401，跨源返回 403。
- 请求头 `X-Progress-Id` 接受 `[A-Za-z0-9_-]{8,80}`；可选 `X-Progress-Span: start,end,stage_offset,total_stages`。重复请求头与非法区间拒绝；业务 JSON 请求体及其白名单保持原样。
- 快照包含 `state / progress_pct / stages / stage_index / stage_key / stage_label / detail / unit_current / unit_total / unit_label / elapsed_sec / eta_sec`。区间映射单调递增，最终请求成功才到 100%；异常标记 failed。无有效样本计数时不提供 ETA。
- 注册表使用线程锁、线程本地上下文，最多 512 条、闲置 30 分钟淘汰；进程重启不会保留进度。没有新增数据库表或迁移。
- 带进度头的 `/api/tasks` 确定性分类、评分、同行分析，在创建并领取任务后返回额外的 `progress_async` 字段；前端持续显示进度到实际计算结束。没有进度头的旧客户端仍沿用原队列行为。同行采集仅登记任务时明确显示登记/审批阶段，不跳过费用审批。

## 验收隔离

所有写入只发生于测试临时目录与 `/tmp/unified-progress-20261211/test.sqlite`。正式 SQLite 文件以只读文件方式复制，未通过可写 SQLite 连接读取或备份正式库；临时服务使用 18782、18783，未操作 18746 正式服务。

哈希证据记录在 `/tmp/unified-progress-20261211/source-hash.json`：

| 时间点 | 正式库 SHA-256 |
| --- | --- |
| 任务开始首次观测 | `91c81649726f3631eaf34e2236b6bdff4cc7a8eec236417f188fcf789f49745e` |
| 隔离复制前 | `be51b55822c68425e56e5361a510cd6aec9205b5cba02baf39c5effd140ef1a4` |
| 隔离复制后 | `be51b55822c68425e56e5361a510cd6aec9205b5cba02baf39c5effd140ef1a4` |
| 最终浏览器验收启动前 | `be51b55822c68425e56e5361a510cd6aec9205b5cba02baf39c5effd140ef1a4` |
| 关闭临时服务后的验收结束 | `be51b55822c68425e56e5361a510cd6aec9205b5cba02baf39c5effd140ef1a4` |

任务给定的历史哈希 `8d8994298292c6573d98e7d56c217d83095629a0d555330bc4b1bac852115138` 与本次开始观测不同。正式服务保持运行，隔离复制之前也观测到一次哈希变化；未调查其写入来源，因此不能声称整个研发期间哈希始终不变。隔离验收窗口的前后哈希另行核对记录。

隔离验收窗口前后哈希一致。18782、18783 临时服务已关闭并核验端口不再监听；18746 正式服务仍为 PID 16718，未重启。

## 测试与真实浏览器证据

执行环境：系统 `/usr/bin/python3` 3.9.6；PATH 保留 Codex Node、`~/.local/bin` 与 `/opt/homebrew/bin`；所有 Python 测试使用 `TMPDIR=/tmp` 和 `-B`。

新增 `tests/test_unified_progress.py` 覆盖：禁用文案与内联样式静态门禁、线程隔离、串联百分比单调、真实 ETA、异常、容量与过期、内存读取耗时、HTTP 鉴权/同源/参数校验、后台任务持续追踪，以及 yyl / fusion / structures / priority / 多源新闻 / 声音 / 抖音三路的业务进度埋点。

统一 Chrome 专项通过 12 条业务链路与 48 张实拍截图，重绘恢复、计时与失败回执通过；CSP 违规、JS 异常、进度组件内联 style 和横向溢出均为 0。原有 550 项阶段性全量测试已通过；后续一轮 551 项测试中，既有上传拒绝测试发生一次连接重置，单独复测连同新增专项共 9 项全部通过（4.012 秒）。中间失败日志为 `all-tests-intermediate-551.log`，最终冻结代码全量结果另列。

| 检查 | 最终结果 | 证据 |
| --- | --- | --- |
| 全量 Python 单元/集成测试 | **552 项 OK，0 failures / 0 errors / 0 skipped；302.606 秒** | `all-tests-final.log` |
| 新增统一进度专项 | 8 项，已纳入上述全量测试 | `tests/test_unified_progress.py` |
| 全站只读 Chrome 回归 | **10 组通过，70 个路由通过** | `dashboard-reader.log` |
| 原有参考全片拆解 Chrome 专项 | passed | `reference/progress-browser.json` |
| 原有资讯 Chrome 专项 | passed | `news/news-browser-report.json` |
| 统一进度 Chrome 专项 | **12 条链路 passed，48 张截图；重挂载/计时/失败通过** | `unified/unified-browser.json` |
| JavaScript 语法与空白 | 14 个 JS/MJS 通过；`git diff --check` 通过 | `syntax.json` |

实际进度例子：MP4 静帧 `1/2 → 2/2` 与动态章节 `1/2 → 2/2`，三比例封面 `1/3 → 2/3 → 3/3`，中文试读 `1/3 → 2/3 → 3/3` 镜，公开资讯 `0/6 → … → 6/6`，授权视频抽样共 40 帧。原创脚本串联观测值 `6 → 7 → 26 → 46 → 52 → 56 → 77 → 98`，未在第二次 API 请求时回退到 0%；完成状态由任务返回后推至 100%，随后模块重绘。

复现命令：

```sh
export PATH=/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/kumi/.local/bin:/opt/homebrew/bin:$PATH
TMPDIR=/tmp /usr/bin/python3 -B -m unittest discover -s tests -v
node checks/dashboard14_browser.mjs http://127.0.0.1:18782 --reader-only
node checks/reference_progress_browser.mjs http://127.0.0.1:18783 /tmp/unified-progress-20261211/reference /tmp/unified-progress-20261211/reference-video.mp4
node checks/news_workspace_browser.mjs http://127.0.0.1:18782 /tmp/unified-progress-20261211/news
node checks/unified_progress_browser.mjs http://127.0.0.1:18782 /tmp/unified-progress-20261211/unified /tmp/unified-progress-20261211/reference-video.mp4
git diff --check
```

`checks/unified_progress_server.py` 仅接受 `/tmp/` 数据目录，拒绝生产端口。它调用真实业务 Handler，注入公开来源响应、声音分类结果及禁用付费/未知平台网络；阶段间 0.55 秒测试延迟只用于观察快速节点。未调用付费模型、DataX 或发布服务。公开源夹具中包括空结果/失败来源，用于验证失败时仍逐源推进且保留历史记录；这不是实际官网采集成功率验收。MP4、静帧、封面、TTS 与浏览器抽样使用真实本机 Chrome / FFmpeg / 中文系统语音。

浏览器输出目录：

- `/tmp/unified-progress-20261211/dashboard-reader.log`：原有 10 组检查、70 个路由。
- `/tmp/unified-progress-20261211/reference/progress-browser.json`：原有全片拆解进度、上传与选择器回归。
- `/tmp/unified-progress-20261211/news/news-browser-report.json`：原有资讯、原文阅读与主题/手机回归。
- `/tmp/unified-progress-20261211/unified/unified-browser.json`：工坊 5 步、原创脚本/TTS/分镜、声音核验、接口搜片、多源资讯与逐帧抽样；1440px / 390px × 浅色/深色截图。检查百分比单调、阶段切换、CSP、内联样式、横向溢出、JS 异常，以及局部重绘恢复、失败原因与计时器。
- `/tmp/unified-progress-20261211/syntax.json`：全部 14 个修改 JS/MJS 的 `node --check` 与空白检查。

## 保留行为与验收边界

1. 抖音三路保留既有费用账本与恢复顺序：先热榜并逐条补齐指标，再 AI、AI 教培检索，最后汇总；阶段名称按实际顺序展示，未为满足展示顺序改动供应商计费调用。
2. 本机声音分类沿用既有 Apple AVFoundation / SoundAnalysis 解码与分析实现，阶段文案如实标注，没有宣称调用不存在的 FFmpeg 解码步骤。声音分类结果在统一 UI 验收中注入，真实 Apple 分类器效果不作为本次进度改造验收结论。
3. 无原图时显示文字排版预览，静帧模式不声称完成 MP4，未选择配音时显示音频选项核对。原创编导的连续请求保留同一个 op_id；底部超过四个阶段时聚合显示核心步骤，当前细节仍来自实际执行节点。
4. 逐章/逐比例渲染、逐镜图卡生成现在逐项回报，增加本机渲染进程启动次数；长媒体不提供缺少实测依据的倒计时。
5. `benchmarks/` 与用户 `.pptx` 未修改、未暂存。后端已有“正在处理/正在采集”异常契约保持原样；禁用词门禁仅扫描前端源文件。
6. 生产上线仍由总控按已有审批执行热重启；本次没有发布或重启正式服务。
7. 并行测试期间对内存查询接口做 100 次回环 HTTP 实测：均值 0.845ms、P50 0.506ms、P95 1.514ms、最大 19.086ms。纯内存读取专项也验证均值小于 2ms；调度尾延迟不保证每次 HTTP 请求严格低于 2ms，原始数据见 `progress-latency.json`。

## 修改文件

共 46 个文件：

- `checks/dashboard14_browser.mjs`
- `checks/unified_progress_browser.mjs`
- `checks/unified_progress_server.py`
- `docs/unified-progress-acceptance.md`
- `intelligence/competitor_jobs.py`
- `intelligence/dashboard_production.py`
- `intelligence/dashboard_workspace.py`
- `intelligence/douyin_three_way.py`
- `intelligence/evaluation.py`
- `intelligence/events.py`
- `intelligence/fusion_director.py`
- `intelligence/fusion_media.py`
- `intelligence/jobs.py`
- `intelligence/news_workspace.py`
- `intelligence/operation_progress.py`
- `intelligence/ops_audio.py`
- `intelligence/ops_fusion.py`
- `intelligence/ops_optics.py`
- `intelligence/priority_topics.py`
- `intelligence/reference_api.py`
- `intelligence/reference_boxes.py`
- `intelligence/reference_listen.py`
- `intelligence/reference_quant.py`
- `intelligence/reference_schedule.py`
- `intelligence/service.py`
- `intelligence/video_collection.py`
- `intelligence/video_structures.py`
- `intelligence/yyl_prompt.py`
- `intelligence/yyl_remotion.py`
- `intelligence/yyl_studio.py`
- `intelligence/yyl_teardown.py`
- `intelligence/yyl_thumbnail.py`
- `tests/test_unified_progress.py`
- `web/agents1516.js`
- `web/app.js`
- `web/dashboard14.js`
- `web/news_workspace.js`
- `web/operations.js`
- `web/ops_audio.js`
- `web/ops_fusion.js`
- `web/ops_optics.js`
- `web/production14.js`
- `web/reference_search.js`
- `web/reference_shelves.js`
- `web/studio1820.js`
- `web/style.css`

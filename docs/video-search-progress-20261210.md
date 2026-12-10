# 全片拆解真实进度与十分钟教程支持

## 已实现

`#videoSearch` 的在线静音观片和本机上传共用四阶段进度面板：加载作品、全片采样／听音、七维视觉推理、生成报告。百分比来自后端实际阶段、播放器秒数、FFmpeg 解码帧数以及已发起的模型批次；前端只有已用时计时，不自行增长百分比。进行中每 1200ms 读取状态，收起卡片或离开页面即停止轮询与计时。

独立 Chrome 在同一个 CDP 隔离世界中读取播放器进度，通过 stdout JSON 行送回 Python；`Bridge.request(command, on_progress=None)` 识别进度行，仍返回原来的最终 `state` JSON。已绑定 Chrome 扩展也从实际播放器采样，通过经过配对认证的进度接口上报；原有最终回复和 `observe()` 返回值保持兼容。进度不能替代最终帧连续性、片头、片尾、版本和模型证据验证。

本机原件支持 `async_mode: true`：格式、文件头、实测时长和版本先同步校验，随后在后台真实解码、可用时执行 Swift 声音分类，再进入模型推理。未传该参数仍同步返回完整拆解，兼容原接口。视频、帧、音频仅驻留临时目录／内存，最终只保留摘要证据和帧哈希。

默认单片上限变为 600 秒和 16 次请求。数据库初始化只自动升级旧的完整默认组合 `max_calls=12, max_seconds=180, reserve_usd_per_call=0.12`；管理员调整过的限制保持原值。180 秒以内保持逐秒取帧；超过 180 秒后每两秒取帧；两者前 3 秒均保持每半秒密集取帧，片尾仍必须完整覆盖。测试中 240／420／600 秒分别需要 6／9／12 次请求，每批计入原预算账本。

HTTP 400／403／404／413 等明确业务拒绝直接显示服务端消息。网络异常或 5xx 仍提示提交结果待核对，防止不确定状态下重复扣费。

## 接口与数据库

| 项目 | 增量契约 |
| --- | --- |
| `POST /api/references/progress` | 仅配对扩展可调用；发送当前任务 `id` 和 `progress: {type: "progress", current_sec, duration, frames}`，校验客户端、已领取的观片任务和任务未结束；心跳不产生审计噪声 |
| `POST /api/references/watch-file` | 可选 `async_mode: true` 返回 `vision.state="watching"`；普通调用仍同步返回；审批、预算及幂等沿用原路径 |
| `GET /api/references/analysis/<cid>` | `vision` 新增 `progress_pct`、`current_sec`、`stage_key`、`elapsed_sec`、`eta_sec`、`sampling_step`；完成为 100% |
| `reference_watch` | 幂等新增 `progress_pct INTEGER`、`current_sec REAL`、`stage_key TEXT`、`stage_started_at REAL`、`sampling_step REAL` |
| `reference_vision_policy` | 新默认 `(max_calls=16,max_seconds=600,reserve_usd_per_call=0.12)`，精确匹配旧默认才迁移 |

剩余时间明确标为**当前阶段估算**：采样用实测速度，模型阶段用已完成批次耗时；没有足够依据时显示待估算。每天次数／金额额度仍遵循原管理员配置，单片 600 秒上限不等于绕过每日预算。

## 修改文件

- 浏览器通道：`chrome-reference/page.mjs`、`chrome-reference/worker.js`、`chrome-reference/dashboard.js`、`intelligence/reference_browser.mjs`、`intelligence/reference_local.py`、`intelligence/reference_primary.py`。
- 拆解、接口与迁移：`intelligence/reference_watch.py`、`intelligence/reference_file.py`、`intelligence/reference_vision.py`、`intelligence/reference_schedule.py`、`intelligence/service.py`。
- 界面：`web/app.js`、`web/reference_search.js`、`web/reference_search.css`。
- 测试／验收：`tests/test_reference_progress.py`、`checks/reference_browser_test.mjs`、`checks/reference_primary_test.mjs`、`checks/reference_progress_browser.mjs`、`checks/video_search_upgrade_server.py`。

## 运行证据

所有单测、上传和浏览器写入仅在 `/tmp/` 隔离数据库执行；正式数据仅经 SQLite 只读连接复制，18746 服务未重启。本轮新增 9 项单测，覆盖流式进度和分析 API、版本／额度校验、旧策略迁移、240／420／600 秒完整七维拆解、超 600 秒拒绝、真实 FFmpeg 中长片抽帧、异步上传解码／听音／模型阶段，以及浅深布局和前端 400／503 文案。

```sh
PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/kumi/.local/bin:$PATH" TMPDIR=/tmp python3 -B -m unittest discover -s tests -q
node checks/reference_browser_test.mjs
node checks/reference_primary_test.mjs
node checks/reference_progress_browser.mjs http://127.0.0.1:18779/ /tmp/video-search-progress-20261210 /tmp/video-search-progress-20261210/synthetic.mp4
node checks/dashboard14_browser.mjs http://127.0.0.1:18779/ --reader-only
git diff --check
```

验收服务使用 `checks/video_search_upgrade_server.py --copy-from data/module-14/workspace/intelligence.sqlite --folder /tmp/video-search-progress-20261210/server-1 --port 18779 --progress`。`--progress` 仅在隔离验收中让 FFmpeg 以实际播放速度读取 20 秒原创几何测试视频，以便截图；模型传输为明确的测试回执并延迟 4 秒，未调用任何真实付费模型。线上播放器另由 `reference_browser_test.mjs` 使用真实 Chrome 播放合成视频，验证未结束时已收到秒数与帧数、最终结果和进度清理。

截图和日志位于 `/tmp/video-search-progress-20261210/`：

- `sampling-1440-light.png`、`sampling-1440-dark.png`：真实 FFmpeg 解码中的四阶段进度卡片。
- `sampling-390-light.png`、`sampling-390-dark.png`：移动端零横向溢出。
- `inference-1440-light.png`、`inference-1440-dark.png`：真实执行测试模型批次时的推理进度。
- `progress-browser.json`：六张截图、阶段文本及断言结果，`passed: true`。
- `unittest.log`、`extension-worker.log`、`dashboard-reader.log`：回归与浏览器运行结果。

最终全量回归：**461 项测试，103.908 秒，0 失败**。全部 9 个修改／新增 JS/MJS 文件通过 `node --check`，`git diff --check` 通过。独立 Chrome 真实播放检查、扩展 worker 流式回调检查及进度截图脚本均通过。`dashboard14_browser.mjs --reader-only` 退出码为 0，历史路由、参考检索／七维拆解和原有 20 个页面全部通过。

## 部署交接

由总控统一重启 18746，使默认策略迁移与后端进度接口生效。使用已绑定扩展的用户还需在 Chrome 扩展页重新加载本地扩展，并刷新已配对看板标签页；旧扩展仍能返回最终结果，但不会主动发送新增进度事件。独立 Chrome 与上传原件通道不需要扩展升级。未在真实平台账号上额外播放或调用付费模型，真实平台登录／风控仍遵循现有处理流程。

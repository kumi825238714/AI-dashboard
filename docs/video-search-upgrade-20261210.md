# 智能寻找参考视频升级验收 · 2026-12-10

执行人：Codex。范围：`#videoSearch`，复用现有采集器、DataX 审批账本、视觉预算与手动保存库。未向正式数据库写入测试数据，未重启或部署 18746。

## 已实现

- 浏览器扩展、三站登录、定时采集、视觉模型与密钥管理归入默认折叠设置；首屏仅请求原有 status、boxes、search 三个接口，保留所有既有选择器和五个示例。
- 接口搜片弹窗：默认免费 B 站；抖音、小红书需管理员明确选中并确认费用，每平台上限 USD 0.02，展示当日剩余预算。B 站复用 `jobs.run_free`，DataX 复用 `jobs.review`、`jobs.run_claimed`、`provider.collect`，保留来源、审批审计、1.1 秒间隔及原计费幂等键。
- 八种排序、四指标完整过滤、基于已采集指标与标题的 `craft_signals`，收藏/转发信号推荐结构/热点框。默认空词与 AI/教培检索提高完整指标和相关视频权重；新接口候选保留真实搜索命中来源。
- 无扩展时直接上传 MP4/MOV/M4V；有扩展时保留在线授权并提供上传替代入口。上传复用管理员审批、单片/当日次数与美元预算、视觉 JSON 校验和七维报告，处理成功后返回与 analysis GET 相同结构。
- FFmpeg 自动查找 PATH、`~/.local/bin/ffmpeg`、Homebrew 与 `/usr/local/bin`；真实容器解码、时长核验、最长边 512px Baseline JPEG、开头半秒及后续 STEP 覆盖、片尾连续采样。帧只在内存，原件及 Swift 临时目录自动清除，数据库只留摘要、证据与 SHA-256。
- 有音轨且 Swift 可用时自动运行现有本机听音，缺失或失败单独说明，不伪造声音证据；浏览器回复不能伪装本机声音证据。
- 手动库计数与绿色徽章、保存弹窗预选参考框并默认保存手动库；保存事件即时刷新计数与卡片。

## 接口与数据库

| 接口 | 请求 / 返回变化 |
| --- | --- |
| `POST /api/references/api-collect` | `query`（1–100 字）、`platforms`、16–80 字符 `request_id`、布尔 `paid_confirmed`；返回平台状态/任务/条数、关键词和最新 DataX 预算 |
| `POST /api/references/watch-file` | `content_id`、`snapshot_id`、`provider`（codex/kimi/deepseek）、`authorized`、`approve_calls`、`same_edition`、`extension`、base64 `file`；返回现有七维 analysis 结构 |
| `GET /api/references/search` | 可选 `sort`、`complete_metrics=1`；每条增加 `craft_signals` 与 `in_manual_library` |
| `GET /api/references/status` | 增加 `manual_count`、`api_budget`、`local_video`；boxes 原返回结构不变 |

新增表 `reference_api_request(id PRIMARY KEY, fingerprint, created, state, result)`，由现有 `reference_schedule.SCHEMA` 在服务器启动时幂等建表。其他表无破坏性变更；继续使用现有 tasks、audit、datax_calls、cost_ledger、reference_watch 与 manual_reference_library。

watch-file 仅允许本机回环、同源、无代理转发头、管理员权限；HTTP 上限 54 MiB，解码原片上限 40 MiB。已知时长容差 1.5 秒；未知时长按 FFmpeg 实测且不能超过 `reference_vision_policy.max_seconds`。

## 验证证据

所有测试数据库、原件和截图均在 `/tmp/`。单元测试调用供应商/视觉传输 fixture，不产生真实收费；FFmpeg 真实运行。

```sh
PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/kumi/.local/bin:$PATH" TMPDIR=/tmp python3 -B -m unittest discover -s tests -q
node --check web/reference_search.js
node --check checks/dashboard14_browser.mjs
node --check checks/video_search_upgrade_browser.mjs
git diff --check
```

全量结果：**452 项，0 失败，101.568 秒，OK**，见 `/tmp/video-search-upgrade-20261210/unittest-final.log`；全部修改 JS/MJS 的 `node --check` 与 `git diff --check` 通过。新增 13 项专项覆盖真实 HTTP 采集/上传、八种排序、来源命中、手动库、真实 FFmpeg、声音调用、预算、伪造文件/超限/代理拦截、幂等、浏览器伪造声音证据拦截。

`checks/dashboard14_browser.mjs --reader-only` 已通过所有历史路由与原 20 页验收；唯一契约更新是要求原四个参考链接及新增手动库链接同时存在。日志：`/tmp/video-search-upgrade-20261210/dashboard-browser.log`。

专项真实 Chrome：

```sh
TMPDIR=/tmp python3 -B checks/video_search_upgrade_server.py --copy-from data/module-14/workspace/intelligence.sqlite --folder /tmp/video-search-upgrade-20261210/release-browser-db --port 18779
node checks/video_search_upgrade_browser.mjs http://127.0.0.1:18779 /tmp/video-search-upgrade-20261210 /tmp/video-search-upgrade-20261210/synthetic.mp4
```

验收服务器仅复制正式库的只读 SQLite 备份到 `/tmp/`，关闭调度，不运行通用队列；B 站 UI 流程和模型输出使用明确标为“合成测试样本”的 fixture。实际浏览器执行上传、FFmpeg、HTTP 保存、计数与徽章更新。JSON：`/tmp/video-search-upgrade-20261210/video-search-browser.json`。

截图目录 `/tmp/video-search-upgrade-20261210/`：

- `video-search-1440-light.png`、`video-search-1440-dark.png`
- `video-search-390-light.png`、`video-search-390-dark.png`
- `api-search-modal.png`、`local-upload-panel.png`
- `local-upload-seven-dimensions.png`、`manual-save-modal.png`、`manual-saved-badge.png`

另行真实外部/本机运行：

- 免费 B 站实时按“AI 教程”抓回 17 条视频，成功保存 source_evidence 与快照，过滤 3 条非视频。实际任务 `1c629bc053eb4c9fa3cf96651e31a9a8`；数据库和结果仅在 `/tmp/video-search-upgrade-20261210/live-free/`。
- 本机 `/usr/bin/swift` 与 Apple SoundAnalysis 真实处理 2.2 秒合成带声视频，7 个时窗覆盖 0–2.2 秒，结果 `/tmp/video-search-upgrade-20261210/real-local-sound.json`。

## 修改文件

- `intelligence/reference_api.py`、`intelligence/reference_file.py`（新增功能）
- `intelligence/reference_schedule.py`、`intelligence/reference_search.py`、`intelligence/reference_watch.py`、`intelligence/materials.py`、`intelligence/service.py`
- `web/reference_search.js`、`web/reference_search.css`
- `tests/test_reference_upgrade.py`（新增 13 项）
- `checks/video_search_upgrade_server.py`、`checks/video_search_upgrade_browser.mjs`、`checks/dashboard14_browser.mjs`
- 本验收说明

## 限制与交接

- DataX 真实付费调用及真实在线视觉模型推理未执行，本次以标准账本与传输 mock 验证；上线后仍需用户逐次批准。
- 上游实际缺失指标保留 null，`view=full` 不代表供应商一定提供全部指标；完整指标筛选据实过滤。
- 本机声音是声音类别和时窗证据；不声称获得逐字转写或音乐版权授权。听音失败会保留画面拆解并显示缺失说明。
- 现有视觉校验继续拒绝全程同一帧、缺片尾等无法证明完整覆盖的文件。相同片长的不同作品无法自动区分，需操作者确认版本。
- 进程中断或收费结果不确定的接口请求保留原请求 ID 与账本；不会自动创建新付费任务，需先核对原记录。
- 无代码阻塞。待总控核验提交后统一重启 18746；新表随启动迁移。

# DataX 抖音三路检索与手动保存库

本次开发覆盖 01 各平台热点榜与 04 热点转原创。采集、付款和正式数据库升级仍须遵循项目审批；开发验收没有发起新的 DataX 实付请求，没有向正式数据库写入测试记录。

后续本机权限行为已按最新指令更新：`app.py serve` 默认免登录工作台，不再弹出角色切换拦截；详见 [本机工作台权限验收](local-workbench-access-acceptance.md)。下方原批次测试与截图保留为历史交付记录。

## 行为与接口

- 保留 `video_collection.collect(store, view, platform, sort)` 与 `POST /api/dashboard/collect-videos`，普通教培搜索仍使用原有 `AI 教程` 语义。
- `POST /api/dashboard/collect-douyin-three-way`：`{view, max_pages?:3, request_key?}` 创建/复用待审批批次；`{action:"approve_run", id}` 仅允许管理员批准并执行。`GET` 同一路径支持 `?id=` 或最近批次列表。
- 固定执行高赞视频榜 → AI 搜索 → AI教培搜索，每路去重、仅接受上游明确 `type=video` 的前 20 条；支持实际 DataX `page.next_cursor` 以及 `data.next_cursor/cursor` 格式，最大页数 1–5，默认 3。
- 热榜缺少四项互动指标时逐条调用详情。缺失值保持 `null`；每个子调用继续使用 provider 的审批日志、费用预留、1.1 秒间隔、回执核验和原幂等键。批次互斥租期、子任务稳定身份支持中断后继续；未核对回执会阻断后续调用。
- 默认 3 页 / 路的审批上限为 `$0.166`：热榜 `$0.002/页`，两路搜索各 `$0.020/页`，最多 20 条详情各 `$0.002`。新工作区默认每日预算改为 `$0.30`；已有工作区自定义预算不被覆盖。
- `GET /api/dashboard?search_batch=douyin_hot_top20|kw_ai_top20|kw_ai_edu_top20` 查看对应来源最近一次有命中的批次（最多 20 条）；卡片保留全部历史命中标签。新增 `favorites` 排序。
- `GET /api/references/resolve?content_id=...` 或 `?event_id=...`：返回最近有效成功 / 部分成功快照及真实 `snapshot_id/observed_at`，支持历史回退。
- `GET /api/references/manual`（也可 `GET /api/ops/manualLibrary`）：免密本机只读；筛选 `batch/platform/tag/q`，排序 `saved_at/heat/likes/comments/favorites/shares`；返回 `items/summary/total` 及参考框和项目关系。
- `POST /api/references/manual`（也可 `POST /api/ops/manualLibrary`），仅 editor/admin 并记录 audit：`save`（content_id 或 event_id、manual、boxes、project_id、tags、note）、`register_existing`（target）、`update`（标签/备注及可选 sync=true）、`remove`。保存到手动库、四框及原创项目绑定使用同一事务；失败整体回滚。
- 未采集的抖音 / 小红书链接创建待审批单作品快照；B站规范长链接免费直接采集。完成后用同一链接入库，可从任务证据反查短链接对应内容。
- `#manualLibrary` 独立导航已接通；保存按钮保持可点击，本机默认直接进入业务弹窗，显式只读模式显示权限 toast。手动库默认勾选，可单独保存；四项指标、人工标签、借鉴备注、分配参考框、原创项目、同步和移除均已接通。

## SQLite 增量结构

- `douyin_search_batch`：稳定 request_key、view、max_pages、cap_micros、审批人 / 时间、执行状态 / 租期 / 消息。
- `douyin_search_step`：`batch_id + step_key` 唯一，关联已有 tasks 和 datax_calls；不新建独立支付账本。
- `video_search_membership`：`batch_id + route + content_id` 唯一，同一路位置唯一；底表沿用 `platform + external_id` 去重。
- `manual_reference_library`：content_id 唯一，关联 raw_content 和 metric_snapshot；保存平台、外部 ID、标题 / 作者 / 链接 / 封面 / 时长、metrics_json、search_batches_json、tags_json、note、saved_by、saved_at、updated_at。移除手动库不删除冻结项目配方。
- metric_snapshot.analysis 新增 `source_content` 保存该次观测的元数据，历史回退不拼接失败刷新中的标题或链接；没有修改原始授权回包。

## 转发数无损修复

`intelligence.metric_repair.repair_shares(c, apply=False)` 默认只预览。仅处理 shares 为空、reposts 被标不可用而 shares 自身未 withheld / approximate、来源哈希匹配且原始条目确实存在于授权回包中的快照。`apply=True` 应放在经批准的事务内，重算受影响快照序列的派生指标；不改原始回包、raw 或其他计数。

验收副本预览和修复了 32 条历史误伤记录。正式库没有执行此函数。部署后也不会自动修复正式数据。

## 验收环境与命令

所有单测通过 TemporaryDirectory 使用临时库；写入浏览器验收使用 `/tmp/hotspot-manual-lib-20261210/qa/intelligence.sqlite`，该文件是正式库经 SQLite `mode=ro` 备份所得。服务使用 `--no-worker`，不运行定时业务或付费任务。

```sh
PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH" INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg TMPDIR=/tmp python3 -B -m unittest discover -s tests -q
node checks/dashboard14_browser.mjs http://127.0.0.1:18747 --reader-only /tmp/hotspot-manual-lib-20261210/overview.png
node checks/manual_library_browser.mjs http://127.0.0.1:18747 /tmp/hotspot-manual-lib-20261210/qa/access.json /tmp/hotspot-manual-lib-20261210
git diff --check
```

最终全量回归为 **403 tests / 81.140s / OK，0 失败**；最后的专项复核为 **10 tests / 3.974s / OK**。改动的全部 6 个 JS/MJS 已逐个执行 `node --check`，`git diff --check` 通过。专项测试覆盖纯视频分页 / 顺序 / 详情补全、审批与预算、并发幂等、原请求恢复、未结算收据、shares withheld 安全及修复、收藏排序、历史快照回退、CRUD / 原子回滚 / 项目冻结、单作品免费及审批采集、HTTP 权限与审计。

证据目录 `/tmp/hotspot-manual-lib-20261210/`：

- `unittest.log`：最终全量回归输出。
- `syntax-checks.txt`：JS 语法检查及 diff 检查。
- `browser-reader.log`：所有路由、刷新、归属、收藏排序和移动布局检查。
- `browser-manual-report.json`、`browser-manual.log`：真实浏览器的角色衔接、仅存手动库、徽章、编辑、同步、四框、项目绑定和移除。
- `hotspots-four-metrics-light.png`、`three-way-role-guide.png`、`save-role-guide.png`、`save-dialog.png`、`datax-batch-approval.png`。
- `manual-1440-light.png`、`manual-1440-dark.png`、`manual-390-light.png`、`manual-390-dark.png`：已逐项检查四维指标和浅深主题，390px 无水平溢出。
- `orca-manual-library-full.png`：Orca 内置浏览器实测全页截图。
- `qa/preparation.json`：只读备份、真实来源保存与副本修复记录。

## 部署边界

18746 当前运行旧正式服务（正式库，带 reference-worker）。按原要求执行 `node checks/dashboard14_browser.mjs http://127.0.0.1:18746 --reader-only` 已记录在 `browser-18746.log`：旧进程未加载新增接口，`manualLibrary` 返回“记录或接口不存在”。未擅自重启正式服务或迁移正式库；隔离 18747 的同一浏览器检查全部通过。协调者在消息 `msg_0b57b17550ec` 明确接受 18747 隔离验收替代，要求直接 Git 提交交付、保持 18746 不动；18746 预览服务由总控在提交后统一重启加载。

DataX 实付集成尚未进行；顺序、分页、预算与收据路径由真实 provider 代码配合隔离 transport 测试验证，并核对已有授权回包的分页结构。正式服务加载代码后，管理员仍须对具体批次审批。

# 本地看板 01–08 补充功能验收

2026 年 12 月 9 日，上海时间。范围为原先显示「待接入」的 21 项。仅在本机使用，未更新公网，未开采集调度器，也未调用模型、投流、视频生成或付费数据接口。

## 打开和权限

使用[本地看板](http://127.0.0.1:18746/#overview)。同一台电脑上可免密只读查看常规内容。经营金额、自有账号数据和投流方案需要切换到内容运营或管理员。游客访问这些页面只显示权限说明。原始录音只允许有权限的人员在本机试听。

如果服务已停止，可在项目目录重新启动。已有服务运行时无需重复启动。

```sh
python3 -B app.py --db data/module-14/workspace/intelligence.sqlite serve --no-worker --port 18746
```

## 逐模块交付

所有页面都使用标识符作为本地路由和接口后缀。例如 [其他行业分类](http://127.0.0.1:18746/#industries) 读取 `GET /api/ops/industries`。支持登记的页面通过 `POST /api/ops/<标识符>` 提交 JSON，服务端验证角色、操作、字段和业务状态。成功修改和审计在同一 SQLite 事务内提交。列表每页最多 25 条。

| 模块、提交 | 页面和 API 后缀 | 新增 SQLite 表 | 验收及使用边界 |
|---|---|---|---|
| 01 经营总览 · e3e5c30、763a0b6 | videoCost、adCost、roi | ops_receipt | 管理员登记实际收支，按项目、月份和币种筛选。验证重复提交、更正、作废、跨项目缺项与分币种计算。ROI 仅包含登记的视频与投流成本。各项目三项收支须齐全，总成本大于零。 |
| 02 热点中心 · c301b11 | industries | ops_industry_rule | 本地真实库 180 条，8 页。标题、摘要、标签可匹配多个行业，138 条未分类。管理员可新增、调整和恢复规则，不更改教培分类。 |
| 03 视频搜索与拆解 · e14fb97、b311f34 | motion、lighting、voiceAnalysis、musicAnalysis | ops_optics、ops_audio_observation | 49 个视频可关联。浏览器抽取授权无声画面，0.5 秒间隔、最多 60 秒，测量帧间灰度变化、亮度及对比度。独立人声用单声道 16 位 PCM WAV 测量，保留统计值。曲目只登记核实的曲名、署名与来源，按本地视频去重，不代表平台热榜。不提供音乐下载、试听或配乐。 |
| 04 短视频脚本库 · e98ae02 | scriptFavorites | ops_script_favorite | 在「全部脚本版本」按正文筛选、收藏指定版本。重复收藏幂等，取消收藏保留原文。验证两版脚本互不覆盖。 |
| 05 热点转原创 · 42827fa | motionRef、fusion | ops_brief | 动效参考只读实测结果。融合使用本地规则、当前选题、自有场景和可选结构或动效参考，不调用大模型。原库 4 条旧选题来源版本已变化。在内存副本重建 4 条有效选题，从 7 份报告中选取参考，保存并应用到 v2，回到待确认。未修改原库选题。 |
| 06 视频生产中心 · dd04636、3a6fffe | editPlan、shootPlan、takes | ops_production_plan、ops_take、ops_take_shot | 按审核通过且试读达标的脚本逐镜生成、复制、导出剪映手工清单和真人通告，旧版标记历史参考。录音管理仅接收获授权的人声或非音乐音效，PCM WAV 不超过 2 MiB 和 60 秒，存入本机，可试听、绑定、解绑和停用。已测时长越界、角色与停用。不会直接操控剪映或派发拍摄。 |
| 07 个人账号数据 · 57f6ada、fb86e73 | ownAccounts、accountForecast | ops_own_account、ops_account_day | 自有账号登记、每日手工输入或批量导入、冲突整批回滚、版本更正。预测为本地最小二乘外推，按实际日期计算并以同跨度回测。至少 3 个有效日期，最新日期缺指标时不预测。预测日期相对最新观测日，不自动视为今日数据。 |
| 08 智能投流 · 4560933、dd59da9 | adPotential、adBudget、adStrategy、adExecution、adReview | ops_ad_case、ops_ad_change | 同账号、同发布窗口比较不同作品，至少 3 条有效参照才计算分位。按手填成本假设和限额测算、生成策略、提交、退回或内部审批、导出执行单、人工登记实际回执和复盘。跨账号同号回执独立计账，关联凭据须在复盘页更正，失败整笔回滚。内部审批无法启动广告或授权付费。 |

07 的导入文件为 UTF-8 JSON 数组，最多 366 行且不超过 1 MiB。每行包含 `date`（YYYY-MM-DD）以及 `followers`（期末粉丝）、`views`（当日播放）、`likes`（当日点赞）、`leads`（当日线索）中至少一项。留空表示未知，0 表示实际为零。导入前选择对应账号，提供平台导出或观测依据。不要导入密钥和用户联系方式。

## 文件与测试

共用改动在 `intelligence/service.py`、`intelligence/operations.py`、`intelligence/ops_common.py`、`web/index.html`、`web/dashboard14.js`、`web/operations.js`、`web/operations.css`。各模块分别使用 `intelligence/ops_<名称>.py` 与 `web/ops_<名称>.js`，按顺序为 costs、industry、optics 和 audio、favorites、fusion、plans 和 takes、accounts、ads。计算另见 `intelligence/account_forecast.py` 和 `intelligence/ad_math.py`。

测试在 `tests/test_operations.py`、`tests/test_ops_*.py`、`tests/test_account_forecast.py`、`tests/test_ad_math.py` 与 `checks/dashboard14_browser.mjs`。本地开发逐项检查后再进入下一组。各行含共用回归，不累加为全量数。

| 模块 | 当轮结果 | 对应检查 |
|---|---:|---|
| 01 | 8 通过 | test_ops_costs、台账浏览器、只读权限和路由 |
| 02 | 4 通过 | test_ops_industry、行业规则、已接入口回归 |
| 03 | 8 通过 | test_ops_audio、test_ops_optics、真实 HTTP 与浏览器，另在全量加测视频解码 |
| 04 | 4 通过 | test_04_favorite_is_versioned、test_studio1820_ui、权限与路由 |
| 05 | 7 通过 | test_ops_fusion、test_dashboard_production、权限与路由 |
| 06 | 8 通过 | test_ops_plans、test_06_recording_rights_and_duration、test_speech_timing、权限与路由 |
| 07 | 8 通过 | test_account_forecast、test_07_snapshots_and_backtest、test_07_browser、权限与路由 |
| 08 | 初测 8，修正后 15 通过 | test_ad_math、test_08_*、test_ops_costs、台账联测与权限 |

以下全量回归使用临时目录的 imageio-ffmpeg 0.6.0。换机器时将 INTEL_FFMPEG 指向本机可执行文件。未安装 FFmpeg 时相关媒体测试会跳过。

```sh
INTEL_FFMPEG=/private/tmp/edu-ops-1209-media/imageio_ffmpeg/binaries/ffmpeg-macos-aarch64-v7.1 python3 -B -m unittest discover -q
node checks/dashboard14_browser.mjs http://127.0.0.1:18746 --reader-only
```

- 全量 291 项通过，0 跳过，37.384 秒。使用隔离数据库和临时 Chrome 配置。视频测试在本地生成无声测试画面，验证浏览器抽帧、报告和动效参考。测试样本不进入主库。
- 本地游客检查通过 8 组。12 个分组，39 个编号入口（含同期新增的「AI全网」），20 个原有主页面；手机宽度 390 像素。只读会话读取了 4 条选题和 7 份结构报告。Seedance 已验证可用模型数为 0。
- 对正在运行的本机服务逐个请求 21 个 GET 接口，均返回 HTTP 200。其中 10 个经营、个人账号与投流页仅返回隐私提示，11 个提供本地结果或明确空态。读取前后模型费用记录、DataXAPI 调用记录及任务数量不变。新增 13 张表验收时均为空，没有把隔离样本灌入实际工作区。

## 未验证或需另行授权

- 尚未取得实际收支凭据、自有账号后台导出、授权视频与人声、真实曲目归属、审核合格脚本及付费广告回执。相应流程已通过隔离测试，实际业务数据验收待补。
- 自动同步平台私有数据需要对应账号和接口权限。平台级曲目数据需要授权榜单或可核对的导出。当前不读取登录凭据，不绕过平台限制。
- 未接通真实广告下单、投放和扣款，未调用付费模型、外部采集或视频生成。正式投放需要广告账户权限、平台接口和单独预算批准。只提供平台回执可先完成本地复盘，不需要实际新投放。
- 建议先导入一组已脱敏的自有账号日数据和一条自有素材，再以一份审核脚本和一笔已发生的回执复核实际业务口径。

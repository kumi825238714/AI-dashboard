# 第一阶段 01–05 验收记录

2026 年 12 月 4 日（北京时间）核对。主库 `data/intelligence.sqlite` 有 47 条独立内容、50 个指标快照、7 份原始响应证据及 7 条采集状态。DataXAPI 的 4 个收费请求均已结算，合计 0.062 美元，最后一笔回执余额为 9.958 美元。B 站另用免费公开数据源。下述各库分别计数。

| 平台 | 独立内容 | 快照 | 实际执行 | 仍待验证 |
|---|---:|---:|---|---|
| 抖音 | 7 | 8 | 关键词搜索、同一视频详情复查 | 热榜、指定账号、1／6／24 小时补采 |
| 小红书 | 20 | 21 | 关键词搜索、同一视频笔记详情复查 | 话题、指定账号、评论采样、长周期补采 |
| 哔哩哔哩 | 20 | 21 | 19 条搜索结果、1 条额外详情、该详情复查 | 排行榜、指定 UP 主、带字幕内容的实采拆条 |

已在本机浏览器打开只读看板，核验了 47 条内容、50 张快照，并在小红书详情中看到两次观测时间、原始链接和证据入口。MCP 已配置为读取 macOS 钥匙串的本地桥接器，实际通过协议 2025-11-25 完成握手、列出 5 个工具，并通过免费账户工具核对到同一余额。

在项目根目录执行 `python3 -m unittest discover -s tests -v`，共 61 项测试通过。以下 SQL 使用 `sqlite3 -readonly data/intelligence.sqlite` 执行。仅第 02 节切换至 `sqlite3 -readonly data/keyword-live-v2.sqlite`。样本和队列数取自本次验收时点。

### 分项测试复查

| 模块 | 单独运行 | 已通过 |
|---|---|---:|
| 01 总控、权限、模型及跨模块幂等 | `python3 -B -m unittest tests.test_engine -v` | 12 |
| 02 独立分类与迁移 | `python3 -B -m unittest tests.test_taxonomy -v` | 5 |
| 03 抖音 | `python3 -B -m unittest tests.test_douyin -v` | 8 |
| 04 小红书 | `python3 -B -m unittest tests.test_xiaohongshu -v` | 9 |
| 05 哔哩哔哩 | `python3 -B -m unittest tests.test_bilibili -v` | 6 |
| 共享 DataXAPI 传输、账务恢复和 MCP | `python3 -B -m unittest tests.test_dataxapi tests.test_provider tests.test_mcp_bridge -v` | 21 |

四笔回执均由供应商免费收据接口再次确认，状态为 `settled`，各笔金额与本地实记一致。数据来源为 DataXAPI，北京时间 2026-12-04 00:04:23 至 00:04:57 取数。

## 01｜业务总控与任务调度

**实现位置。** `app.py`、`intelligence/jobs.py`、`store.py`、`service.py`、`insights.py`、`model.py` 及 `web/`。平台计费、核账及 MCP 连接位于 `intelligence/provider.py`、`dataxapi.py`、`mcp_bridge.py`。同段省略目录的 Python 文件均位于 `intelligence/`。

**接口与存储。** `POST /api/tasks` 创建任务，`POST /api/pipeline` 创建采集、趋势、市场、选题及行动建议的依赖链。`GET /api/tasks/{id}` 展示输入、输出、状态、日志和依赖。`POST /api/tasks/{id}/review` 审核费用或草稿，`POST /api/tasks/{id}/receipt` 核账。运行时使用 `tasks`、`deps`、`logs`、`schedules`、`usage`、`cost_ledger`、`datax_calls`、`attempts`、`datax_leases`、`provider_hold`，本地服务使用 `audit` 与 `tickets`。草稿可人工编辑和导出，业务总控只开放业务任务类型。

**执行结果。** 详情证据导入任务 `0221052ee48d4d9fb31b81fbc01d03ce` 完成后，以下任务沿 5 条依赖关系执行。报告读取最近 7 天已入库内容，匹配 40 条。

| 实际任务 | ID | 输出 |
|---|---|---|
| 趋势分析 | `9b1fd2708ce547748f2bf008b4c752e6` | 18 个监控主题 |
| 市场研究 | `d410a06080584983ae6e55096e65f92c` | 1 个需求类别 |
| 选题筛选 | `603e8e56b5f24aa9bda251f540a0579d` | 30 条候选 |
| 每日行动 | `879d25dc08af46faa5599b4a9372cb6a` | 1 条行动建议 |

```sql
SELECT t.kind, t.id, t.state, d.parent, json_extract(t.output,'$.matched_content') AS matched
FROM tasks t JOIN deps d ON d.task=t.id ORDER BY t.created;
SELECT state, datetime(at,'unixepoch','+8 hours') AS beijing_time
FROM logs WHERE task='827869b826f84fe5a429532c1616669a' ORDER BY seq;
SELECT endpoint, http_status, state, actual_micros/1000000.0 AS usd,
       json_extract(receipt,'$.balance_after') AS balance
FROM datax_calls ORDER BY at;
```

**模型与审核。** `script` 与 `seedance_prompt` 有费用审批、结构校验及草稿审核流程。在线选择 GPT-6.2 系列，离线走本机 Kimi 兼容接口。已验证路由和异常处理。当前环境已验证 OpenAI 网络连通，但未配置云端 OpenAI API 密钥，本机端口 8000 的模型列表请求返回 HTTP 401，尚无两端的真实生成结果。下一步在有模型权限的环境分别审批一个低预算草稿任务，核对模型返回、用量及审核后的版本。视频渲染和对外发布不在本阶段交付范围。

## 02｜行业关键词与分类中心

**实现位置。** `intelligence/taxonomy.py`、`tests/test_taxonomy.py`、`intelligence/catalog.py`、`store.py`、`jobs.py`、`insights.py`、`service.py`、`web/app.js`、`checks/keyword_acceptance.py`、`tests/test_engine.py`。

**接口与存储。** 管理员通过 `GET/POST /api/categories` 和 `PUT/DELETE /api/categories/{id}` 管理两级分类，通过 `POST /api/keywords`、`PUT /api/keywords/{id}`、`DELETE /api/keywords/{id}` 维护配置，`GET /api/keywords` 提供当前清单。`keywords` 保存两级分类、同义词、排除词、品牌标记、搜索组合、频率、优先级与启停状态。主库有 6 个一级分类、10 个二级分类、49 个初始词。分类由 `categories` 和 `keyword_categories` 保存，独立使用稳定 ID，管理员可建空分类、改名并同步关联关键词、删除空分类。平台周期在 `settings` 内维护。

**执行结果。** 在独立验收库先为“课程研发实测词”设置旧别名，再将采集和依赖分析入队。执行前改为新同义词 `Codex`。B 站采集任务 `633ecefe61164f28b83bbf908bf13c68` 实际使用新查询词，写入 19 个视频快照。趋势任务 `ade14194e5d848948af13ab6739e829d` 以自定义中文词归类，命中 19 条。独立详情任务完成后，复核趋势 `1de744494e2349b58c07716ff7c087ce` 命中 20 条。验收用词和数据保存在独立库。

```sql
SELECT k.term, json_extract(k.body,'$.synonyms') AS current_synonyms,
       json_extract(t.output,'$.query') AS executed_query,
       json_extract(t.output,'$.snapshots_added') AS collected
FROM tasks t JOIN keywords k ON k.id=json_extract(t.input,'$.keyword_id')
WHERE t.id='633ecefe61164f28b83bbf908bf13c68';
SELECT t.id, json_extract(j.value,'$.term') AS term, json_extract(j.value,'$.sample_count') AS n
FROM tasks t, json_each(t.output,'$.topics') j
WHERE t.kind='trend' AND json_extract(j.value,'$.term')='课程研发实测词' ORDER BY t.created;
```

**复验。** `python3 checks/keyword_acceptance.py --db data/keyword-live-repeat.sqlite` 可用一个尚不存在的独立文件重新运行免费查询，实时结果数将随平台变化。此次真实变更验证覆盖了 B 站同义词搜索和下游归类。其他平台组合词更新的费用与结果可在下一次业务采集时一并核对。

## 采集模块共用的查询与表

三个平台统一使用 `POST /api/tasks` 提交采集，任务输入包含 `platform`、`scope` 及相应的 `keyword_id`、`query` 或 `target`。前端按平台独立筛选，读取 `GET /api/content?platform=平台名`、`GET /api/content/{id}`、`GET /api/evidence/{id}` 与 `GET /api/status`。详情页展示原链接、采集时间、原始指标、变化窗口、派生比率及原始响应。

`raw_content` 按平台与外部 ID 去重。`metric_snapshot` 保存观测时点、源字段、绝对值、派生量及独立分析。`source_evidence` 保存返回、采集时间和摘要哈希。`collection_status` 记录任务结果。热门跟踪池已按首次发现时间创建 1／6／24 小时任务。核验时每个窗口有抖音 7 项、小红书 12 项、B 站 15 项。收费追踪任务处于待审批状态，B 站追踪任务已排队。本次三个短窗口复查均早于 1 小时，尚未完成真实到期长测。

```sql
SELECT r.platform, count(DISTINCT r.id) AS content, count(s.id) AS snapshots
FROM raw_content r JOIN metric_snapshot s ON s.content=r.id GROUP BY r.platform;
SELECT json_extract(input,'$.platform') AS platform, json_extract(input,'$.tracking_hour') AS hours,
       state, count(*) AS tasks
FROM tasks WHERE json_type(input,'$.tracking_hour') IS NOT NULL GROUP BY 1,2,3;
```

## 03｜抖音热点采集

**实现位置与接口。** `intelligence/douyin.py`、`dataxapi.py`、`provider.py`、`tests/test_douyin.py`、`tests/test_dataxapi.py`。支持 DataXAPI 热搜／视频榜、关键词、账号作品和视频详情，结果写入上述四表。原始热度与视频互动各自保留。前三秒分析依赖实际带时间码的字幕。

**执行结果。** 搜索任务 `827869b826f84fe5a429532c1616669a` 写入 7 条视频，费用 0.020 美元。详情任务 `c230d931be6c4f3b81563dc4617cbe7d` 对其中 1 条再观测，费用 0.002 美元。两次快照约隔 3.82 秒，可比的赞评藏转差值均为 0。8 个快照均无播放量，按播放计算的比率为空。

```sql
SELECT cs.task, cs.scope, cs.status, cs.count, cs.evidence
FROM collection_status cs WHERE cs.platform='douyin' ORDER BY cs.at;
SELECT s.id, json_extract(s.metrics,'$.views') AS views, json_extract(s.derived,'$.rates.likes_per_view') AS like_rate,
       json_extract(s.derived,'$.window_seconds') AS seconds, json_extract(s.derived,'$.change') AS changes
FROM metric_snapshot s JOIN raw_content r ON r.id=s.content WHERE r.platform='douyin' ORDER BY s.at;
```

**后续核验。** 搜索与详情已实测。榜单、指定同行账号及快速增长判定仍需在业务预算内取样。此次样本未取得开场字幕或画面，前三秒吸引力、剧情与镜头效果暂无实测结论。

## 04｜小红书热点采集

**实现位置与接口。** `intelligence/xiaohongshu.py`、`dataxapi.py`、`provider.py`、`tests/test_xiaohongshu.py`。支持 DataXAPI 创作灵感榜、关键词、账号、话题、笔记详情和评论。写入共用四表，保留笔记类型、原文取得情况、评论样本数及需求信号来源。

**执行结果。** 搜索任务 `4724a6d94f4b4b34904af746662237f5` 写入 20 条笔记，图文、视频各 10 条。详情任务 `07a022bf25fa4308aad852b18f15e904` 形成第 21 个快照，和首次观测相隔约 10.83 秒。两次调用各 0.020 美元。4 条笔记命中需求表达，其中 3 条来自正文、1 条来自标题。此次评论正文样本为 0。21 个快照均无播放量和粉丝数，可比快照的赞评藏转差值为 0。

```sql
SELECT cs.task, cs.scope, cs.count, cs.evidence FROM collection_status cs WHERE cs.platform='xiaohongshu';
SELECT json_extract(r.body,'$.content_type') AS format, count(DISTINCT r.id) AS notes,
       count(*) AS snapshots, count(json_extract(s.metrics,'$.views')) AS known_views
FROM raw_content r JOIN metric_snapshot s ON s.content=r.id WHERE r.platform='xiaohongshu' GROUP BY 1;
SELECT json_extract(j.value,'$.field') AS source_field, count(DISTINCT r.id) AS notes
FROM raw_content r JOIN metric_snapshot s ON s.content=r.id, json_each(s.analysis,'$.demand_signals') j
WHERE r.platform='xiaohongshu' GROUP BY 1;
```

**后续核验。** 热门、话题、账号及评论接口已做契约测试，下一步可审批一笔定向评论采集，核对评论所属笔记与真实样本数。封面设计和镜头效果仍需实际素材分析，本次所见需求表达仅描述采到的样本。

## 05｜哔哩哔哩热点采集

**实现位置与接口。** `intelligence/bilibili.py`、`jobs.py`、`insights.py`、`tests/test_bilibili.py`。适配 B 站公开的科技区排行、视频搜索、指定 UP 主作品及视频详情，使用共用四表。另保存投币、弹幕、播放等 B 站指标，支持有证据的主题选题及按授权字幕拆条。

**执行结果。** 供应商网络可用性会波动，早先科技榜返回 `-352`，指定 UP 主接口返回 `-799`，一次关键词实测收到 HTTP 412。后续受理的搜索和详情仍可按任务证据独立核实。主库导入任务 `7219988bcc93454fab34fd2d15c71e91` 和 `0221052ee48d4d9fb31b81fbc01d03ce` 分别写入真实公开搜索的 19 个视频及另一条视频详情，保留采样时间与上游响应。详情采集任务 `cb7c9f70bf1441ecba8375dbb73cacee` 在线复查，形成第 21 个快照。该视频前后间隔约 1,495 秒，所见播放、点赞、投币、收藏、弹幕、评论和分享差值均为 0。第 02 节的独立库另有可核查的在线搜索与详情采集任务。

```sql
SELECT task, scope, status, count, evidence FROM collection_status WHERE platform='bilibili' ORDER BY at;
SELECT count(DISTINCT CASE WHEN json_array_length(s.analysis,'$.topic_ideas')>0 THEN r.id END) AS with_ideas,
       count(DISTINCT CASE WHEN json_array_length(s.analysis,'$.segments')>0 THEN r.id END) AS with_segments,
       count(json_extract(s.metrics,'$.views')) AS snapshots_with_views
FROM raw_content r JOIN metric_snapshot s ON s.content=r.id WHERE r.platform='bilibili';
```

**后续核验。** 20 个视频形成主题级选题，21 个观测均有真实播放数。全部分析基于元数据，带时间码的片段数为 0。带字幕拆条只在测试输入上通过校验。后续可用取得授权的字幕核验时间码和出处，按配置周期观察真实变化，并核验可达的科技榜及指定 UP 主接口。

## 续开发复查 · 2026 年 12 月 4 日

### 01 业务总控

提交 `590eb5a` 修改 `intelligence/jobs.py`、`intelligence/service.py`、`web/app.js` 和 `tests/test_engine.py`。运营可从内容详情一次创建脚本与 Seedance 提示词，接口为 `POST /api/creation-pipeline`。沿用 tasks、deps、logs 和已有账本。相同业务输入复用任务，管理员审核脚本后才能审核相应提示词。人工编辑、审核与模型费用审批各有独立记录。

在独立 SQLite 库，用已采集的真实 B 站来源创建脚本 `76e054d47a464adf886077c24b2f27af` 与依赖提示词 `69eaff6e80eb4f37b1eae8a41febd2b7`。实际尝试执行脚本时因缺少凭据进入 blocked，提示词待审批，模型账本 0 行。人工草稿、越权、幂等、依赖与审核门禁通过 HTTP 回归。全量测试 `python3 -B -m unittest discover -s tests -q` 通过 66 项，`node --check web/app.js` 通过。真实模型生成仍需有效服务凭据及费用授权。

### 03 抖音

`f845e89` 和 `7cd99c3` 修改采集判定、配置、趋势评分、内容详情、CLI、数据库初始化、前端及对应测试。新增 `material_analysis` 将授权原片哈希、来源、算法版本和分析附到特定快照；同一素材重复导入复用记录。命令见 README 的“授权素材复核”。`GET /api/content` 及详情的 `derived.rapid_growth` 使用管理员可调的最短观测窗口及每小时互动净增阈值，默认 60 分钟、100 次。趋势与选题评分读取同一判定。

复查真实数据，7 个视频、8 个快照，7 个首拍；视频 `7706200422771428635` 的两次观测相隔 3.821 秒，四类互动增量均为零，返回窗口过短。原始链接、证据、采集状态和时间均可查。自制隔离视频通过真实 FFmpeg 解码，取得前三秒 6 个采样点，同时验证文件损坏拒绝入库。运行全套 unittest（`INTEL_FFMPEG` 指向可执行文件）71 项通过，前端语法检查通过。未取得业务原片、观众留存、合格窗口的快速增长样本；新增热榜、同行及 1／6／24 小时 DataXAPI 调用按用户要求暂停。

### 04 小红书

本机命令 `analyze-material xiaohongshu` 支持以笔记 ID 关联授权封面或视频。沿用 03 的素材证据表；低粉高收藏使用粉丝与收藏原数和可配置阈值。内容详情可查收藏及其分母、关联评论和独立素材分析。可见性过滤保留原始回执。市场研究按父笔记归并相同评论，以真实样本计数。

已有真实数据为 10 篇图文、10 篇视频、21 个快照。21 个快照均有收藏数和正文，播放、粉丝、已获评论样本及可用封面地址均未取得。低粉高收藏与收藏率返回 null；正文与标题上的需求信号和评论样本分别处理。36 个待审批的 1／6／24 小时跟踪任务分属 12 篇笔记。自制图像、短片在隔离库验证了灰阶分区与视频取样，以及图文拒收视频。真实封面设计、视频画面和评论实采仍需原片／授权导出或新预算。

04 涉及 app.py、intelligence 下的 materials、service、xiaohongshu、insights，web/app.js 和两份素材／评论回归测试。合并复查用真实库副本读出 20 篇笔记、21 次观测及 0 条可见评论，逐项检查原始回执未发现不可用字段与非空值冲突。全量 unittest 通过 77 项，前端语法检查通过。

### 05 哔哩哔哩

修改 app.py、intelligence 下的 subtitles、bilibili、materials、tests/test_bilibili.py 和 tests/test_subtitles.py。新增同一授权素材命令对 VTT、SRT 与 B 站 JSON 字幕的支持。分 P 视频校验来源与时长；字幕解析保留原始时间与文字，以匹配词生成原创练习题。字幕、作者简介章节与仅凭元数据的选题在不同字段保存，沿用素材证据表。全量 unittest 通过 80 项，B 站及字幕专项 9 项通过。

免费官方排行榜任务 `6ded3398b5c9409dbeb01aaefa843db4` 采到 97 条；独立库累计 97 个视频、101 个快照。4 个详情均成功。视频 BV1S8ZCYsEB9 的详情任务 `dba928f95a0243039a5cbead4d716891` 对应证据 `29cbb8e557724c719b10de289224c157`。真实响应复算任务 `549729400b1c487193466460dfcd5ce9` 解析出作者简介中的 6 个章节，第一章从 21 秒开始，字幕片段 0 个。主库另有 15 个已完成的 1 小时任务，6／24 小时各有 15 个待到期任务。UP 主 33795373 的免费接口任务 `be935e3921284be9ab072bd56080202e` 返回 -799；目前没有真实授权字幕文件。测试中的三种字幕格式均为自制隔离样本。

### 07 全网 AI 行业情报

新增 industry feeds 的固定来源解析器 intelligence/webintel.py、授权文章清洗与资讯清单 intelligence/articles.py，接入 jobs、catalog、store、service 及前端。沿用四类采集表和任务记录。通过 `POST /api/tasks` 提交 `platform=webintel,scope=feed,source=来源键`。`GET /api/web-intelligence` 展示来源类型、可信度、发布时间、发现时间、原始链接、分类和选题。逐条授权导入可附 original_url，清单合并同一原文的转载，保留引用记录。来源定时计划默认关闭。

独立库真实网络任务分别为 OpenAI 动态 `b30e532befd446beadea3a9aaed1114c` 30 条、Google AI `e91c7a52e54c4c319dc5644fc0a8b1f0` 20 条、OpenAI Codex 官方 GitHub 发行版 `856bae98e2b9422499fe24d8444c7066` 10 条、千问 Qwen Code 官方 GitHub 发行版 `72052713518140d3877bf4017c1c9a20` 10 条。70 条均含发布时间，4 个原始返回可追溯，39 条命中当前教培词库；待分类者保留原文。微信公众号、知乎和媒体支持合法授权文章导入，未开展登录采集或全站抓取。

全量测试 89 项通过，运营端、公开端 JavaScript 语法检查通过。临时 HTTP 服务的只读角色实际收到 HTTP 200、70 条资讯、39 条教培选题。静态发布包在独立真实库上导出 70 条一手资讯，本轮未上线。可复查的隔离证据保存在 `data/acceptance-20261204/`，其中 07-web.sqlite 为四个来源的原始采集库快照。

### 08 数据治理与历史数据库

迁移沿用 raw_content 和 metric_snapshot，新增 content_item 统一视图、hotspot_event 及成员／候选／人工决定表。production_task、topic、script、prompt 复用已有任务与输出，增加草稿版本归档、storyboard 和 publish_metric。实现集中于 intelligence/events.py、quality.py、entities.py，接入 store、catalog、jobs、insights、service、本机看板和公开源状态。接口及配置见 README 的“数据治理与历史库”。

在主库的独立副本 `data/acceptance-20261204/08-governance.sqlite` 上应用迁移，47 条主记录、65 张指标快照。真实 B 站原始返回按原时间重复导入任务 `49906bb9888444ab81d09895e1ca3682`，任务成功、新增快照 0、主记录数及快照数不变。SQLite 完整性检查通过，外键异常 0。47 条社交内容有缺失字段，均显示 partial；有 15 个可算的 1 小时窗口。例如快照 33 至 55 实际间隔 3601.46 秒，播放净增 76。当前样本没有 6／24 小时、7／30 天真实历史基准，返回空值及原因。

在独立内存副本复查，社交库 47 条内容生成 47 个事件，真实资讯库 70 条生成 70 个事件、54 对待审候选。两个真实库均未出现达到自动阈值的跨平台同题，自动合并、人工拆分及重建持久性由专门的隔离样本检验。一小时窗口、来源、质量、百分位和审核权限均可经 API 复核。

最终全量测试 111 项通过，两个前端脚本语法检查通过。抖音视频 7706200422771428635 的点赞 26565，在 7 条同平台同类型样本中为 P83.33，算法版本 native-observations-v1。旧库可映射 30 条已有选题候选，既有分镜和发布表现均为空；版本归档与新增分镜、发布观测通过隔离用例实际写读。

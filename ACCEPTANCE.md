# 第一阶段 01–05 验收记录

## 2026-12-10 新增短视频脚本库

在独立 `script-library` Worktree 完成，未部署生产或写入正式数据库。三类来源、四层结构、七维检索、冻结版本与收藏、母版抽离、两种复制、热点/融合套用、长短稿制作交付、发布回流及账号结构推荐已接通。模型不可用时仍可人工编辑、保存、复制与导出。

- 全量 `python3 -B -m unittest discover -s tests -v`：**365 项通过，0 失败，0 跳过，57.916 秒**，包含原 347 项及新增 18 项。
- 4 个新增/修改前端 JS 与 1 个浏览器验收 MJS 的 `node --check` 全部通过。
- 自动化浏览器使用真实 HTTP LocalServer 和隔离 Chrome，验证 1440px 与 390px 的编辑、历史差异、冻结收藏、复制、发布登记、真人通告和权限；旧编剧/提示词浏览器用例保持通过。
- Orca 浏览器在 `/tmp/` 正式库只读副本上检查 7 个入口，1440px/390px 均无横向溢出、控制台无错误，并实际导入一份已有视频结构报告；费用/调用记录数量未增加。
- 已知外部边界：没有真实自有账号高表现回执供业务效果验证；没有调用在线模型、私有平台自动同步、Seedance 实际生成或剪映自动执行。报告缺失的原片镜头切点不伪造，导入时间轴为明确标注的创作建议。

接口、7 张增量 SQLite 表、修改文件、测试命令、截图、日志和后续操作见 [完整脚本库交付报告](docs/script-library-acceptance.md)。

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

### 09 教培热点分类与生产准入

新增 intelligence/classifier.py（中英文规则、原文证据、维度和可配置权重）、hotspots.py（事件卡和 D 类人工审核）、evaluation.py（冻结输入、标注版本和评估）。接入调度、审核、实际模型执行前的准入、配置、运营和公开前端。新增 hotspot_review、education_eval_sample 和 education_eval_label，复用热点事件及资料快照。接口与复算命令见 README。两份参考标签、复算程序位于 checks/。自动分类任务、人工审核、Codex 辅助标注各自留痕。E 类在生成任务创建时被拦截；已审批任务在来源变为 E 类后会在模型调用前进入 blocked，回归用例验证费用为零。

独立验收库合并此前实际采集的社交平台和官方资讯，保留各条原始观测及来源身份。共 117 条内容、135 个指标快照。任务 `8f2f46f715c74677b3276cf045408713` 实际生成 117 张热点卡，A 42、B 32、C 16、D 0、E 27。有 90 张可进入逐任务人工创作流程，其中 17 张达到自动优先门槛。D 类双项审核及输入变化导致旧审核失效通过隔离回归测试。本批真实来源没有 D 类通过案例。

应用户要求由 Codex 给出类别、相关度和理由。25 条参考标注先在提交 `c323145` 冻结，其中 20 条来自真实采集、5 条为验收情境。v1 分类与标签一致 19/25，相关度平均绝对误差 31.00 分。改进直接学习措辞及官方功能介绍的识别后，v2 在同一参考集一致 23/25，平均绝对误差 21.16 分。另用提交 `8f80d17` 冻结的 10 条留出样本复核，类别一致 8/10，平均绝对误差 23.90 分。这 10 条未提供给规则开发方。标注者为 Codex；人类独立标注数为 0，人工准确率字段为 null。样本量与各类占比不支持推断线上总体准确率。

实际无头 Chrome 打开本机运营看板，显示 117 张卡，标注面板可读全部 35 条 Codex 判断与理由；独立静态包用匿名浏览器打开，显示 89 条经公开投影的热点。全量 `python3 -B -m unittest discover -s tests -q`（配置可运行 FFmpeg）135 项通过，运营端与公开端 JavaScript 语法和 `git diff --check` 均通过。本轮新付费调用 0 次。证据库、评估 JSON 和未发布的静态包保存在 data/acceptance-20261204/。

### 09 逐条标注与复核

相关度为 0–100 分。前 25 条属于参考集，其后 10 条属于独立留出集。下表同时展示 Codex 的判断和 v2 实际预测。内容标题为空时使用已取得正文的简短摘录。

| 分组 | 题目 | Codex 类别／分数 | v2 类别／分数 | 标注依据 | 来源 |
|---|---|---|---|---|---|
| 参考 | 【2026最新Codex】Codex保姆级完整教程-Codex新手保姆级教程-最强AI助手！从入门到进阶，22分钟速通Codex！【附教程文档… | A／94 | A／69 | 面向新手的 Codex 安装及使用教程；产品效果宣传需另核。 | [哔哩哔哩](https://www.bilibili.com/video/BV1BVEs6LENZ/) |
| 参考 | iPad能用codex了？再也不会压泡面了！ | A／87 | A／69 | 有明确的 iPad 使用场景和手把手教学目标。 | [哔哩哔哩](https://www.bilibili.com/video/BV1DAab61Est/) |
| 参考 | 2026年11月全B站最细Codex App 保姆级全攻略【从安装到使用】海量实战教程， 一期精通Codex | A／92 | A／69 | 标题承诺从安装到使用的实战教程；简介未补充细节。 | [哔哩哔哩](https://www.bilibili.com/video/BV1GP1QzhEEk/) |
| 参考 | ChatGPT 一直说权限不够？我从 Work 切到 Codex，才把任务接上 | A／94 | A／69 | 作者记录了实际权限报错和恢复任务的操作过程。 | [哔哩哔哩](https://www.bilibili.com/video/BV1HVkizbEua/) |
| 参考 | Codex手机号验证，从注册到使用，一分钟教会你！ | A／77 | A／69 | 一分钟注册及验证教学有具体技能点，教学范围较窄。 | [哔哩哔哩](https://www.bilibili.com/video/BV1JG1rzLEF7/) |
| 参考 | 普通人从零开始学 AI，到底应该从哪里入门。 | A／95 | A／69 | 有面向普通人的 AI 自学路线与具体使用场景。 | [抖音](https://www.douyin.com/video/7652970718400971185) |
| 参考 | 一百分钟，带你从零学会AI，全程干货！AI保姆级入门教程 | A／93 | A／76 | 面向零基础的理论与使用教程，适合拆为知识点。 | [抖音](https://www.douyin.com/video/7671310685409676553) |
| 参考 | 0基础，带你做出你人生第一个AI视频！ | A／90 | A／76 | 明确教初学者制作首条 AI 视频。 | [抖音](https://www.douyin.com/video/7676216498687462706) |
| 参考 | 新手学AI从哪开始？15分钟带你上手豆包工作 | A／95 | A／69 | 有具体产品、入门受众和上手目标。 | [抖音](https://www.douyin.com/video/7687190652404157723) |
| 参考 | 全网最详细的 AI 入门课 | A／93 | A／69 | 入门课围绕一系列实际 AI 技术术语。 | [抖音](https://www.douyin.com/video/7706200422771428635) |
| 参考 | The Gemini app is now available on lower-memory Android devices. | B／76 | B／54 | 官方公告扩大 Gemini 设备支持，可用作设备适配说明。 | [官方资讯](https://blog.google/innovation-and-ai/products/gemini-app/gemini-lower-memory-devices/) |
| 参考 | Bringing dots to more people in ChatGPT | B／79 | B／54 | ChatGPT 功能开放，适合演示应用场景。 | [官方资讯](https://openai.com/index/bringing-dots-to-more-people-in-chatgpt) |
| 参考 | Gemini Decisions API: Fast, calibrated multimodal decisions | B／85 | B／54 | 新的模型接口和多模态决策功能提供具体教学切口。 | [官方资讯](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/) |
| 参考 | Introducing Tool Retrieval in the Gemini API | B／90 | B／60 | 官方 API 功能同时涉及工具检索和 Token 成本。 | [官方资讯](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-api-tool-retrieval/) |
| 参考 | OpenAI and AWS expand partnership at re:Invent | C／51 | C／48 | 企业合作与 AI 部署新闻，需要另找有证据的教学案例。 | [官方资讯](https://openai.com/index/openai-aws-reinvent-2026) |
| 参考 | 大部分人学AI，完全可以按照这四步！ | A／88 | A／69 | 标题有直接的分步学习目标，当前正文提供的步骤细节较少。 | [小红书](https://www.xiaohongshu.com/explore/68c805c2000000001d034b88) |
| 参考 | 2026年必须掌握的AI技能 #人工智能 #大模型 #ai #AI工具 #姜学长 | A／72 | A／69 | 聚焦 AI 技能学习，原始材料缺少具体技能演示。 | [小红书](https://www.xiaohongshu.com/explore/6999bc57000000000a02c42f) |
| 参考 | 新手小白快速入门AI编程vibecoding | A／94 | A／80 | 用户和知识点明确，面向零基础 AI 编程。 | [小红书](https://www.xiaohongshu.com/explore/69eb6254000000001a02e649) |
| 参考 | AI的七层关系，你搞懂了几层？ | A／90 | C／57 | 解释提示词、智能体、Token 和上下文的关系。 | [小红书](https://www.xiaohongshu.com/explore/69fc3dbd000000003701c6a6) |
| 参考 | AI小白必看｜14天入门路线图，从0到1搞定 | A／95 | A／80 | 14 天入门学习路线直接面向初学者。 | [小红书](https://www.xiaohongshu.com/explore/6a1a408f0000000035021a17) |
| 参考 | 零基础 RAG 实操课：用自己的文档做检索问答。 | A／98 | A／76 | 直接面向初学者，有具体实操产出。 | 验收情境 |
| 参考 | 产品官方公告：新版本增加多模态输入。 | B／78 | B／54 | 产品功能更新可转成输入方式演示；原文没有课程。 | 验收情境 |
| 参考 | 算力行业报告分析大模型推理的能耗与成本。 | C／68 | C／48 | 行业技术报告可解释推理成本，面向有基础的学习者。 | 验收情境 |
| 参考 | 博物馆开放馆藏：随公告附经馆方核实的 AI 图像辨识误判案例。 | D／62 | E／0 | 主事件是文化开放，馆方实例提供了讨论识别局限的自然关联，须审核。 | 验收情境 |
| 参考 | 本地业余足球联赛公布决赛比分。 | E／0 | E／0 | 比分本身没有 AI 关联或教学证据。 | 验收情境 |
| 留出 | 再见Codex!手把手教你爽用Gemini反重力 | A／85 | A／69 | 明确以手把手演示介绍具体 AI 产品；材料以标题为主。 | [哔哩哔哩](https://www.bilibili.com/video/BV1KPkizvETN/) |
| 留出 | codex下载安装教程（2026全新版本）小白学习codex使用教程必看，codex安装教程 | A／92 | A／69 | 有面向初学者的下载、安装和使用教程。 | [哔哩哔哩](https://www.bilibili.com/video/BV1Kk1CzYEEJ/) |
| 留出 | AI入门必备知识：讲透8大AI核心概念，小白也能看懂！ | A／94 | A／69 | 为小白讲解八个 AI 核心概念。 | [抖音](https://www.douyin.com/video/7708649221955636531) |
| 留出 | 普通人入门 ai 超级简单方法 | A／86 | A／69 | 明示四步 AI 入门方法，受众清晰。 | [抖音](https://www.douyin.com/video/7714500764169304015) |
| 留出 | Connected intelligence for in-house legal | A／78 | C／57 | 官方面向企业法律团队的教学研讨，涉及 AI 工作流应用。 | [官方资讯](https://openai.com/business/learn/connected-intelligence-for-in-house-legal) |
| 留出 | New Ask Maps features to help with holiday travel and prep | B／73 | E／0 | 谷歌官方 AI 分类下的功能更新，展示出行场景的产品用法。 | [官方资讯](https://blog.google/products-and-platforms/products/maps/ask-maps-holiday-travel-features-2026/) |
| 留出 | 普通人学AI，如何入门 | A／93 | A／69 | 面向普通人的 AI 学习起点和认知路线。 | [小红书](https://www.xiaohongshu.com/explore/6a34d190000000002102320a) |
| 留出 | 零基础 AI Agent 学习路线图 —— 实践版！ | A／96 | A／69 | 明确面向零基础的智能体实战学习路线与开源资料。 | [小红书](https://www.xiaohongshu.com/explore/6a4b7bda000000001700aab7) |
| 留出 | 高校研究团队发表大模型推理芯片对比报告，给出吞吐量测试条件和误差范围。 | C／70 | C／57 | 技术研究可用于解释性能测量，但材料不是直接授课。 | 验收情境 |
| 留出 | 周末城际列车时刻调整，车站发布了新版停靠时间表。 | E／0 | E／0 | 铁路运行信息没有 AI 相关事实或教学材料。 | 验收情境 |

## 国内 AI 来源与公网游客更新（2026-12-04）

本轮从上一版公开快照对应数据库的独立副本执行免费采集。DeepSeek、MiniMax、Kimi 官网分别取得 18、18、7 条。云南省科技厅和昆明市教育体育局分别取得 1、7 条。B 站关键词搜索返回 HTTP 412，免费科技榜中的 12 条 AI 视频有原始发布时间，最新为 2025-04-02。抖音 7 条和小红书 19 条沿用此前的真实观测。两张表仅收录上述来源且通过 AI 主题检查的内容，未使用付费接口。

最终分类任务为 `9035941509de434da07d459b3efda420`，使用 `education-rules-v3`，在 B 站补充采集完成后复算。北京时间 04:24:59 的归档 SHA-256 为 `7c0a9f621ed7d037f72a565ded35d676c1768febae7751356b1d243c22307c4c`。在原 IP 路径匿名请求四个文件均得到 HTTP 200，逐字节与归档一致。Chrome 无痕窗口直接访问两个栏目，行业资讯显示 89 条，教培热点显示 63 条，两栏均能查看昆明市教育体育局的人工智能素养培训原文。云端未发现匹配的定时采集发布任务，游客页前台每 60 秒重读已发布快照。运行回执位于 `data/public-live/run-receipt-20261204.json`。

新增命令为 `app.py refresh-public`，既有公开 JSON 路径继续使用。资讯与热点增加按日精度的发布日期，热点另显示来源和观测时间。复用原有数据库结构。完整测试使用 `INTEL_FFMPEG=/private/tmp/codex-ffmpeg-wheel/ffmpeg python3 -B -m unittest discover -q`，149 项全部通过。公开页及运营页的 JavaScript 语法检查通过。

## 云端定时器与游客分类分页（2026-12-04）

运行文件包括 `deploy/hourly/` 下的打包器、安装器与 systemd 单元，`intelligence/hourly_publish.py`、`public_continuity.py`、`public_export.py`、`public_refresh.py`、`public_release.py`，以及 `public_web/public.js` 和 `web/style.css`。游客继续读取原有静态 JSON 路径。私库复用现有表结构，每轮运行回执另存为 JSON。三组新增回归用例分别覆盖分页、历史数据衔接和发布失败时保留上一版。

北京时间 04:50:25 至 04:50:29，在本机隔离目录以空私库、已上线静态快照及真实公开来源演练。DeepSeek、MiniMax、Kimi、云南省科技厅、昆明市教育体育局分别取得 18、18、7、1、7 条。Kimi 来源为 partial，B 站关键词请求受限，免费科技榜返回 12 条。分类任务 `bfe01a14c4484f9686fae96af816797f` 成功，结合已公开的历史记录输出 89 条资讯与 63 条热点。DataXAPI 和模型调用均为 0。回执在 `data/hourly-20261204/local-rehearsal-09b1qoml/private/last-run.json`。本机完整回归 156 项通过，包含 Chrome 筛选、翻页和空结果测试。

上线前匿名访问得到 04:24:59 的快照，SHA-256 为 `117b780c69f8db8b317da82fa62b0211b1b33df069920d1ab6f20b49f5ce00dc`。通过阿里云云助手将白名单运行包部署到原 ECS，归档 SHA-256 为 `688d996c42d778a89c28aaf22d4a61fdb12d28233473a6ebf78527eb37d5d4c5`。云端运行环境为 Python 3.10.12、SQLite 3.37.2 和 systemd 249。

北京时间 05:00:00，服务器定时器自行触发。运行 ID 为 `5eda311836da41ff898389e5a7f4d103`。05:00:08 发布成功，服务退出码 0。分类任务 `17b433ab261140f08aca631352a99cbb` 处理 55 条记录。本轮 DataXAPI 流水增加 0 次，模型流水增加 0 次。定时器已启用，实测下一次计划为 06:00:00。运行回执保存在云端 `/var/lib/edu-dashboard-refresh/last-run.json`，本机保存了匿名公网逐文件比对结果 `data/hourly-20261204/cloud-guest-http.json`。

| 免费来源 | 本轮取得 | 云端实测 |
|---|---:|---|
| DeepSeek、MiniMax | 各 18 条 | 两个官方来源成功 |
| Kimi | 7 条 | 部分成功，10 条未通过字段校验 |
| 云南省科技厅 | 1 条 | 成功，原文及观测时间已更新 |
| 昆明市教育体育局 | 0 条 | 来源关闭连接，单独复查结果相同。游客可查看此前的 7 条和原观测时间 |
| B 站 | 12 条 | 关键词接口返回 HTTP 412，随后免费科技榜采集成功 |
| 抖音、小红书 | 本轮未调用 | 各保留 7、19 条真实历史记录 |

05:01:47 通过无 Cookie、无认证头的 HTTPS 请求复查原 IP 路径。页面、脚本、样式、快照全部返回 HTTP 200。公网快照 SHA-256 为 `833d546b3986ecc347ef3a3a7c3f4e75cc1fce783bf534aca7ea92c3b976f323`，与服务器回执相同。前端显示的发布时间为 05:00:08。

| 游客栏目 | 筛选实测 | 各页实际条数 |
|---|---|---|
| 行业资讯 | 模型官方动态 43、政府资讯 8、平台内容 38。“平台内容”叠加“AI 应用技能”得到 5 条 | 25、25、25、14 |
| 教培热点 | A 31、B 26、C 6、D 0。A 类第二页 6 条，B 类第二页 1 条，D 类显示空结果 | 25、25、13 |

两个栏目在末页均停用“下一页”，切换分类均从该类第一页显示。线上总计 89 条资讯和 63 条热点，其中包含历史记录。

部署后重跑 `INTEL_FFMPEG=/private/tmp/codex-ffmpeg-wheel/ffmpeg python3 -B -m unittest discover -q`，156 项通过，用时 4.860 秒。旧临时 FFmpeg 已清理，恢复测试依赖时使用官方 PyPI 的 imageio-ffmpeg 0.6.0 arm64 并校验 wheel 哈希。此依赖仅供本机媒体测试。公开脚本通过 `node --check public_web/public.js`，改动通过 `git diff --check`。

## 11｜AI 教培热点价值评分

主要实现为 `intelligence/value_scoring.py` 与 `intelligence/value_signals.py`。任务及来源接入涉及 `store.py`、`jobs.py`、`hotspots.py`、`insights.py`、`service.py`；运营和公开读取涉及 `web/app.js`、`web/style.css`、`public_web/public.js`、`public_export.py`、`public_refresh.py`、`hourly_publish.py`、`public_release.py` 及打包白名单。新增三张表、权重和回测接口见 README 的模块 11。

在已有真实观测库的独立副本运行 `python3 -B checks/value_acceptance.py --source data/public-live/intelligence.sqlite --out data/modules-11-12/11.sqlite`。默认策略批次 `c5645b93675940b1b736ff6aacfb6e64` 有 179 个事件，179 个有可选缺项，进入优先池 0 个。在副本中改为教培相关度占 100%，再次计算批次 `fbb2dd49013e4348b140bab3df2ce413`。用新策略回放首批冻结证据，179 个总分变化，原始批次逐条一致。一个真实教程事件从 44.52 分变为 100 分，仍受门禁限制，进入观察池。两类计费流水增量均为 0。

真实 HTTP 验收读取两批结果与历史回测，验证综合分降序及只读角色改权重返回 403。必填缺失、零有效权重、有效零分、低置信度、版本冲突及历史冻结另由隔离测试覆盖。独立回归 `INTEL_FFMPEG=/private/tmp/codex-ffmpeg-wheel/ffmpeg python3 -B -m unittest discover -q` 共 167 项通过，运营和游客脚本语法检查通过。原始结果见 `data/modules-11-12/11-run.json`。

## 12｜AI 教培同行监控（2026-12-04）

通过 `checks/competitor_acceptance.py` 以只读方式备份真实采集库，登记四个账号，逐条校验作者 ID、原文、历史观测与证据引用。分组改名、移除分组和移除账号后，180 条原始内容、198 条原始快照、34 条原始响应的行数及内容哈希均通过比对。DataXAPI 和模型计费流水增量均为 0。

| 平台与已核对账号 | 作品 | 观测 | 成功的库存扫描任务 |
|---|---:|---:|---|
| B 站 · 柚子站长 | 2 | 4 | `ac4a6ef06f834607b03a0cd1d1e82194` |
| 小红书 · 谢慢慢97 | 2 | 3 | `f92e52ba68434003b3bf59d7abf8b58a` |
| 抖音 · Cheery | 1 | 1 | `68fd503008214ca59c1678918e10b449` |
| 微博 · 量子位 | 1 | 1 | `1e4d66d5a4734af487dda54fc1bddc26` |

微博样本为官网历史页面列出的电子产品拆解图提示词作品，登记了对应的永久链接和复核时间。该页面缺少完整发布日期，本次也没有测量实时互动，相关字段为空。抖音有一次 11,078 粉丝的历史观测，粉丝增量为空。真实样本均未达到五条历史基线，实际创建异常研究任务 0 条。[量子位公开历史页](https://weibo.com/qbitai?refer_flag=1005055013_)

另通过项目采集器实际访问一次 B 站公开账号作品接口，平台返回 `-799`（请求过于频繁），本次新增作品 0 条。小红书、抖音的联网更新需要逐次费用审批；微博的自动联网更新缺少已配置的数据源。公开价格、封面风格和真实问题依赖可核查的来源材料。完整回执为 `data/modules-11-12/12-run.json`，B 站免费请求回执为 `data/modules-11-12/12-bili-probe.json`。

隔离的 HTTP 端到端测试从五条历史样本和一条高表现样本创建了研究任务。重复扫描、暂停和恢复均保留同一任务 ID。提高阈值后，已有研究输出仍使用首次判定的五条基线；缺少对应异常的研究请求被拒绝。另验证了查看者和运营的权限，以及免费采集成功后自动派发分析的路径。

```sh
python3 -B checks/competitor_acceptance.py --source data/public-live/intelligence.sqlite --out /tmp/competitor-acceptance-new.sqlite --weibo-observation data/modules-11-12/12-weibo-source.json
INTEL_FFMPEG=/private/tmp/codex-ffmpeg-wheel/ffmpeg python3 -B -m unittest discover -q
node --check web/app.js
node --check public_web/public.js
```

验收命令需要全新的输出库路径。完整回归 184 项通过，运营与游客脚本语法检查通过。实现文件为 `intelligence/competitors.py`、`competitor_insights.py`、`competitor_jobs.py`，集成于 `store.py`、`jobs.py`、`service.py`、`web/app.js` 及已有云端打包白名单。新增三张表和接口见 README 的模块 12。两模块本轮交付范围为本地研发及验收，云服务器沿用上次部署版本。

最后用隔离 Chrome 和只读身份打开本机运营服务。评分页查到 179 个事件，展开一个 100 分的观察池事件，可见六个加权项目、八项独立指标、来源链接和缺项。同行页打开柚子站长的一条教程，可见两次实测播放量从 847,910 到 848,641，收藏从 27,549 到 27,568。点击作品原文打开了标题相符的 B 站页面。[对应 B 站作品](https://www.bilibili.com/video/BV1c2496REik/)

## 11、12 公网部署与游客复查（2026-12-04）

北京时间 06:42:12，阿里云原 ECS 的每小时服务从提交 `e3b094d` 完成首次新版发布。云助手执行退出码为 0，运行包 SHA-256 为 `d7e5216088cbdd9f4de79600887ad8406bb9f7eb8f82828643033806011f363a`。评分任务 `dad81eee1f2f489294d5c025a96d8838` 成功，四个同行账号扫描成功，B 站账号作品接口受限。服务器记录 DataXAPI、模型调用均为 0，定时器已启用，下次整点为 07:00。

游客通过原 IP 的 `/ai-dashboard/#scores` 与 `/ai-dashboard/#competitors` 查看静态只读快照。06:42:37 使用全新 Chrome 隐身上下文验收，证书通过默认校验，4 个看板请求均无 Cookie 或认证头。评分页显示 72 条、3 页，抽查 78.42 分的热点，六项权重、八项指标、置信度、缺项、门禁及来源均可展开。同行页逐一打开抖音、小红书、B 站、微博的四个账号，六部作品和九次历史观测均可查。抽查的 B 站教程播放量从 847,910 增至 848,641，收藏从 27,549 增至 27,568。

06:43:05 独立 HTTPS 复核四个公开文件均返回 200，页面、脚本、样式与发布版本逐字节一致。快照 SHA-256 为 `826a1bfc216b325ed4aa5abd44b5f9f342d094e616ccb939e2865ce7d920ba11`，与云端发布回执相同。完整回归 199 项通过。原始验收结果见 `data/deploy-11-12/guest-browser.json` 与 `data/deploy-11-12/guest-http.json`。

## 14｜AI 教培垂直热点看板 · 2026-12-04 本地验收

**数据与入口。** 从既有模块 12 验收库通过 SQLite 只读备份建立本机工作副本，执行模块 11 的免费本地评分任务。正式本机入口为 `http://127.0.0.1:18746/`。以既有只读角色复查主榜、队列和筛选方案接口均为 HTTP 200。工作副本基线为 180 条原始内容、198 个指标快照、34 份来源证据、179 个事件，保留原有同行与历史选题。浏览器及写操作验收使用另外的数据库。正式入口初始生产计划为 0。

**真实链路。** B 站事件 `evt-d914148259194e42b4eb1d88a661ab4b` 对应视频 `BV1KPkizvETN` 和第 45 号快照。其评分为 75.492。独立 HTTP 验收从七项组合筛选进入原始来源，创建 4 个角度的选题，将一个已采纳选题制成 15 秒脚本，保存脚本 v2、管理员审核、3 个合计 15 秒的分镜和提示词 v2，最后保存负责人和截止日期。第 10 次保存可刷新重读。跳过采纳、跳过脚本审核均返回错误并留下失败记录，编辑代审返回 403。同一请求重放只保留一份选题。合并验收在测试副本另取两条记录，核对两组来源仍可追溯。源表行数保持一致，DataXAPI 记录 4→4，模型成本记录 0→0。

**浏览器。** 独立 Chrome 配置目录实际访问本机 HTTP 服务。8 组检查覆盖角色登录、18 个导航、日夜模式持久化、每页 25 条、保存与复用七项筛选、下载完整及筛选后 JSON、原始证据与时窗、全流程制作和刷新持久化。全量导出 179 条，两页各显示 25 条。复用具体 B 站 A 类热点的方案后，页面与导出均为 1 条。最终一轮浏览器验收事件 `evt-9bb94c6afe541d5e5660490af1cb3048`，15 秒，3 个镜头，排期为 2026-12-05。另测 1536×960 桌面首屏可见趋势、主榜和右侧详情，400×840 手机支持单列。最终浏览器截图位于本地 `data/module-14/overview-final.png`，其中队列数字属于验收副本。

**运行命令。** 以下 HTTP 验收要求目标为全新文件。浏览器验收使用单独的本机可写验收服务及其角色文件。

```sh
INTEL_FFMPEG=/private/tmp/codex-ffmpeg-wheel/ffmpeg python3 -B -m unittest discover -q
python3 -B checks/dashboard14_acceptance.py data/module-14/workspace/intelligence.sqlite data/module-14/api-final.sqlite
node checks/dashboard14_browser.mjs http://127.0.0.1:18747 data/module-14/browser/access.json data/module-14/overview-final.png
```

完整回归 209 项全部通过。制作专项另覆盖 6 种时长、退回修改、并发版本冲突、单镜修订、过时上游阻止继续制作及历史可读。

**改动文件。** 服务为 `intelligence/service.py`、`intelligence/dashboard14.py`、`intelligence/dashboard_workspace.py`、`intelligence/dashboard_production.py`。界面为 `web/index.html`、`web/app.js`、`web/dashboard14.js`、`web/dashboard14.css`、`web/production14.js`、`web/production14.css`。测试为 `tests/test_dashboard14.py`、`tests/test_dashboard_production.py`、`tests/test_dashboard14_ui.py` 及上列两个验收脚本。README 记录新增接口与表。

**当前范围。** 本机数据来自已有采集证据。缺少双快照、可比样本或已核实学习提问时，相关分位或榜单如实留空。本次数据无已核实自有课程映射、跨平台事件及发布效果记录。制作草稿由本地规则生成，完成至提示词和排期。要核对实际视频成片，需要另行批准使用视频生成服务。本次交付地点为本机，公网发布待用户另行指示。

## 15｜热点转原创选题 Agent · 2026-12-04 本地验收

本机「内容生产 → 热点转原创选题 Agent → 选题库」可查看 4 张待确认新卡。选用观察池中 71.556 分的抖音《0基础，带你做出你人生第一个AI视频！》，原文为 `https://www.douyin.com/video/7676216498687462706`。正式任务 `20d619883d9e4644a625d944c2586684` 的四个方向为 AI 知识科普、认知反差、学习避坑和实操教程。该批选题采用纯知识方向，公司课程目录当前为空。正式工作区没有代用户采纳、审批或发布。

在隔离 HTTP 副本使用有评分和来源的 B 站作品，生成 4 张卡，单独收藏、修改唯一核心点并采纳其中一张，生成 20 秒脚本，核对卡片 v2、脚本所指版本及同批其余卡的版本。另在测试副本单独调整优先评分阈值至 70 并重新运行真实本地评分任务。8 个满足门槛的热点各得 4 张卡，再次执行新增 0 张。正式库继续使用原有评分策略。缺少可核企业实例或课程时，强制指定相应方向会得到可读错误。原有选题和下游脚本可继续查阅。

## 16｜爆款视频结构拆解 Agent · 2026-12-04 本地验收

正式本机工作区从本机已采集、带证据的 3 个平台选出 7 条视频，分别为抖音 2 条、B 站 3 条、小红书 2 条。7 份 v1 报告均通过实际本地 HTTP 接口保存并重新读取。抖音作品 `7676216498687462706` 使用快照 5，在本库 7 条可比抖音视频中为第 100 百分位，记录 206267 个赞。报告 ID 为 `67e63117fe0d4ca2bd6d8b5ef451d1c5`。报告保存冻结的同平台比较样本、依据、14 个分析维度、7 种类型的判定依据、原创改编步骤、任务输入和日志。首次分析和相同输入重试返回同一任务和版本。

本批资料由标题、简介等已取得文字及平台观察构成，未取得这些真实作品的授权完整视频。报告中开场、结尾、人物、情绪、剪辑节奏等相应字段保留空值及原因。完整视频解码、时长对照、带哈希的素材版本、封面分析以及人工复核时间码正反例在隔离技术测试中通过。对目标作品追加授权素材和人工时间码后，可重跑拆解生成新版本。

**接口及数据库。** 详见 README 的 15、16 小节。两个模块通过已有本地服务、角色、任务日志、审批和收藏入口访问。新增 `dashboard_course`、`video_structure_policy`、`video_structure_report`，使用原生产版本和素材表。全程原始内容 180、快照 198、来源证据 34；历史 DataXAPI 调用记录 4→4，模型成本记录 0→0，发布表现记录 0→0。

**改动文件。** 业务逻辑在 `intelligence/original_topics.py`、`dashboard_production.py`、`priority_topics.py`、`production_courses.py`、`video_structures.py`、`structure_media.py` 和 `materials.py`。命令行与接口变更在 `app.py`、`intelligence/service.py`。运营端改动在 `web/index.html`、`web/app.js`、`web/dashboard14.js`、`web/production14.js`、`web/agents1516.js`、`web/agents1516.css`。新增或调整的测试为 `tests/test_original_topics.py`、`test_editorial_courses.py`、`test_video_structures.py`、`test_structure_media.py`、`test_agents1516_ui.py`、`test_dashboard14_ui.py`，真实验收程序位于 `checks/`。

**验证命令与证据。** 完整回归 224 项通过。全新浏览器的免密查看检查打开了正式库的 4 张新卡所在列表和 7 份报告所在列表，并分别打开一张卡、一份报告。独立可写 Chrome 验收覆盖 20 个导航、收藏和单卡编辑、采纳后 10 秒脚本、管理员审核、任务排期、报告归档重开和退回只读角色。正式记录与运行结果位于本机 `data/modules-15-16/live-run.json`、`live-browser.txt`、`final-api.json` 和 `final-browser.txt`。HTTP 验收需要全新的目标文件，写入浏览器验收需使用独立数据库副本和对应的角色文件。

```sh
INTEL_FFMPEG=/private/tmp/codex-ffmpeg-wheel/ffmpeg python3 -B -m unittest discover -q
python3 -B checks/production_agents_acceptance.py data/module-14/workspace/intelligence.sqlite 新验收库.sqlite
node checks/dashboard14_browser.mjs http://127.0.0.1:18746 --reader-only
node checks/dashboard14_browser.mjs http://127.0.0.1:18749 data/modules-15-16/browser-final/access.json
```

## 18 与 20｜本机编剧、分镜审核与 Seedance 提示词验收（2026-12-04）

### 18 短视频编剧

在既有数据库的隔离副本，使用已采集的抖音视频「0基础，带你做出你人生第一个AI视频！」及其原创选题「用一个反例讲清AI视频」做了实际 HTTP 验收。来源事件为 `evt-4679e851b646d127728f3bd28cfa9904`。用持杯和举杯的原创对照练习说明怎样判断动作变化，该课堂示例由编剧生成。工作台保存来源与创意的对应关系。 [原始视频](https://www.douyin.com/video/7676216498687462706)

5 至 30 秒的 26 个整数时长全部通过，共 91 镜。每一镜从上一镜终点开始，末镜终点与目标完全相等。有声镜头用本机 Tingting 实际生成 WAV 后计帧，并校对停顿余量。17 秒的三镜窗口为 3、9、5 秒，实测口播分别为 1.413、4.450、2.418 秒。将首镜起点改为 1 毫秒后，数据库保留错误草稿，送审返回 400；修复、试读、送审后可由管理员审核。人工上传的 WAV 使用同一帧数校验，台词改写会使对应读数失效。UI 回归同时覆盖局部修改、指定镜头重新生成、改时长、未保存改动提示和历史对比。 [逐镜时长与音频指纹](data/modules-18-20/final-api.json)

### 20 提示词与真实平台阻塞项

在同一副本审核脚本并建立分镜。从未审核分镜生成提示词的请求返回 400，编辑员审核请求返回 403。管理员审核当前分镜后产生可重开的三层中文草稿。该账户的本机注册库为 0 个已验证档位、0 份授权素材；模型字段给出修复说明，实际导出和排期请求都返回 400。尚待接入平台提供能证明实际模型与参数的成功回执。已有成功任务可以按接入说明进行只读核查。未进行付费生成或成片质量验收。 [接入方式](docs/seedance-adapter.md)

有能力记录的成功分支用单独的测试凭证、真实本地媒体文件和隔离数据库验证。覆盖整段和镜头边界拆分，组合不匹配及单镜不可切分时阻断，实录过短、文件缺失、未经许可、授权撤销及占位引用阻断，音频降级和导出时复验。隔离 Chrome 内验证一键复制及导出复验失败后撤下制作按钮。上述测试数据仅在临时库出现。

### 游客页面与工作数据

无登录 Chrome 实际打开本机 `#scripts` 与 `#seedance`，刷新后仍可只读访问。导出记录中已验证模型数为 0。另一个隔离 Chrome 完成了 14 项工作流检查，包含实际选题、中文试读、脚本审核、分镜审核、提示词保存、刷新恢复及权限切换。实际工作库保留 180 条内容、198 条快照和 4 条待确认选题。实采调用计数、模型费用账本和发布记录在端到端试验前后一致。 [游客结果](data/modules-18-20/final-guest.json) · [浏览器工作流结果](data/modules-18-20/final-browser.json)

### 变更与复测

| 范围 | 文件与契约 |
|---|---|
| 18 | `intelligence/short_script.py`、`speech_timing.py`、`catalog.py`、`entities.py`、`store.py`。新增 `script_reading_evidence`，按脚本 ID 和内容版本保存每次实测 |
| 20 | `intelligence/seedance_prompts.py`、`seedance_registry.py`、`prompt_workflow.py`。新增 `seedance_capability_receipt` 和 `seedance_asset`，保存实测能力与授权，注册资产文件保存于数据库同级目录 |
| 入口 | `intelligence/dashboard_production.py`、`dashboard_workspace.py`、`jobs.py`、`service.py`，以及 `web/index.html`、`production14.js`、`production14.css`、`studio1820.js`。脚本与双审核复用热点 production POST；新增 `GET /api/seedance/studio`、指定版本的提示词导出 GET，完整契约见 README |
| 检查 | `checks/studio1820_acceptance.py`、`dashboard14_acceptance.py`、`dashboard14_browser.mjs`；`tests/test_short_script.py`、`test_speech_timing.py`、`test_seedance_prompts.py`、`test_prompt_workflow.py`、`test_studio1820_ui.py`、`test_dashboard_production.py`、`test_original_topics.py` |

```sh
INTEL_FFMPEG=/private/tmp/codex-ffmpeg-wheel/ffmpeg python3 -B -m unittest discover -q
python3 -B checks/studio1820_acceptance.py data/module-14/workspace/intelligence.sqlite /tmp/edu-studio-fresh.sqlite
node checks/dashboard14_browser.mjs http://127.0.0.1:18746 --reader-only
```

全量套件 246 项通过。第二条命令需要新的目标文件路径，并使用本机可用的中文语音。需要复测写入型浏览器流程时，对独立副本启动 `serve --no-worker`，把它的地址和同目录 `access.json` 路径传给 `checks/dashboard14_browser.mjs`。本轮运行日志与复测数据保存在本机忽略目录 `data/modules-18-20`。 [全量测试输出](data/modules-18-20/final-tests.txt)

## 2026-12-09 · 热点中心原视频与分类（初版，分类口径已更新）

以本机 `data/module-14/workspace/intelligence.sqlite` 的独立备份验收。工作库共 180 条内容、198 个快照，归入 179 个热点。全网、AI全网、AI加配分别有 179、171、51 个热点，包含 49、49、37 条视频。此次库中全部视频均已命中 AI 范围。隔离用例另验证了非 AI 视频的排除及跨平台合并后逐条保留视频数据。

| 平台 | 视频 | 原视频链接 | 封面地址 | 播放量有值 | 曝光量有值 |
|---|---:|---:|---:|---:|---:|
| 哔哩哔哩 | 32 | 32 | 32 | 32 | 0 |
| 抖音 | 7 | 7 | 7 | 0 | 0 |
| 小红书 | 10 | 10 | 0 | 0 | 0 |

逐条对照库中作品 ID 和源地址，49 条视频均有对应链接，48 条有标题，44 条有转发数。标题、封面或计数缺失时不填估算值。抽查哔哩哔哩、抖音各一个原封面，HTTPS HEAD 均返回 200，类型分别为 JPEG 和 WebP。Chrome 在禁用外站联网的隔离环境中逐条比对三个分类的首 25 条视频、六个独立计数与跳转地址，另测新标签页、安全属性、封面失败和手机布局。未逐条验证平台登录后的播放权限。

采集适配器、`video_metrics.py` 和 `jobs.py` 处理原链接及可用指标。`hotspot_video.py`、`dashboard14.py`、`dashboard_workspace.py`、`service.py` 提供本地列表、详情和导出。`web/app.js`、`web/dashboard14.js`、`web/dashboard14.css`、`web/production14.js` 负责视频卡片、快照与导航。接口参数和字段见 README 第 14 节。未变更数据库表结构，未回写历史记录。没有付费调用或生产发布。后续可用平台授权的曝光明细核对线上指标。

复测命令如下。HTTP 验收使用全新目标文件，浏览器验收指向以工作库副本启动的本机服务。

```sh
INTEL_FFMPEG=/path/to/ffmpeg python3 -B -m unittest discover -s tests -v
python3 -B checks/dashboard14_acceptance.py data/module-14/workspace/intelligence.sqlite /tmp/hotspot-acceptance-new.sqlite
node checks/dashboard14_browser.mjs http://127.0.0.1:18796 --reader-only
```

在整合至 `fb86e73` 的独立分支上，283 项测试全部通过，Chrome 只读验收 8 组通过。HTTP 验收前后原始内容、指标快照、来源证据与费用记录数一致。小时采集包已本地构建并在解包目录验证可导入新增的指标模块。

## 2026-12-09 · 热点中心全行业采集和逐条视频分类

旧的 49 条视频来自 AI 关键词、定向导入及 B 站单个分区。旧查询还将教培分类 A、B、C 整体视作 AI，导致全网和 AI全网的作品集合相同。仅复查原库时，新规则识别出 42 条 AI 视频，其中 34 条有教学内容。视频按标题和简介匹配，不依赖作者名、采集词或热点的教培分级。

| 本机全部时间 | 抖音 | 小红书 | 哔哩哔哩 | 作品及有效格式的原链接 | 其中本次全站榜 |
|---|---:|---:|---:|---:|---:|
| 全网 | 7 | 10 | 132 | 149 | 100 |
| AI全网 | 7 | 9 | 31 | 47 | 5 |
| AI教培 | 7 | 8 | 19 | 34 | 0 |

2026-12-09 23:52:04（上海时间）在本地独立副本使用公开全站榜 `/x/web-interface/ranking/v2?rid=0&type=all`，成功取得 100 条视频，涉及 38 个分区。后续向工作库直接采集返回 `-352`，受限任务 `c50e95c2d5864b68904a70ba9b7237f0` 已保留。通过导入任务 `141c9cfdac304ef9b3d5b90500a07cc7` 保存副本中首次成功的完整响应，100 个观测时间、排名和响应 SHA-256 校验通过。工作库由 180 条内容和 198 个快照增至 280 条内容和 298 个快照。DataXAPI 调用记录保持 4 条，模型费用账本保持 0 条。没有修改原有快照或数据库表结构，也没有开启自动采集、在线模型或生产部署。

`intelligence/video_scope.py` 统一判定视频主题。`jobs.py`、平台适配器及 `dashboard_workspace.py` 负责按范围采集、授权和证据。抖音复用现有高赞视频榜适配器。列表、导出和详情由 `dashboard14.py` 及 `web/dashboard14.js` 同步筛选。编辑可调用 `POST /api/dashboard/collect-videos`，请求和响应约定见 README。热点详情的选题评分仍以整个热点为单位。

本次运行的命令如下。

```sh
INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg python3 -B -m unittest discover -s tests -v
python3 -B checks/dashboard14_acceptance.py /private/tmp/video-center-hvu1348f/trial.sqlite /private/tmp/video-center-hvu1348f/acceptance-new.sqlite
node checks/dashboard14_browser.mjs http://127.0.0.1:18746 --reader-only
python3 -B -m unittest tests.test_dashboard14_ui -v
```

301 项测试通过。隔离副本通过 HTTP 验收，重跑时需要指定新的目标文件。实际工作库通过 Chrome 只读验收 8 组，包括三个入口、首屏作品和指标、全量数量以及跳转地址。补充编辑角色的采集按钮与游客权限测试，桌面和移动视口均通过。全量接口核对了作品 ID 逐级包含、149 条原链接存在和每条视频的六个独立指标。证据保存在本机 `data/hotspot-scope-20261209/` 下的 `collection.json`、`import.json`、`live-api.json`、`browser.json`、`acceptance.json`、`tests-final.log` 和 `roles.log`。

B 站关键词搜索返回 HTTP 412，科技榜和知识榜返回 `-352`。本次新增均来自实际可用的全站榜。未调用付费平台，也未逐条打开第三方播放页。仅从标题和简介判断主题可能漏掉缺少文字说明的作品。建议在来源恢复后补采 AI 教程关键词，并抽查新增作品，继续验证分类边界。

## 2026-12-10 · 热点中心按平台取前 20 条视频

三个分类均按作品和平台单独排名。全网、AI全网、AI教培依次对应 `all`、`ai_all`、`education`。五种排序见 README。三个分类的候选范围逐层包含，各榜在分类过滤后独立取前 20。下表为本机所有时间窗口的实际入榜数，顺序为抖音 / 小红书 / 哔哩哔哩。

| 分类 | 综合热度 | 点赞 | 转发 | 评论 | 热度增长 |
|---|---|---|---|---|---|
| 全网 | 18 / 20 / 20 | 18 / 20 / 20 | 6 / 10 / 20 | 13 / 20 / 20 | 2 / 1 / 20 |
| AI全网 | 14 / 20 / 20 | 14 / 20 / 20 | 6 / 9 / 20 | 13 / 20 / 20 | 2 / 1 / 16 |
| AI教培 | 10 / 20 / 19 | 10 / 20 / 19 | 6 / 8 / 16 | 10 / 20 / 19 | 2 / 1 / 13 |

- `intelligence/video_collection.py` 分发多个平台的采集任务，抖音、小红书按次审批。`jobs.py` 先验证、按分类过滤及去重，再取所选维度前 20，保留原响应。`video_ranking.py` 同时用于采集和看板。热度是实测互动总和，增长按两次可比观测的小时增量计算。缺失值不计为零，增长可先建立观测基线。
- `dashboard14.py` 和 `dashboard_workspace.py` 提供单平台或全部平台的 `boards` 和逐作品排名、详情、导出、任务分发与已审批任务执行。`web/dashboard14.js`、`dashboard14.css` 和 `app.js` 提供平台跳转、五种排序、样本数和审批入口。接口详见 README。无需数据库迁移，使用现有快照、任务、证据和费用流水。
- 已按本轮明确授权使用 DataXAPI，四笔均结算。抖音高赞榜 0.002 美元、抖音 AI 教程搜索 0.02 美元、小红书两次搜索各 0.02 美元，共 0.062 美元，未超过本轮限额。小红书首次搜索超时后以原任务和原幂等键恢复，只有一笔结算。另将已结算响应中未作为教培视频入库的 15 条真实作品通过导入流程复用于全网候选，核对原始响应摘要、作品指标及实际观测时间，没有再请求平台。
- 免费 B 站全站榜返回 100 条，按综合热度保存 20 条快照。科技榜另有 7 条 AI 视频，通过原始响应保存观测。B 站关键词接口 HTTP 412，知识榜返回 -352。抖音高赞榜只返回 5 条视频及 3 条图文。小红书的全网数据只覆盖已采集关键词样本。原有作品保留，未使用演示数据补齐。工作库内容记录 280 → 332，快照 298 → 377，模型费用记录仍为 0。后台采集和生产部署未开启。
- 验证了 45 个分类、平台和排序组合，共核对 636 个入榜位置的作品 ID、HTTPS 原链接、六项原始计数与排名值。平台页面可访问性受登录、链接时效等因素影响，未逐一打开播放。当前限额已用完。补足缺口需后续有效候选和可比观测，付费补采需另行审批。

运行命令如下。

```sh
INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg python3 -B -m unittest discover -s tests -v
python3 -B checks/dashboard14_acceptance.py data/module-14/workspace/intelligence.sqlite /private/tmp/video-top20-kGpVSsbv/acceptance.sqlite
node checks/dashboard14_browser.mjs http://127.0.0.1:18746 --reader-only
```

310 项测试通过。HTTP 隔离副本验收通过，复测时请使用新的目标文件。隔离 Chrome 只读验收 9 组通过。证据保存在本机 `data/hotspot-top20-20261210/`，包括 `tests-final.log`、`acceptance.json`、`browser-final.json`、`live-api.json`、`calls.jsonl`、`reused.json` 和 B 站采集记录。

## 2026-12-10 · AI 视频搜索与拆解、本机定时搜集及热点转原创

**交付范围**

- `.agents/skills/video-reference-search/` 提供项目 Skill、界面描述与只读查询脚本。看板入口为 [智能寻找视频](http://127.0.0.1:18746/#videoSearch)。
- `intelligence/reference_search.py`、`reference_schedule.py`、`reference_analysis.py` 和 `reference_boxes.py` 负责本地检索、调度、证据拆解和保存。接入了 `app.py`、`intelligence/jobs.py`、`service.py`、`ops_fusion.py`。新增 `reference_schedule`、`reference_run`、`reference_box_item`，无旧表重建。新增接口和参数见 README 中的 AI 视频搜索与拆解一节。
- `web/reference_search.js`、`reference_search.css` 和 `reference_shelves.js` 提供搜索及参考框。入口、路由和原有页面联动涉及 `index.html`、`dashboard14.js`、`dashboard14.css`、`agents1516.js`、`operations.js`、`ops_fusion.js`。新增四组 reference 测试，扩充两份 dashboard14 验收脚本。

**运行证据**

本机工作库共有 202 条可查询视频，抖音 18 条、小红书 50 条、哔哩哔哩 134 条。五个示例依次匹配 19、2、4、90、1 条，每次最多返回 20 条。科普查询有 1 条达到同平台高互动标准。其余四类没有足够证据确认技巧出色，结果为待核验候选。缺少授权画面和独立人声材料时不会推测原片内容。音乐仅展示已有资料，不涉及音轨使用或授权判断。

以用户示例「近期热门的知识科普类视频」为初始需求，本机已开启 60 分钟定时采集。12 月 10 日 01:02 上海时间，首次调度的关键词接口返回 HTTP 412，热榜返回 -352，状态为 blocked。新增 0 条，已保留历史结果。用户可修改定时需求或关闭开关。单次搜集限免费公开源，未使用新的付费额度。本机服务保持运行且设备唤醒时调度生效，未发布到生产。自动重入、暂停、超时恢复、仅领取自身任务和失败降级由隔离用例验证，未等待第二次实时时钟触发。

另通过公开网页搜索找到一条[知识动画制作教程](https://www.bilibili.com/video/BV1di17z6ED2/)，按来源登记题名、链接、发布日期及简介的九个时间码，章节说明为摘要。原始索引未核实作者、封面和精确互动，相关字段为空。此条由人工检索流程导入，与定时请求分开记录。通过项目 Skill 搜索「知识动画 视频结构」查到快照 378 和七维证据，题名内的数字未计入播放量。后续可通过已有的授权素材分析入口补充实测证据。

在当前真实库的隔离副本，访客写入被拒绝，内容运营将四条视频分别存入四个参考框并生成融合方案。逐一回读来源、快照和条目 ID 通过。验收前后均为 333 条原始内容、378 个快照、48 份来源证据、8 条既有 DataXAPI 调用，新增付费调用 0 次。正式工作库没有保存验收选择。

**验证命令**

```sh
python3 -B -m unittest discover -s tests -v
python3 -B checks/dashboard14_acceptance.py data/module-14/workspace/intelligence.sqlite 新验收副本.sqlite
node checks/dashboard14_browser.mjs http://127.0.0.1:18746 --reader-only
python3 -B .agents/skills/video-reference-search/scripts/find.py '知识动画 视频结构' --limit 1
python3 -B "$HOME/.codex/skills/.system/skill-creator/scripts/quick_validate.py" .agents/skills/video-reference-search
```

完整回归配置了本机 INTEL_FFMPEG，332 项通过。验收副本必须使用新的文件名。本地 Chrome 实际页面通过 10 组验收，另有隔离浏览器用例覆盖 390 和 1440 像素宽度、手动搜集、定时开关、轮询及多选失败重试。浏览器验收禁止外部网络，未验证远端封面持续可用。Skill 校验使用本机已缓存的 PyYAML，通过。日志、脱敏验收摘要、浏览器输出及截图位于本机 `data/reference-search-20261210/`。

## 2026-12-10｜指定 Chrome 账号搜集和全片视觉拆解

**范围和接口**

- 项目 Skill、`web/reference_search.js` 与样式、`intelligence/reference_search.py`、`reference_schedule.py`、`reference_boxes.py` 和 `jobs.py` 已将候选筛选、手动或每小时搜集、实际观看、保存证据分开。标题和简介不进入视觉模型。观片记录支持按作品直达，未完成时无七维结论。
- `chrome-reference/` 和 `intelligence/reference_primary.py` 负责「AI教培专用」的配对、受限任务领取和回传。独立窗口由 `reference_local.py`、`reference_browser.mjs` 管理。两种方式共用网页卡片识别、连续播放核对和无声取帧。网页侧不调用平台数据 API，不复制其他账号登录凭据。
- `reference_watch.py`、`reference_vision.py`、`reference_codex.py` 负责单片审批、分段、时间码校验、预算和报告。默认使用本机 ChatGPT 登录的 Codex。Kimi 和 DeepSeek 官方模型列表鉴权成功。未实测这两个备选服务的付费推理。
- `intelligence/service.py` 增加扩展专属鉴权。浏览器只有 next 与 reply 权限，管理员控制 browser、credential、watch，运营可调用 open、collect、settings。GET search 支持 watched 和 work，GET analysis 返回当前观片记录、观察依据与报告。完整契约见 README。
- 新表为 `reference_page`、`reference_hit`、`reference_browser_choice`、`reference_profile_binding`、`reference_watch`、`reference_vision_policy`、`reference_vision_call`。没有覆盖旧视频快照。模型密钥、Chrome 用户目录、数据库和验收输出均不纳入 Git。

**真实运行证据**

Chrome 的「AI教培专用」资料已加载本项目扩展。按用户授权在这个窗口启用开发者模式。手动核对三站各 20 条后，在看板提交「近期热门的知识科普类视频」。第 5 轮由扩展领取并交回 3 个网页任务，共 60 条，每个平台各 20 个不重复作品 ID、20 个原链接、20 个封面地址和 20 个发布者。按平台及作品去重后新增 11 条。此为平台搜索结果，不能据此断定实际热度排名。采集未调用模型。专用账号连接在服务重启后恢复。

自制 2.23 秒无声几何短片经 Chrome 连续播放取得 5 帧，本机 Codex 在未收到标题或简介的情况下识别了深蓝背景和橙色方块向右移动。真实 B 站样片首次播放在约 48 秒时中断，系统阻止提交，调用数为 0。第二次播放完整覆盖 50 秒，经校验得到 53 帧。

[本机单片报告](http://127.0.0.1:18746/?reference=d3a724b98a144fcfb86b14a0ce09a8be#videoSearch)对应 [B 站原片](https://www.bilibili.com/video/BV1WvCizTEQv/)。本机 Codex 使用 gpt-6.2-astra，两段各 30 帧和 24 帧，共用 26.634 秒处的边界帧，53 个不重复采样时刻覆盖 0 至 49.869 秒。两段分析加一次汇总共 3 次 ChatGPT 账号请求，未调用按量付费 API。画面、光影、动效与可见脚本有时间码证据，爆款原因明确标为假说，配音和音乐缺失。Chrome 专用账号实测「观片记录」与报告直达链接，Skill 也回读到成功状态与七个维度。

全量测试 338 项通过，本机浏览器只读验收 10 组通过。真实数据隔离副本共 438 条原始内容、483 个快照、60 份来源，18 个页面及四类参考框通过，付费调用增量为零。扩展权限、跨账号拒绝、单次领取、防重放、服务重启重连、未完整观片阻断和缺失值均已覆盖。

**复验命令**

```sh
python3 -B -m unittest discover -s tests -v
node checks/reference_browser_test.mjs
node checks/reference_primary_test.mjs
python3 -B checks/dashboard14_acceptance.py data/module-14/workspace/intelligence.sqlite 新的验收副本.sqlite
node checks/dashboard14_browser.mjs http://127.0.0.1:18746 --reader-only
python3 -B .agents/skills/video-reference-search/scripts/find.py '近期热门的知识科普类视频' --platform bilibili --limit 3
python3 -B "$HOME/.codex/skills/.system/skill-creator/scripts/quick_validate.py" .agents/skills/video-reference-search
```

独立浏览器验证使用自制无声图形。扩展单元测试使用模拟 Chrome API。主账号与专用账号的真实网页检查另行记录。测试设置了本机 INTEL_FFMPEG，Skill 验证使用已缓存的 PyYAML。仅本机交付，未部署线上。工作区 `data/reference-vision-20261210/` 保存验收结果与截图。

**运行限制**

保持「AI教培专用」内的本机看板标签页打开并保持 Mac 唤醒。网页验证、背景标签休眠、平台禁止画面读取或画面证据不全会导致任务中止。前三秒约每半秒、之后约每秒取一帧，默认上限 180 秒。快速转场可能未采到。报告只评价可见情节和画面，配音和音乐未分析，吸引力为可验证假说。未逐站验证抖音和小红书真片拆解。后续可使用各站有权分析的样片分别验收。

## 2026-12-10｜抖音、小红书实片与配音、曲目证据

2026 年 12 月 10 日在已绑定的「AI教培专用」Chrome 中按“15秒英语口语”搜索，每站入库 20 条候选。在下列两条作品上分别完成一次全片静音观片、视觉模型逐帧检查、保存报告和网页回读。两份报告均有七个维度和“查看原视频”入口。小红书原链接在本机保留所需的访问参数，此处只列作品编号。

|平台与作品|快照|时长与证据范围|画面数|观察结果|
|---|---|---|---:|---|
|[抖音 · 趣味英语启蒙动画](http://127.0.0.1:18746/?reference=ce53022b0b5f45a0806da67f3a38081b#videoSearch) · 7716327487416971099|538|13.303 秒，0–13.166 秒|17|先后举手维持同一句问候，末段牵手离场。6 次示例字幕出现，平均间隔约 2.3 秒。|
|[小红书 · 15秒儿童英语 · 食物饮料](http://127.0.0.1:18746/?reference=9460944a56ef49e9bb4ece4adce18522#videoSearch) · 69bfd36b000000001a02c309|541|播放器标示 16 秒，约 0.064–15.704 秒|22|先后展示水、牛奶、米饭和鸡蛋，最后同框收束。5 次示例字幕出现，平均间隔约 3.0 秒。|

两片分别调用一次本机登录的 Codex，型号为 `gpt-6.2-astra`。项目账本均记录为订阅用量，新增付费 API 支出为 0 美元。画面校验值前缀分别为 `97feb62874598f`、`01a27b531c849c`。运行证据保存在工作区 `data/reference-vision-20261210/` 的 `report-douyin.json`、`report-xiaohongshu.json` 和 `pair-tests.log`。报告只留观察、时间与摘要，不留原帧，不含原链接的查询参数。

**变更及接口**

- `chrome-reference/page.mjs`、`worker.js`、`dashboard.js` 和 `intelligence/reference_primary.py` 增加静音保持、片尾自动回放核对、小红书笔记可见进度与实际耗时核验、字幕统计和公开曲目标注。扩展在原 `POST /api/references/next` 上先确认任务仍可领取，刷新失效的长轮询不会占用任务。原配对和权限不变。
- `intelligence/reference_vision.py`、`reference_watch.py`、`reference_search.py`、`reference_sound.py`、`reference_analysis.py` 将可见字幕统计和后续登记的资料分开。原 `GET /api/references/analysis/{content_id}` 增加可选 `vision.annotations`、每帧 `caption` 与维度 `basis`。详情与搜索优先读取有来源的最近一次登记，原始依据内容不进入视觉模型和只读报告。
- `intelligence/ops_audio.py`、`web/operations.js`、`web/ops_audio.js`、`web/reference_search.js` 支持从报告预选本片登记。沿用 `POST /api/ops/voiceAnalysis` 的新增操作 `annotate` 和 `POST /api/ops/musicAnalysis` 的 `attribute`。沿用 `reference_watch.report` 及 `ops_audio_observation.result` 的 JSON 字段，无数据库结构迁移。更新了项目 Skill 和 README。
- 回归覆盖 `tests/test_ops_audio.py`、`test_reference_vision.py`、`test_reference_search_ui.py` 及 `checks/reference_browser_test.mjs`。观片的离线夹具使用自制无声几何图形，人工核对与曲目测试用隔离记录。未向两条真实视频填写模拟资料。

**复验结果**

- `INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg python3 -B -m unittest discover -s tests -v` 通过 344 项，包括 390 与 1440 像素宽度的报告和表单预选。临时 ffmpeg 路径仅用于当时测试。
- `node checks/reference_browser_test.mjs` 与 `node checks/reference_primary_test.mjs` 通过，覆盖原生视频、网页进度、字幕和曲目标注、指定账号静音任务与错误处理。
- `python3 -B "$HOME/.codex/skills/.system/skill-creator/scripts/quick_validate.py" .agents/skills/video-reference-search` 使用已缓存的 PyYAML 通过，`git diff --check` 通过。

**限制及后续**

小红书这条笔记按公开进度条和整秒片长估算时码。另一候选最早可确认的进度为 0.29 秒，没有通过片头检查，未提交模型。网页停播、时钟缺失、切换作品、无权限取帧或无法确认首尾都会阻止生成完整报告。视觉采样可能遗漏短促变化。网页音轨处理启动被自动审批拒绝，最终版本不读取网页音轨。两条均没有已核实的独立人声记录或可确认的曲目标注。字幕间隔仅代表画面节奏。音色、语速、停顿、情绪和音乐资料不能据此确认。后续可按作品登记有来源的配音核验与曲目资料。未部署线上。

## 2026-12-10｜本机带声原件分析

**实现与接口**

新增 `intelligence/reference_listen.py` 和 `intelligence/reference_listen.swift`。本机的编辑或管理员可在成功观片报告中确认同一版本，提交带声原件。服务端复核作品、快照、观片记录、文件类型、单音轨、时长与音频连续性。文件只在本机临时目录存在，正常结束或报错时清理。模型按重叠窗口分类，另补对齐片尾的窗口。说话声明确且音乐类置信度低的片段才参与基频统计。低电平间隔来自混音。

`service.py` 和 `reference_schedule.py` 增加仅回环可写的 `POST /api/references/sound`。沿用 `reference_watch.report` JSON 持久化声音摘要、文件摘要与分析版本，无数据库表结构变更。`reference_watch.py`、`reference_sound.py` 经原有分析接口返回 `vision.local_sound` 和七维报告，隐藏查重标识与临时测量序列。原有人工核验和曲目登记保留。修改 `web/reference_search.js`、`web/reference_search.css`、项目技能和使用说明。

**测试与证据**

- `INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg python3 -B checks/reference_listen_test.py` 在临时库和回环端口测试同一段自制纯英文朗读的 MP4 和 AIFF，画面为纯色。真实 Mac 模型两次均覆盖 0–7.252 秒，27 个窗口全部命中说话声，音乐类命中 0。两种文件均测得 4.2–4.5 秒低电平，基频中位数约 178 Hz。两次 POST 与中间 GET 回读相同，视觉调用次数保持不变。原始结果见本机 `data/reference-vision-20261210/local-sound.log`。
- `INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg python3 -B -m unittest discover -s tests -v` 通过 347 项。涉及 `tests/test_reference_vision.py`、`tests/test_reference_search.py` 和 `tests/test_reference_search_ui.py`。覆盖角色、文件与记录错配、缺失时窗、无效置信度、混合声降级、并发更新、临时文件清理、人工证据优先、移动及桌面界面。音乐类阳性仅用模拟模型输出测试。临时 ffmpeg 路径仅供本次验收记录。
- `node checks/reference_browser_test.mjs`、`node checks/reference_primary_test.mjs`、`node --check web/reference_search.js`、技能 `quick_validate.py` 和 `git diff --check` 均通过。重启本机服务后只读检查声音入口与两条报告。每小时搜集仍开启，间隔 60 分钟。未部署线上，未调用付费服务。

**待实测**

抖音快照 538 的 17 帧与小红书快照 541 的 22 帧仍只提供视觉证据。未收到对应带声原件，两份报告均无 `local_sound`，没有将测试数据写入真实报告。需取得同版原件后再核验配音和背景音乐。提交人需自行核对等长异片。自动分类不能保证识别弱背景声、发音字数、情绪、曲名、热度或许可。


## 2026-12-10｜完善热点转原创：四维参考框深化、全入口归集与原创视频项目工作区

**实现与接口**

- `intelligence/reference_boxes.py` 深化 `hotspot`、`structure`、`motion`、`style` 四框的结构化要素提取（`extracted.version = reference-elements-v1`）与合规引用边界，新增 `carrier_type`（视频 / 图文资讯 / 脚本母版 / 结构报告防呆）、重点参考时间段 `clip_start_sec`–`clip_end_sec`、人工借鉴备注分离存储、多框 `SAVEPOINT` 原子保存（`boxes`）及 `action=sync` 最新拆解同步。沿用 `reference_box_item.body` JSON，无破坏性迁移。
- `web/reference_shelves.js` 提供全局 `ReferenceShelves.openSaveModal` 归集弹窗，并在 `web/dashboard14.js`（数据总览主榜、热点中心 Top20、详情抽屉）、`web/reference_search.js` / `web/reference_search.css`（视频搜索与全片报告）、`web/agents1516.js`（热点候选、结构候选与报告）、`web/ops_favorites.js`（脚本收藏及脚本历史动态行挂载）全面接入「保存到热点转原创」，支持存入公共参考池或直投已有原创视频项目；未修改 `web/index.html`。
- `intelligence/ops_fusion.py`、`web/ops_fusion.js`、`web/operations.css` 在保持既有 `ops_brief` 兼容的前提下，增量幂等新增 `ops_original_project`、`ops_original_project_version`、`ops_original_project_audit`、`ops_original_project_request` 四张表，提供多项目并行沙盒与一热点多拍、四维参考快照冻结（`bind_references` / `refresh_project_references`）、结构化融合简报与五项连续性映射（`compose_project`）、逐镜脚本多版本与口播预算校验（`save_project_script`）、管理员分镜审核门禁（`review_project_storyboard`）、Seedance / 剪映 / 真人拍摄三类交付包导出（`build_project_delivery`）、发布表现回执登记（`record_project_publish`）及爆款配方一键克隆（`clone_recipe`）。

**测试与证据**

- 全仓联合回归 `PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH" INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg TMPDIR=/tmp python3 -B -m unittest discover -s tests -q` 共 **373 项全部通过（55.233s，0 失败、0 跳过）**，新增 `tests/test_reference_save_entrypoints.py` 与 `tests/test_original_projects.py`，扩充 `tests/test_reference_boxes.py` 与 `tests/test_ops_fusion.py`。
- 全部修改前端脚本通过 `node --check`，`git diff --check` 通过，`git diff -- web/index.html` 为空。
- 基于正式库只读备份在临时库完成「四框带时间段原子保存 → 新建项目 → `bind_references` 冻结绑定 → 融合与逐镜脚本 → 管理员分镜审核 → 三类交付包 → `clone_recipe` 克隆配方」全链路核验，1440px 桌面与 390px 移动视口浏览器检查无横向溢出、无控制台错误。正式库 `ops_original_project*` 均为 0 行，费用账本（5 条）与 DataXAPI 记录（8 条）保持不变。

**已知边界**

- 融合简报与项目初稿沿用本地确定性规则（`generator=local_rules`），未调用付费大模型、外部视频渲染或自动操控剪映；口播时长为规划预算估算；发布回执为带出处的人工登记记录，未部署生产环境。

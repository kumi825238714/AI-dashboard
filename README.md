# 知讯 · AI 教培情报工作台

本机运行的 P0 情报系统，包含业务总控、关键词中心、抖音、小红书和哔哩哔哩采集器。需要 Python 3.9 或更高版本，依赖均来自标准库。项目研发规则见 [AGENTS.md](AGENTS.md)，实际取数、扣费、测试和分模块验收见 [ACCEPTANCE.md](ACCEPTANCE.md)。

## 短视频脚本资产库

`#scripts` 与第 04 组入口统一管理外部结构报告、热点原创生产稿和团队手稿。支持四层结构编辑、七维筛选、逐镜测时、独立冻结版本、版本收藏、通用母版抽离、提词器/分镜复制、热点套用、剪映/真人执行单，以及发布回执和同账号结构推荐。`#retrospective` 查看数据回流，`#fusion` 可进入模板套用。

接口为 `GET/POST /api/ops/scriptLibrary`（别名 `/api/ops/scripts`）；旧收藏和生产 API 保持兼容。写入与 audit 同事务，缺失指标存 null，金标与高表现标签需要发布证据。推荐默认至少 4 条可比基线和 4 条同结构作品；不足时不推断。热点套用当前采用本地规则，5–30 秒继续经过原生产试读/审核/Seedance 能力门禁，更长脚本走剪映或真人执行单。

完整字段、SQLite 增量表、365 项测试与桌面/390px 浏览器证据见 [脚本库验收](docs/script-library-acceptance.md)。在线模型改稿、平台私有数据自动同步、实际视频生成和剪辑执行尚未接通或调用；可先人工编辑和登记授权回执。

## 启动与登录

```sh
python3 -B app.py serve
```

打开 http://127.0.0.1:18746 。首次启动会在 `data/` 下创建 SQLite 数据库和权限为 0600 的角色密钥文件 `access.json`。在本机浏览器打开即以只读身份进入。需要编辑或审核时，点击右上角“切换角色”，选择角色并使用该文件登录。向同事分发时只提供所需角色的单独密钥。管理员可维护词库、设置预算、准许付费执行及审核草稿。运营可创建任务、保存草稿。只读角色可查看来源、快照和导出结果。

```sh
python3 -B app.py view-link
```

此命令生成一次性只读登录链接，有效期两分钟。页面登录后的会话有效期为八小时。页面右上角可切换角色。另一个服务已占用端口时，可为上述两个命令指定相同的 `--port`。

## 公网只读看板

访客可使用服务器 IP 直接查看，无需登录。[打开公开看板](https://43.106.102.166/ai-dashboard/)

公开页按发布时的数据展示三个平台的内容、来源链接、历史互动快照和行业词库。行业资讯与教培热点使用国内大模型官网、云南及昆明政府官网，以及抖音、哔哩哔哩和小红书的 AI 相关记录。页面标明快照导出时间，游客页面在前台每 60 秒检查一次已发布数据。采集、分类和公开发布需另行运行。

单次免费更新可从上一次发布所用的数据库运行。此命令读取国内官方来源、按发布时间搜索 B 站，并使用库中已有的抖音和小红书观测。只有本轮取得有效观测且分类成功才写出归档。命令输出逐来源的任务 ID、状态和快照数。服务器发布沿用下方流程。

```sh
python3 -B app.py --db data/public-live/intelligence.sqlite refresh-public --archive /tmp/edu-dashboard-public.tar.gz
```

更新时，先从当前数据库导出独立的发布包。

```sh
python3 -B app.py export-public --archive /tmp/edu-dashboard-public.tar.gz
shasum -a 256 /tmp/edu-dashboard-public.tar.gz
```

经审批后，将归档发送到 ECS，核对 SHA-256，将其中的 `index.html`、`style.css`、`public.js`、`dashboard.json` 放入 `/srv/edu-dashboard-public/releases/<SHA-256>/ai-dashboard/`，再将 `/srv/edu-dashboard-public/current` 原子切换到对应版本目录。切回上一版本的目录可回滚。公网数据接口为 `GET /ai-dashboard/dashboard.json`。

## 创建和追踪任务

在「任务调度」中创建单项任务，或选择「采集、分析及行动建议」。后者会建立带依赖的采集、趋势分析、市场研究、选题和每日行动任务。在「平台情报」打开一条内容可查看原始来源、原始响应、历史指标、变化窗口及判断依据。可从详情调度脚本和视频提示词，或在模型不可用时编辑人工草稿。待审核草稿可复制和导出。

```sh
python3 -B app.py enqueue collect '{"platform":"bilibili","scope":"snapshot","target":"BV1fmKc6DEWk"}'
python3 -B app.py work --limit 1
python3 -B app.py task <任务ID>
```

`serve` 默认包含后台调度器，每 20 秒检查到期项目。定时采集在「调度设置」中按平台启用。默认抖音热榜 30 分钟，其他热榜与重点关键词 60 分钟，账号 120 分钟。关键词以自身间隔和平台最低间隔中较长者为准。重点内容按首次发现后 1、6、24 小时建立补拍任务。关机期间 SQLite 保留任务，服务重启后调度到期任务。每个 DataXAPI 付费任务都须获得本次审批，配置预算仅设上限。

仅消费用户已排队或已审批的任务、不自动建立周期采集单时，使用 `serve --no-schedule`；它跳过 `jobs.tick`，保留 `jobs.run_one`。未审批的付费任务仍停留在 `approval`。`--no-worker` 继续同时停用通用调度与队列消费。参考视频调度独立沿用原规则，可按需搭配 `--reference-worker`。

单独执行 `app.py tick` 可以检查到期计划。`--db` 是全局参数，放在子命令前可指定独立数据库。命令行按操作系统本地用户权限运行。

## 数据源、模型和费用

- 抖音和小红书的在线任务使用 DataXAPI。看板走 HTTPS，Codex 已注册同名 MCP。两者在 macOS 优先使用服务端环境变量 `DATAXAPI_API_KEY`，其次读取登录钥匙串服务 `com.dataxapi.agent`、账号 `local-agent`。密钥没有进入项目。工程目录移动后，应将 Codex MCP 中的桥接器绝对路径更新为新位置。[DataXAPI 接入说明](https://dataxapi.com/agents.md)
- 取数价格以供应商回执为准。本轮报价下，抖音搜索 US$0.02、详情 US$0.002，小红书搜索与详情各 US$0.02。每次请求带幂等键及硬限价。看板持久化已预留金额、结算金额和请求 ID。额度耗尽或扣费未确认时暂停后续调用。免费回执复核见下方接口。MCP 直连由当前 Codex 对话取得人工批准，独立于看板流水。
- B 站使用实际可访问的公开视频接口，遇到访问限制记录状态。也支持管理员导入已授权或合法保存的原始数据。绝对数按平台口径展示。缺少播放或粉丝分母时，对应比率保留 `null`。
- 在线默认 `gpt-6.2-sol`，可用 `OPENAI_MODEL` 调整同系列模型。将 `OPENAI_API_KEY` 注入后端环境。默认费率根据 Sol 配置为每百万输入 US$2、每百万输出 US$10；更换模型时应同步核对并调整。模型按返回的 Token 和配置费率估算费用。[OpenAI 模型目录](https://developers.openai.com/api/docs/models)
- `INTEL_MODEL_MODE=auto` 按 OpenAI 端点的网络可达性路由。也可设为 `online` 或 `offline`。离线 Kimi 需要本机已运行的 OpenAI 兼容推理服务。服务根地址 `KIMI_LOCAL_URL` 默认 `http://127.0.0.1:8000/v1`，模型名 `KIMI_LOCAL_MODEL` 默认 `kimi-k2`，可按服务配置 `KIMI_LOCAL_KEY`。本地模型权重和推理服务由运行环境提供。
- 采集、计算比率、词匹配和统计都走普通程序。生成任务只处理文本并校验来源 ID、原链接、时长和正文。Seedance 提示词作为草稿进入审核。第一阶段只到草稿交付。

## HTTP 接口

JSON 接口支持角色 Bearer 密钥或同源 HttpOnly 会话。服务仅绑定本机回环地址。

| 路径 | 用途 |
|---|---|
| `POST /api/login`、`POST /api/logout` | 登录或退出 |
| `GET /api/overview`、`GET /api/status` | 总览与采集状态 |
| `GET /api/content?platform=douyin`、`GET /api/content/{id}` | 平台内容与快照详情 |
| `GET /api/evidence/{id}`、`POST /api/content/{id}/track` | 原始响应和加入追踪池 |
| `GET/POST /api/categories`、`PUT/DELETE /api/categories/{id}` | 独立建立、重命名或删除空的一二级分类 |
| `GET/POST /api/keywords`、`PUT/DELETE /api/keywords/{id}` | 编辑关键词及两级分类、同义词、排除词、组合、品牌、优先级、频率 |
| `GET/PUT /api/settings` | 平台计划、账号池、阈值、权重和预算 |
| `POST /api/tasks`、`POST /api/pipeline` | 提交独立任务或带依赖的工作流 |
| `GET /api/tasks`、`GET /api/tasks/{id}` | 任务输入、输出、依赖、日志、历史尝试和费用 |
| `POST /api/tasks/{id}/review`、`/retry`、`/draft` | 审批、重试、保存人工草稿 |
| `POST /api/tasks/{id}/receipt`、`POST /api/provider/resume` | 免费核对 DataXAPI 回执、余额恢复后解除暂停 |
| `GET /api/audit` | 管理员查看写操作记录 |

采集输入含 `platform` 和 `scope`。热榜用 `hot`，重点词用 `keyword` 与 `keyword_id`，账号或快照用 `account` 或 `snapshot` 与 `target`。小红书另支持 `topic` 和 `comments`。抖音低粉榜可用 `scope=hot`、`board=low_fan`。按页产生独立请求，额外页需要相应授权。

授权导入使用 `python3 -B app.py enqueue import @文件.json`。输入对象含 `platform`、`source_url`、含时区的 `observed_at`、`provenance` 和 `records` 数组。可另传 `source_response` 保留完整响应。原始记录和摘要分别保存。样例与契约测试使用临时数据库。

## 复查

```sh
python3 -B -m unittest discover -v
node --check web/app.js
python3 -B checks/keyword_acceptance.py --db /tmp/新的关键词验收.sqlite
```

最后一条会向 B 站请求免费公开数据，需要网络和一个新数据库路径。运行 01–05 验收时使用的主数据库位于 `data/intelligence.sqlite`，只读检查可用 `sqlite3 -readonly data/intelligence.sqlite`。

## 授权素材复核

本机操作员可为库中已有视频关联自己有权分析的 MP4 或 MOV。视频解码需要 PATH 中的 FFmpeg，也可用 `INTEL_FFMPEG` 指定可执行文件。

```sh
python3 app.py analyze-material douyin 视频ID 授权原片.mp4 --provenance '素材提供方和授权说明'
```

详情页的“授权素材分析与来源”展示素材 SHA-256、对应快照时间和分析版本。请留存原文件供复算。抖音开头分析只使用前三秒实际取样的亮度和帧间变化，留存率需要独立的观众行为数据。


小红书沿用同一命令，把平台改为 `xiaohongshu` 并传入笔记 ID。图文或视频笔记可关联 PNG／JPEG 封面，视频笔记也可关联 MP4／MOV。封面复核显示四个区域亮度和整体对比度，视频显示前三秒内的采样。收藏率和低粉高收藏标记需要各自的真实分母或粉丝数据。

B 站已收录视频可用 `analyze-material bilibili 视频ID 字幕.vtt --provenance '授权来源'` 关联 VTT、SRT 或 B 站 JSON 字幕。多分 P 视频须追加 `--part 编号`。每条时间码保留原文、分 P 和跳转链接。原创选题从字幕命中的当前关键词生成；只有标题或简介时沿用主题级建议。此流程在本机确定性解析，模型 Token 与转写费用均为零。

## 行业资讯

“行业资讯”可单独采集公开订阅源并查看原始链接、发布与发现时间、分类及选题。订阅计划在“调度设置”选择来源和频率，默认关闭。一次性采集也可经 `POST /api/tasks` 或命令行提交。

```sh
python3 app.py enqueue collect '{"platform":"webintel","scope":"feed","source":"deepseek_news"}'
python3 app.py work --limit 1
```

`GET /api/web-intelligence` 提供来源目录和情报清单。经授权的行业媒体、知乎和微信公众号文章可通过同一 `import` 入口选择 `webintel` 平台导入；每条提供 title、url，可选 author、description、含时区的 published_at，以及经核实的 original_url。记录同一原文的转载会归于同一条选题线索，并保留各自出处。

## 数据治理与历史库

“数据治理”显示同一事件的来源、首次观测平台、平台数及待审候选。管理员可合并或拆分两条内容，保留原始链接和人工决定。来源详情附带 1 小时、6 小时、24 小时、7 天、30 天的历史窗口、实际观测跨度与平台内百分位。没有合格基准的指标显示为空。

| 接口 | 用途 |
|---|---|
| `GET /api/governance/content/{id}?at=Unix秒` | 截止指定时间的质量、最近成功观测、历史变化、原生指标百分位 |
| `GET /api/governance/events` | 事件成员、置信度依据与待人工复核的近似项 |
| `POST /api/governance/events/decision` | 管理员提交 action 为 merge 或 split 的两个内容 ID（left、right） |
| `POST /api/governance/events/rebuild` | 按当前阈值及已保存的人工决定复算 |
| `GET /api/governance/records/{实体名}` | 查看统一内容、快照和生产实体 |
| `POST /api/governance/records/storyboard`、`.../publish_metric` | 管理员记录分镜或已经发生的发布指标；要求来源与脚本版本 |

调度设置可修改新鲜度、窗口容差、事件阈值与特征权重。来源不足或过期的内容保留在看板，自动行动建议只使用质量门槛内的候选。发布指标登记只写入观测记录。

## AI 教培热点与人工盲标

“教培热点”按已入库事件展示 A—E 类、来源、教学切口、真实问题、生命周期、评分与建议动作。运营可运行 `classify` 任务保存本轮结果。D 类由管理员分别审核自然关联和风险，保留依据和版本。E 类持续监控。生成入口在建任务、费用审批和执行前检查准入，现有草稿仍可查询及导出。

| 接口 | 用途 |
|---|---|
| `GET /api/hotspots`、`GET /api/hotspots/content/{id}` | 事件热点卡、单条来源的分类与准入 |
| `POST /api/hotspots/review/{事件ID}` | 管理员提交 version、naturalness、risk、note |
| `POST /api/evaluation/seed` | 管理员从已有真实来源建立待盲标样本 |
| `POST /api/evaluation/samples`、`GET /api/evaluation/samples` | 冻结样本或查看标注队列 |
| `POST /api/evaluation/label/{样本ID}` | 登记人工 category、relevance（0–100）、annotator、expected_version |
| `GET /api/evaluation/results` | 统计标注数、类别覆盖、混淆矩阵、准确率和平均绝对误差 |

真实内容和验收情境分开计算。人工标记与 Codex 辅助标记各有版本、分类一致率、相关度误差及混淆矩阵。“查看 Codex 标注”可单独查看辅助判断与理由。人工标签有独立版本；待标样本不进入准确率分母。公开包仅展示已保存分类任务中可公开来源的类别、日期和分数。

可用已有验收库分组复算已冻结的 Codex 标注。两条命令分别输出 25 项参考集与 10 项独立留出集的结果。

```sh
python3 -B checks/classifier_acceptance.py --db data/acceptance-20261204/09-classification.sqlite
python3 -B checks/classifier_acceptance.py --db data/acceptance-20261204/09-classification.sqlite --reference education_holdout
```

## 云服务器每小时免费更新

在已部署静态看板的 Linux 服务器上，`edu-dashboard-refresh.timer` 可在启用约 45 秒后首次触发，之后每小时整点运行。服务器重启后可补跑。服务用专用账户读取 DeepSeek、MiniMax、Kimi 官网、云南省科技厅、昆明市教育体育局及 B 站公开来源。抖音、小红书沿用已有观测时间。私库的 DataXAPI 和模型预算设为零。

从已提交版本生成独立安装包。安装器依赖现有看板发布目录、已验收快照、systemd 和 Python 3.9 以上。单文件安装器在目标服务器由管理员执行。运行时校验哈希，完成采集和分类后才切换公开版本。

```sh
python3 deploy/hourly/package.py --rev HEAD --out data/hourly-build
```

下列只读命令在服务器上核对上次触发时间、本轮采集和分类结果、实际费用调用数、公开版本及下一次执行时间。

```sh
systemctl list-timers --all edu-dashboard-refresh.timer
systemctl show edu-dashboard-refresh.service -p Result -p ExecMainStatus
sudo cat /var/lib/edu-dashboard-refresh/last-run.json
readlink /srv/edu-dashboard-public/current
```

游客在行业资讯中可按来源类型及行业分类筛选，在教培热点中可按 A／B／C／D 类筛选。两栏各自保留筛选和页码，每页最多 25 条。

## 11｜热点价值评分

运营看板的“热点价值评分”支持计算、查看依据、调整策略及历史回测。默认六项依次为教培相关度 25%、增长速度 20%、短视频转化价值 15%、学习需求 15%、获客潜力 15%、新鲜度 10%。默认仅教培相关度必填。管理员可修改权重、必填项、入池阈值和最低置信度。

评分任务 `score` 计算时冻结事件、证据和策略版本。必填缺失或可用权重之和为零时总分为空。仅可选项缺失时按可用权重重算，显示 partial 和缺项。默认 85 分以上（含 85）且通过质量、分类及置信度门禁才能进入优先池，70 分起可观察。回测只对当时的冻结证据重放权重和阈值。历史回放不估算未来播放量或实际招生转化。

| 操作 | 接口 |
|---|---|
| 创建评分任务（运营或管理员） | `POST /api/tasks`，提交 `{"kind":"score","input":{}}` |
| 最新或指定批次、版本清单 | `GET /api/value-scores[?run=批次ID]`、`GET /api/value-scores/history` |
| 读取或保存当前策略 | `GET /api/value-scores/policy`、管理员 `PUT /api/value-scores/policy` |
| 在冻结批次上回测 | `GET /api/value-scores/backtest?run=批次ID&policy=策略ID` |

数据库增加 `value_score_policy`、`value_score_run`、`value_score_item`。公开导出仅把同版本且满足既有来源规则的热点与分项关联，历史未评分行显示“尚无评分”。免费刷新命令在分类之后调度评分。

## 12｜同行监控

运营端“同行监控”支持按平台原生作者 ID 添加抖音、小红书、B 站和微博账号。管理员可以分组、编辑、暂停、移除或恢复账号，查看者可查作品原文、各次观测、粉丝变化及研究依据。作品每页 25 条。再次登记已移除的同一账号可沿用原历史。

运行中的运营调度器按账号间隔扫描已有观测，默认 120 分钟。B 站使用公开空间接口。抖音及小红书的新增联网采集须逐次审批，日常扫描使用已有证据。微博支持从已核验的公开页面或授权数据导入作品。公开价格须带金额、币种、计价单位和出处。没有取得价格、封面风格、粉丝或公开提问时显示缺失。

异常比较使用同一账号较早发布的同类作品，按同一平台指标取中位数。默认至少 5 条基线作品，达到中位数的 3 倍创建研究任务。这两个参数可按账号调整。研究保存判定时的作品、每条基线链接和指标，重复检出沿用同一任务。分组竞争比较显示覆盖账号数和作品数，资料缺口依据实际公开提问，尚待核实的结论会标出。

| 操作 | 接口 |
|---|---|
| 账号目录、同组筛选与历史详情 | `GET /api/competitors[?group=分组ID]`、`GET /api/competitors/accounts/{id}` |
| 管理账号和分组 | 管理员 `POST /api/competitors/accounts` 或 `groups`，更新、移除对相应 ID 使用 `PUT`、`DELETE` |
| 录入作品观测、申请账号采集 | 管理员 `POST /api/competitors/accounts/{id}/observations` 或 `collect` |
| 扫描库存、查询异常研究任务 | 运营或管理员 `POST /api/tasks`，提交 `{"kind":"competitor_scan","input":{"account_id":"账号ID"}}`，通过 `GET /api/tasks/{id}` 查询结果和日志 |

数据库新增 `competitor_group`、`competitor_account` 和 `competitor_observation`。采集证据及快照沿用原表，分析和研究沿用任务、依赖和日志表。同行监控的运营接口需要登录。

原公网看板在 `/ai-dashboard/#scores` 提供评分与来源，在 `/ai-dashboard/#competitors` 提供同行账号、原文和作品历史。游客读取静态快照，账号管理与费用审批继续在运营端进行。

云端运行包首次加载已验收的四个账号和九次真实观测，记录初始化回执。每次免费刷新会处理已到期的同行任务，并在分类和评分成功后切换整份游客快照。抖音、小红书与微博的历史保留实际观测日期。旧版已发布热点沿用同一证据对应的初始策略评分，云端重新取得和分类的内容使用本轮分数。

## 14｜AI 教培垂直热点看板

本地运营端从“数据总览”进入。顶部七项筛选可组合、保存或导出，主榜每页 25 条。点击标题可核对原文、快照、平台内增长分位、评分项与审核门槛。首页的热点指标随筛选变化，制作待办显示团队工作区的记录。筛选方案、收藏和运营备注由这个工作区的账号共享。

「热点中心」按平台分别排出前 20 条视频，标题下显示当前入榜视频总数。点击平台名可跳转到对应榜单。同一热点下的多条作品分别排名、打开详情和导出。点击「查看原视频」在新标签页打开平台作品，点击「历史快照」核对历次实际采集值。

| 榜单 | 采集和展示范围 |
|---|---|
| 全网 | 已接入来源中所有行业的热点视频，包含下列两个范围 |
| AI全网 | 以 AI 技术、产品、应用或教学为主题的视频，包含 AI教培 |
| AI教培 | 明确讲授 AI 知识、工具用法或技能的教学、实操和培训视频 |

分类依据作品自身的标题和简介。仅有账号名、标签、推广语或制作声明提到 AI，不能作为入榜依据。普通教程不进入 AI教培。教培评分仍用于选题评估，独立于视频的入榜判断。历史视频在读取时适用相同规则。三个分类分别从已采集的作品中筛选，再按平台排名，因此子分类入榜的作品可能没有进入全网前 20。

| 排序 | 排名依据 |
|---|---|
| 综合热度 `heat`（默认） | 最近快照中实际提供的点赞、转发、评论和收藏数之和。缺项时标记「部分指标」 |
| 点赞量 `likes`、转发量 `shares`、评论量 `comments` | 按所选指标的最近观测值降序排列 |
| 热度增长 `growth` | 时间窗口内最近两次观测均有值的互动指标增量之和，除以实际间隔小时数。缺少基线、无共同指标或计数回退时不参与 |

每个平台最多取 20 条，缺少原视频链接或本榜排名依据的作品不占名额，真实零值可参与。并列时依次按观测时间、来源名次和平台内容 ID 确定顺序。切换排序、筛选、刷新和导出只读取本地数据，不产生供应商费用。筛选时间指观测时间。平台返回的候选有限，榜单表示已采集样本的排名。

编辑或管理员可在应用平台筛选后点击「采集各平台前20」或单平台采集按钮。B 站读取免费全站榜。抖音全网使用高赞视频榜，AI 分类使用热门搜索。小红书仅提供话题热榜，因此采用“热点”“AI”“AI 教程”关键词视频搜索，评论榜优先按评论搜索。每个目标平台单独请求一份候选，校验、过滤、去重后按所选维度最多保存 20 条视频快照，原始响应保留在来源证据中。增长榜缺少基线时用剩余名额留存首次观测，首次观测不会作为增长值。平台没有返回足够数据时保留已有记录。

抖音和小红书沿用每次计费审批。相同参数的待审批、排队或执行中任务会被复用。管理员在任务详情中核对费用并批准，关闭后台采集器时可以点击「执行已批准的采集」。此操作只领取所选的已审批任务，原有预算、幂等键和回执流程继续生效。

`POST /api/dashboard/collect-videos` 接受 `view=all|ai_all|education`、`platform=all|douyin|xiaohongshu|bilibili` 和上述 `sort`，返回各平台的任务、状态与消息。旧客户端只传 `view` 时仍只执行免费 B 站采集。管理员可调用 `POST /api/dashboard/video-tasks/{id}/run` 单独执行已批准的付费任务。普通采集任务可指定 `input.video_scope` 和 `input.video_sort`。

本地 `GET /api/dashboard` 和 `/api/dashboard/export` 使用相同的筛选及排序规则。`boards[]` 记录各平台候选、可排名及展示数，`items[].ranking` 携带平台、排名、排序值和参与计算的字段。三个视频榜的 `total` 和 `video_total` 均为入榜作品数，一次返回所有平台的入榜视频。总览仍按热点分页。详情 `/api/dashboard/events/{id}` 支持 `view`、`platform`、`video_id` 和 `listing_window`，趋势图的时间窗口单独使用 `window`。每条视频的 `scope` 表示最具体的所属范围。列表的 `items[].videos[]` 和详情的 `card.videos[]` 按作品返回 `content_id`、`original_url`、`cover`、`title`、`author`、`platform`、`published_at`、观测证据及 `metrics`。曝光、播放、点赞、转发、评论、收藏分别使用 `impressions`、`views`、`likes`、`shares`、`comments`、`favorites`。实际零值显示为 0，未提供或被标为近似的值返回 null，显示「暂无数据」。小红书视频不会把笔记浏览数当作播放次数。

原链接和地址来源沿用 `raw_content.body`，仅有平台 ID 时可生成规范作品页，按 ID 补拍时保留之前的原始分享链接。新指标沿用 `metric_snapshot.metrics`，无需迁移或回写旧快照。仅加载受信平台图片域名的 HTTPS 封面，地址失效、被平台限制或缺失时显示「封面暂无数据」。当前视频采集范围为抖音、小红书和哔哩哔哩。

从热点详情选择“建立选题 / 查看制作”。每个可制作的热点默认生成四个不同角度的规则草稿。采纳后可生成 5 至 30 秒的逐镜头脚本。用本机语音或真人试读核对口播，再提交管理员审核。审核通过的脚本可建立分镜，审核过的分镜可进入提示词工作台。提示词通过模型和素材复验后可复制、导出或加入制作计划。已有产物可在对应库中查阅。

本次本地运行使用已验收来源库的独立工作副本，复用原来的本机角色文件。重新启动该工作台可运行以下命令。浏览器访问 `http://127.0.0.1:18746/` 即可只读浏览，重开窗口或刷新也无需密钥。编辑及审核可在“切换角色”中使用本机的 `data/access.json`。此启动方式关闭通用后台任务，单独保留参考视频的定时检查。是否实际搜集由「智能寻找视频」的开关控制。

```sh
python3 -B app.py --db data/module-14/workspace/intelligence.sqlite serve --no-worker --reference-worker --port 18746
```

| 接口 | 用途及权限 |
|---|---|
| `GET /api/dashboard`、`/api/dashboard/export` | 各角色查询榜单、趋势与分布。导出返回全部符合当前条件的行 |
| `GET /api/dashboard/events/{id}?window=7d` | 原始来源、证据 ID、平台内指标、评分依据、备注和当前制作进度 |
| `GET /api/dashboard/presets`、`POST /api/dashboard/presets`、`DELETE /api/dashboard/presets/{id}` | 读取团队筛选方案，编辑或管理员可保存和移除 |
| `POST /api/dashboard/events/{id}/{favorite,note,verify,merge}` | 收藏、备注、对照当前快照核验或人工合并。合并仅限管理员 |
| `GET /api/dashboard/production`、`GET /api/dashboard/events/{id}/production` | 团队队列、已有制作版本、待办与失败记录 |
| `POST /api/dashboard/events/{id}/production` | 运营或管理员按 `action` 和当前 `revision` 保存，可提供 `request_id` 幂等重试。脚本和分镜审核仅限管理员 |

主榜与导出共用 `view`、`platform`、`window`、`q`、`category`、`lifecycle`、`min_score`、`quality`、`sort`。老事件从已有库读取。运营服务启动时增量创建 `dashboard_event_meta`、`dashboard_filter_preset`、`dashboard_action_failure`、`dashboard_production_event`、`dashboard_production_action`，并复用已有任务、依赖、日志、脚本版本与分镜表。

## AI 视频搜索与拆解

打开[智能寻找视频](http://127.0.0.1:18746/#videoSearch)，输入创作需求或选择示例。「搜索本地库」读取已有记录。「立即采集」在所选平台的网页里寻找新视频。每站最多收录 20 个不同作品，综合推荐默认显示前 20 条，可切换平台分别查看。标题、简介和互动只用于筛选候选。全片拆解要求实际观片，配音与音乐资料另行核验。

### 连接本机 Chrome

- 此工作区使用「AI教培专用」Chrome 个人资料。首次配置时仅在该窗口加载项目的 `chrome-reference` 文件夹，打开 `http://127.0.0.1:18746/#videoSearch`，管理员在「绑定『AI教培专用』账号」里核对配对指纹并确认绑定。只有该资料中的扩展能领取和回传网页任务。请保留该窗口的看板标签页，完成配对后可使用只读身份。服务重启后扩展自动重连，浏览器关闭、网络断开或标签页休眠时本轮可能受限，不会转用 Subs。浏览器不会收到模型密钥。
- 扩展只操作看板新建的三站任务标签页，不读取 Cookie、密码或个人浏览历史。专属随机凭据存在该 Chrome 资料的扩展本地存储中，服务端只保存 SHA-256 指纹。凭据仅适用于任务领取与回传，不授予管理、修改开关、审批模型或读取看板其他数据的权限。扩展重装后指纹会改变，必须重新绑定。
- 未绑定的全新工作区可用独立 Chrome 目录，首次点「打开登录」在各平台登录，需本机 Chrome 与支持内置 Web API 的 Node.js。两个浏览器目录的登录状态相互独立。已绑定的工作区只有管理员主动解绑才会切回独立窗口。
- 运营或管理员可更改每小时搜集需求和开关。定时搜集覆盖三站，关闭时仍可手动搜集。开启或更换主题后在下次调度检查时执行。同主题的全平台手动搜集重置一小时间隔。常规服务默认有调度，使用 `--no-worker` 时需同时传入 `--reference-worker`。全新库默认关闭。服务关闭或设备休眠时暂停，恢复后至多执行一次到期任务。搜集不触发模型、不走三站数据 API，不提交敏感查询。
- 按本地主题、时间、中文双字 TF-IDF 相似度、全片证据、同平台互动和时效排序。近期默认 30 天，可指定「近 7 天」。网页缺失发布时间的候选标为待核对。平台显示的缩略数字不换算成精确计数，未知值存为空。链接或封面可能过期，重新搜集可取得新的作品页链接。

### 观看与拆解

1. 管理员打开候选的「全片拆解」，核对画面使用权限、模型、当日剩余次数和单片请求上限。默认优先使用已通过 ChatGPT 登录的本机 Codex，画面经网络发送到所选服务。Codex 使用账号额度，无需 OpenAI API 密钥。备选 Kimi、DeepSeek 仅在手动选中并批准后按量调用，失败不会自动切换。密钥保存在服务端数据库同目录的 `reference-models.json`，文件权限 0600。环境变量 `MOONSHOT_API_KEY` 或 `KIMI_API_KEY`、`DEEPSEEK_API_KEY` 优先。
2. 浏览器从头静音播放至片尾，核对作品 ID、时长、进度、首尾覆盖和跳播。前三秒约每半秒取一帧，之后约每秒一帧，最长边 576 像素。快速切换可能落在两帧之间。默认片长上限 180 秒。网页限制、跨域保护、缺帧、长片超限或无法确认片尾时停止，不能用标题或简介补写报告。
3. 点「观片记录」可按最近提交时间查看本次状态与已有报告。报告内的「单独查看本片拆解」可在本机直达该作品，按当前快照读取。每段最多 30 帧，相邻分段重叠一帧，多段另发一次汇总请求。模型需按顺序返回每帧观察，引用片内已有时间点。未通过校验时不展示报告。报告区分画面、动效、光影、可见脚本及吸引力假说。未分析音轨，配音与音乐缺失时标记为暂无数据。仅持久保存观察、时间、摘要、校验值及调用记录，临时帧随任务清理。
4. 配置项包括 `INTEL_CODEX_VISION_MODEL`、`INTEL_KIMI_VISION_MODEL`、`INTEL_DEEPSEEK_VISION_MODEL`、`INTEL_VISION_BATCH_FRAMES`。默认型号依次为 `gpt-6.2-astra`、`kimi-k3.1-pro-highspeed`、`deepseek-flash`。单片策略在 `reference_vision_policy`，受每日调用和预算设置约束。API 费用预留不等同于服务商实际扣款，需核对账单。已发起的付费任务不会自动重试。
5. 可多选保存到动效、视觉风格、视频结构或热点参考框。在报告完成后可更新先前保存的证据。[AI 融合创作](http://127.0.0.1:18746/#fusion)按选题和自有场景选用，历史方案保留引用时的版本。

### 配音和爆款音乐

完成全片观片后，编辑或管理员可在本机报告里展开「用本机原件核验声音」。选择与画面同版、单音轨、40 MiB 以内的带声视频或音频。Mac 需装有 Swift 和 Apple SoundAnalysis。请先核对文件版本，系统可以核对作品、快照、观片记录和时长，无法自动识别等长的不同剪辑。听音只使用提交的本机原件，不读取平台网页音轨，不播放、不导出、不向外部模型发送。临时文件随请求清理，报告保留时间窗摘要、测量值和查重摘要。

「本机声音时窗证据」列出从头到尾的覆盖范围和人声、音乐等分类提示。单窗约 0.975 秒，窗口有重叠，连续同类命中显示最高置信度。可用环境变量 `INTEL_SOUND_CONFIDENCE` 设置记录阈值，范围 0.5 至 1，默认 0.65。分类较明确时，报告给出说话段估计基频分布及混音电平变化。弱背景声可能漏检，低音量可能来自多种原因，不能直接当作口播停顿。识别出音乐类声音也无法确定曲名或热度。已核验的人声或曲目资料会保留，声音分类单独列入依据。

「配音」区分画面字幕、网页字幕轨、人工核验与独立人声测量。画面只统计示例文字第一次出现和换句的时刻。网页字幕轨可统计字词数和字幕间隙。两者均不能证明实际发音、语速或停顿。小红书部分笔记通过网页进度条核对完整一轮的首尾和进度，报告会提示时码为估算值。无法确认连续进度的笔记不会提交模型。

「爆款音乐」展示作品页的可见标注和可核实的曲目资料。曲名、署名、平台使用量、热度、情绪、场景和授权范围按来源分别登记。样本使用频次按每条视频最新登记的曲名和署名去重，不能用作平台热度。未显示标注时无法判断原片是否有音乐。

编辑或管理员可从报告点击「登记本片配音」或「登记本片曲目」。打开时预选同一作品，先核对来源，未知项留空。每类资料以最近一次登记为准，保留历史记录。返回报告后读取新资料，无需再次观片。视觉模型只接收无声画面，扩展不取音轨，登记资料不会随画面发往模型。

项目 Skill 位于 `.agents/skills/video-reference-search/`。使用 `/video-reference-search 帮我找近期热门的知识科普视频`。也可在项目根目录运行只读查询。

```sh
python3 -B .agents/skills/video-reference-search/scripts/find.py '近期热门的知识科普类视频' --platform douyin --limit 3
```

| 接口 | 用途与权限 |
|---|---|
| `GET /api/references/search?q=…&platform=…` | 省略 q 使用定时需求，显式空值查询全库。watched=1 查观片记录，work 指定作品 |
| `GET /api/references/analysis/{content_id}` | 当前快照的观看状态和分段证据，成功前 dimensions 为空。本机听音成功后可读取 vision.local_sound |
| `POST /api/references/sound` | 仅本机编辑或管理员提交 content_id、snapshot_id、watch_id、same_edition、extension 和 file。仅接受文件内容，拒绝路径和远端链接 |
| `GET /api/references/status` | 三站结果、开关、下次运行、浏览器状态、模型就绪状态与可用次数 |
| `POST /api/references/open`、`collect`、`settings` | 运营或管理员打开指定官网、立即搜集或设置定时需求 |
| `POST /api/references/browser`、`next`、`reply` | 管理员选择浏览器。扩展以专属凭据领取及交回单次任务 |
| `POST /api/references/credential`、`watch` | 管理员配置备选密钥，或提交 content_id、snapshot_id、provider、authorized、approve_calls |
| `GET /api/references/boxes`、`POST /api/references/boxes` | 各角色查看四框及结构化拆解要素（`extracted`、载体类型、重点时间段）。运营或管理员支持单框或多框原子保存（`boxes`）、载体防呆、备注更新、移除及 `action=sync` 同步最新拆解证据 |
| `GET /api/ops/fusion`、`POST /api/ops/fusion` | 读取融合方案与 `projects` 原创视频项目列表（支持 `?project_id=` 查询全链路资产包）。运营或管理员可创建独立原创项目（同一热点可多拍）、`bind_references` 绑定并冻结四维参考、生成融合简报与多版本脚本、导出三类交付单、登记发布回执及 `clone_recipe` 克隆爆款配方；分镜审核限管理员 |

启动时幂等增加 `reference_page`、`reference_hit`、`reference_browser_choice`、`reference_profile_binding`、`reference_watch`、`reference_vision_policy` 和 `reference_vision_call`。沿用 `reference_schedule`、`reference_run`、`reference_box_item`、来源证据、快照、任务及费用账本。旧快照不回填模型结论。按平台和作品 ID 去重，重复搜到的卡片随来源证据保存，保留已有完整指标。按作品和快照防止重复提交分析。

## 15｜热点转原创选题 Agent

在本机「内容生产 → 热点转原创选题 Agent」可从优先池、观察池或全部热点中选择来源。展开输入查看同版评分、实际取得的学习提问、同行作品与已登记课程。每批默认四张卡，可选三至五张和不同方向。每卡保留来源 ID、一个核心知识点、学习问题、原创表达、需复核说法、课程 ID、建议时长和素材要求。企业案例与课程获客方向分别要求可追溯的企业案例和实际课程匹配。运营人员可收藏、修改、采纳单卡，随后在当前版本上生成指定时长脚本。

「生成优先池选题」只处理已保存评分、通过当前证据和自动生产门槛的热点。同一批输入重跑沿用已有选题。热点事实、来源作者的观点和本工作台的原创编排分别展示。传播潜力、获客价值与 Seedance 可行性是制作判断。

管理员可在「公司课程方向」登记课程名称、方向、匹配词与资料链接，或停用已有记录。未登记课程时也可制作知识内容。收藏由本机内容团队共享。游客可查看已保存的选题和证据。

## 16｜爆款视频结构拆解 Agent

在「内容生产 → 爆款视频结构拆解 Agent」选择真实视频。候选使用同平台视频指标和可比样本分位，经教培分类、风险和来源校验。报告列出入选依据、可分析范围、每个维度的证据、七种结构类型及原创改编建议。已有报告可在结构库中按平台或标题查询。重复分析相同输入返回同一报告和任务。快照、规则或授权素材发生变化，可生成新的可追溯版本。

只有标题、简介、公开指标时，结构判断限于实际取得的文字，封面链接不代表已分析封面。需要分析实际画面时可用以下命令关联一部有授权的本地完整作品。文件按平台及原作品 ID 绑定到已有快照，FFmpeg 以每秒两帧测量灰阶，校验素材与平台时长，并保存文件哈希、采样结果及授权出处。人物、情绪、留存和转化等仍须有各自可核验的证据。对完整作品已有人工逐段核验时，可用 `--observations 文件.json` 关联可见表现与时间码。JSON 数组的每项包含 `dimension`、起止秒数 `start`、`end` 和 `observation`，例如人物观察使用 `people`。报告标注人工来源并保留独立版本。

```sh
python3 -B app.py --db data/module-14/workspace/intelligence.sqlite attach-structure-video 平台 原作品ID 授权文件.mp4 --provenance '素材授权记录'
```

| 功能 | 本地接口 |
|---|---|
| 查询或管理公司课程 | `GET /api/production-courses`，管理员 `POST /api/production-courses`、`PUT /api/production-courses/{id}` |
| 生成优先池选题 | 运营或管理员 `POST /api/topic-agent/priority`，请求体为 `{}` |
| 查看与处理单条选题 | `GET/POST /api/dashboard/events/{id}/production`，新增 `generate_topics` 的数量和方向、`edit_topic` 多字段及 `favorite_topic` |
| 候选、报告库及版本详情 | `GET /api/structures/candidates`、`GET /api/structures/reports`、`GET /api/structures/reports/{id}`，列表支持 `platform`、`q`、`page` |
| 拆解真实视频 | 运营或管理员 `POST /api/structures/reports`，请求体为 `{"content_id":"已有内容ID"}` |

课程方向保存在 `dashboard_course`。结构策略与报告使用 `video_structure_policy`、`video_structure_report`。选题沿用现有制作版本，任务输入、依赖、状态和日志沿用现有任务表。画面观测使用 `material_analysis`。两项 Agent 的本地规则执行不调用模型或付费采集接口。


## 18｜短视频编剧

在「内容生产 → 短视频脚本库」选择已采纳的原创选题，填写创意、目标受众、平台、脚本类型和时长。时长可选 5 至 30 的任一整数秒，也可使用六个快捷模板。编剧采用本地规则，围绕选题中保存的一个核心点编写画面、主体动作、台词、后期字幕、转场与声音。已知主题可使用原创教学实例，人工审核时可对照选题来源核查事实和适用范围。

脚本支持逐镜头修改、局部或整稿重做、延长、缩短与比较历史版本。时间轴使用整数毫秒。保存含时间缺口或超时旁白的草稿时，界面会指出具体镜头。点击「本机中文试读并测时」会实际合成 WAV 并数音频帧。在其他系统或需要使用本人语速时，可为每个有台词的镜头选择对应的真人试读整数 PCM WAV。单文件上限 2 MiB，合计 5 MiB。录音和本机合成文件仅用于这次测时，库中保留时长、台词及音频指纹、帧数、采样率与测量来源。修改台词后需要重新试读。

初稿语速和停顿可通过 `script_timing` 配置。本机 macOS 合成默认使用 Tingting 和 165 的语速参数，服务环境变量为 `INTEL_SCRIPT_VOICE`、`INTEL_SCRIPT_SPEECH_RATE`。最终审核以当前版本的实际读时为准。真人录音与台词的内容对应关系由试读者和审核者核对。

## 20｜Seedance 提示词

在「内容生产 → Seedance 工作台」打开已保存的分镜。管理员审核当前版本后，编辑可以选择实际已验证的模型、参数和素材用途，生成全片导演提示、逐镜提示与后期执行单。模型能力不足时，预检会给出缺失字段和修复方法。具备可用组合时，系统按审核过的切点规划整段或分段，保留录屏、字幕和配音制作安排。复制、导出、加入本地制作计划都会复验当前版本。剪辑包包含实际文件名、素材 ID、许可用途和引用镜头。

| 接口 | 操作 |
|---|---|
| `POST /api/dashboard/events/{event_id}/production` | `generate_script`、`edit_script`、`regenerate_script`、`resize_script`、`measure_script`、`submit_script`、`review_script` |
| 同上 | `generate_storyboard`、`edit_storyboard`、`review_storyboard`、`generate_prompt`、`plan` |
| `GET /api/seedance/studio` | 查询本机已验证的模型能力、状态和授权素材 |
| `GET /api/dashboard/events/{event_id}/prompts/{prompt_id}/export?version=N` | 针对指定的当前版本，复验后返回完整结构化交接包 |
| `GET /api/tasks/{script_id}`、`GET /api/governance/records/script_reading_evidence` | 查询当前任务实测证据及版本关联的历史读数 |

新表 `script_reading_evidence` 保存逐版实测，`seedance_capability_receipt` 与 `seedance_asset` 保存能力凭证和授权素材。脚本与提示词继续使用 `dashboard_production_event`、`production_draft_version`、现有任务、依赖、审核与操作日志。历史记录可读。工作台的编写、测时、审核和导出在本机完成。本阶段的「加入生产计划」登记本地制作排期；真实视频渲染需另行授权。平台凭证和素材的服务端登记方法见 [Seedance 适配说明](docs/seedance-adapter.md)。

# 短视频脚本库交付与验收

2026-12-10，Codex；独立 Worktree `script-library`。本次未部署生产环境、未启动采集调度、未调用业务模型中继、付费模型或视频生成。

## 使用与接口

`#scripts`、`#structureTemplates`、`#originalScripts`、`#scriptHistory`、`#scriptFavorites` 使用同一资产库。原创页排除通用母版及外部结构，结构页包括通用母版和金标，历史页保留全部冻结版本，收藏绑定 `(script_id, version)`。`#retrospective` 关联发布观测及旧生产回执；`#fusion` 提供脚本结构套用入口。原有逐镜编剧、审核、分镜、Seedance 流程入口继续可用。

统一 HTTP 接口为 `GET/POST /api/ops/scriptLibrary`，别名 `GET/POST /api/ops/scripts`。所有写入在 `operations.handle` 的 SQLite `BEGIN IMMEDIATE` 事务内验证 editor/admin 角色、写业务记录与 audit；admin 专属基线配置和人工晋升。失败整笔回滚。可传 `request_id`，同 ID 同参数重放返回原结果，参数不同拒绝；热点套用还按模板版本、选题版本及来源版本去重。不存在外部自动扣费。

| GET 参数 | 行为 |
| --- | --- |
| view | scripts / structureTemplates / originalScripts / scriptHistory / scriptFavorites / retrospective |
| q、hook_q、hook_type | 标题/台词/句式组合检索、钩子独立快查 |
| track、genre、narrative、goal、duration、delivery、performance | 七维交叉筛选，时长与实测标签由系统维护 |
| source、state、favorite、audience、course、archived | 来源、晋升状态、冻结收藏、受众、课程、归档 |
| page | 每页最多 25 条；既有生产稿独立分页返回 |
| id、version、compare | 指定冻结版本、全版本历史、前后 unified diff、提词器和逐镜表文本、发布及生产引用 |
| account | 自有账号洞察，返回样本数、指标均值、基线、观测 ID、Top 3 与低表现预警 |

| POST action | 主要字段与结果 |
| --- | --- |
| create / import | source_type=manual + script；external + report_id；ai_original + production_id + production_version |
| batch_import | items，1–25 条同结构导入请求；有一条错误则整批回滚 |
| edit | id、version、script；只允许未归档最新版本，保存 vN+1 |
| extract | id、version；复制节奏和钩子公式，具体台词/画面/素材改为通用槽位，新资产从 draft 开始 |
| star / unstar | id、version；复用 ops_script_favorite，兼容原收藏 API |
| archive / delete | 布尔 archived；仅未发布、未收藏且无生产/母版引用的草稿允许删除 |
| measure | id、version，可选 recordings；真实本机 TTS 或 PCM WAV，指纹与采样帧数绑定台词，测时产生新冻结版本 |
| apply | id、version、event_id、topic_id、topic_version；验证当前已采纳选题及来源准入，生成新原创草稿 |
| handoff | kind=editPlan/shootPlan/seedance、owner、due_date；长短稿均可生成执行单，Seedance 仅 5–30 秒且沿用真实试读/审核/能力门禁 |
| account | platform、external_id、name、authorized=true；登记有管理授权的自有账号 |
| publish | publication 包含 script_id、version、account_id、platform、external_id、published_url、published_at、observed_at、metrics、provenance、source_url |
| promote | admin；id、version、publication_id、reason，须有本版真实发布回执及正向指标 |
| policy | admin；min_samples、percentile、low_streak、window_hours |

`POST /api/ops/fusion` 另接受 `action=apply_script_template`，其余字段同 apply。原 fusion compose/apply 与所有既有 API 均保留。

`script` 的四层结构：`hook={type,formula,first_frame,line}`、`slots=[…]`、`shots=[{start_ms,end_ms,role,visual,action,narration,subtitle,sound,transition,material_source,asset_ids,independent_generation}]`、`ending={interaction,conversion,course_anchor}`；还有 title、audience、course_ids、provenance、tags、is_template。API 返回 starter 和 taxonomy，可直接取样填写。首镜台词须与 hook.line 相同；时间轴从零连续，片长为 5–3600 整秒；未知枚举、素材和停用课程拒绝。UI 支持追加/移除镜头与逐镜字段编辑。

## 数据模型与统计口径

增量幂等新增 7 张表：`library_asset`（最新版本/归档）、`library_version`（冻结 JSON/等级）、`library_request`（幂等）、`library_link`（套用与排产引用）、`library_publication`（发布观测）、`library_policy`（样本与分位配置）、`library_promotion`（晋升依据）。`library_frozen` 触发器禁止覆盖版本 body。

复用 `tasks`、`production_draft_version`、`script_reading_evidence`、`ops_script_favorite`、`ops_own_account`、`dashboard_course`、`video_structure_report`、`dashboard_production_event/action` 和 `audit`。新资产以 draft 任务记录，后台不会自动执行。试读证据、收藏、发布与生产引用均绑定冻结版本。已有库和生产表不改列、不删数据。

- 三种来源独立于 draft → published → gold_template 等级；修改已发布/金标稿创建新的 draft，旧等级与证据保留。
- 外部报告导入只提炼通用建议，保留报告版本、快照和证据 ID，**不会把报告缺失的原片镜头切点伪造成实测**。界面中的建议时间轴可编辑；原片节奏核验仍需完整授权素材与人工时间码证据。
- 热点套用目前采用本地确定性规则，使用热点及已登记课程关联，**不是已接通的在线大模型创作**。5–30 秒同时进入原生产工作台草稿；更长时长留在库中供剪映/真人执行。单独生成执行单不等于通过审核、完成拍摄或控制剪映。
- 发布 URL 校验平台域名及作品 ID；拒绝不明确短链、同一作品跨版本/账号绑定、未来时间、观测早于发布、负数及不合法比例。没有联网验证作品存续或后台所有权，真实数据由有权限的运营人员依据授权回执登记。
- `metrics`：views、likes、comments、favorites、shares、leads、conversions 为整数，retention_3s、completion_rate 为 0–1 比例。缺项为 null，真实零值为 0。缺任一互动分项不算完整互动率，零/缺播放不算互动率或获客效率。
- 仅使用每个作品的最新观测；按同一自有账号及发布后观测时长窗口分组，默认窗口 24 小时。候选作品不计入自己的基线；每项指标至少 4 条其他有效作品才计算高表现，分位采用并列中位秩，默认达到 75 分位且严格高于均值、指标大于零。
- 完播、互动或每千次播放的 leads 效率合格后自动晋升；3 秒留存单独自动打标。人工晋升要求 admin 提供真实绑定回执和核准理由。晋升记录保留当时证据，后续低表现告警不会删除历史晋升记录。
- 推荐以 `叙事结构 × 钩子类型 × 时长档位` 分组；每种结构自身还需至少 4 个可比作品，展示真实样本、基线和证据。默认连续 3 个有效作品低于基线给出停用复核预警。不满足门槛显示当前可比数/所需数；满足门槛但无优势则明确不推荐。游客不返回自有账号和完整发布观测。

## 运行证据

修改文件清单：

- 后端新增 `intelligence/script_library.py`、`script_performance.py`、`ops_script_library.py`；接入修改 `operations.py`、`ops_accounts.py`、`ops_fusion.py`、`ops_plans.py`。
- 前端新增 `web/ops_script_library.js`；修改 `dashboard14.js`、`index.html`、`operations.js`、`operations.css`、`ops_fusion.js`。
- 验收新增 `tests/test_script_library.py`，调整 `checks/dashboard14_browser.mjs` 的可配置测试视口；更新 `README.md`、`ACCEPTANCE.md` 和本报告；`docs/evidence/script-library-*` 保存全量日志、路由/宽度检查 JSON 与两张截图。

全量测试和前端语法检查见 [完整测试日志](evidence/script-library-unittest.txt) 与 [浏览器检查结果](evidence/script-library-browser.json)。新增 18 项测试，覆盖 HTTP 权限、审计失败回滚、三类来源、结构/时轴/语速、七维筛选、25 条分页、冻结历史、收藏兼容、母版、复制、WAV 实测、热点套用/融合、长稿与 Seedance 门禁、发布身份/空值/零值、账号隔离、金标、推荐、低表现预警以及桌面/390px 交互。

最终全量为 **365 项通过，0 失败、0 跳过，57.916 秒**；原 347 项完整保留。正式库只读核对 `sqlite_master` 的 `library_%` 结果为空，新增表仅出现在隔离库。

```sh
PATH=/Users/kumi/Documents/deepseek-harness/default-workspace/wechat-dsh/runtime/node/bin:$PATH \
INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg \
python3 -B -m unittest discover -s tests -v

node --check web/ops_script_library.js
node --check web/operations.js
node --check web/dashboard14.js
node --check web/ops_fusion.js
node --check checks/dashboard14_browser.mjs
```

本机 Node v24.11.0 来自已安装运行时；不新增项目依赖。自动化 UI 通过隔离 Chrome 配置及真实 LocalServer HTTP 服务运行，桌面宽 1440、手机宽 390；覆盖版本编辑/差异/两种复制/收藏/账号登记/发布回执/真人通告/游客权限。旧脚本与提示词工作台原有浏览器用例继续运行。

另用 SQLite `mode=ro` 对正式库做只读 backup，在 `/tmp/script-library-acceptance-2qmgsj8x/intelligence.sqlite` 验收副本上启动 `127.0.0.1:18764 --no-worker`。复制时有 548 条原始内容、7 份结构报告；测试样本仅写副本。Orca 浏览器实际导入既有「AI小白必看！5分钟弄懂Skill！」报告并保存通用结构，7 个入口在 1440 和 390 宽度均无错误、无横向溢出，控制台无错误。费用账本保持 5 条、DataXAPI 调用记录保持 8 条，没有新增付费调用。

[桌面截图](evidence/script-library-desktop.png) · [390px 截图](evidence/script-library-mobile.png)。截图中的「隔离验收」稿为专门测试样本，非真实高表现作品。临时验收服务随 worker 终端结束关闭，正式服务未更新。

## 已知边界与下一步

真实自有账号后台观测、公司课程实战回执及高胜率结构暂未提供；金标和推荐算法已用明确隔离样本验证，不能据此声称真实业务已有高胜率母版。平台私有表现自动同步、在线大模型改稿、实际 Seedance 生成和剪映自动执行均未接通/未调用。本次交付的是可操作、可保存和可审计的本地资产及人工回流闭环。

下一步由运营登记授权账号、课程及足够的同窗口发布回执，核对推荐证据；若要生产部署、自动同步或付费生成，按项目规范另行人工审批。

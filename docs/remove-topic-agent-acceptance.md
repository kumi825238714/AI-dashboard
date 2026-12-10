# 下线热点选题专栏与公司课程链接选填验收

验收日期：2026-12-11。执行人：Codex。目标分支：`main`。

## 结果

- `03 热点转原创` 仅保留 `手动保存库` 与 `原创视频项目工作区`。
- `#topicAgent`、`#topics` 通过既有未知路由规则归一化到 `#overview`，直达、导航 action 和刷新均有覆盖，导航激活项为数据总览。
- 短视频编剧入口迁到 `#production`，数据阶段仍使用 `topics`；空态分别链接 `#fusion` 与 `#production`。
- 公司课程支持不填资料链接的新增、编辑、停用与原创项目关联。只读课程不显示空资料链接，编辑回填为空字符串。
- 系统 Python 3.9.6 全量 **584 项通过，0 failures、0 errors、0 skipped**，耗时 **266.683 秒**。
- 只读浏览器 **10 组检查、59 条现役路由、11 条历史退场路由** 全部通过。
- 1440px / 390px × 浅色 / 深色四组真实 Chrome 专项全部通过：**0 CSP 违规、0 JS 异常、0 内联 style、0 横向溢出**。

## 修改文件

| 文件 | 修改内容 |
| --- | --- |
| `web/dashboard14.js` | 移除专栏、两个页面标题与路由集合成员，复用总览回退 |
| `web/studio1820.js` | 编剧入口迁到生产排期管理，清理空态死链 |
| `web/ops_fusion.js` | 课程链接选填、只读空链接隐藏、安全回填、旧融合入口链接修正 |
| `web/production14.js` | 移除已退场页面的刷新分支，保留内部 `topics` 阶段 |
| `intelligence/production_courses.py` | 空值归一化为空字符串，保留非空 URL 校验 |
| `checks/dashboard14_navigation.json` | 两入口侧栏契约与 59 条路由 |
| `checks/dashboard14_browser.mjs` | 退场回退检查、现有入口迁移，支持 `--url` 参数 |
| `checks/remove_topic_agent_browser.mjs` | 新增隔离 Chrome 四组合导航与课程 CRUD / 项目关联专项 |
| `tests/test_dashboard14_ui.py` | 13 个业务导航项、生产入口与两个旧路由回退断言 |
| `tests/test_studio1820_ui.py` | 编剧初始入口改为生产排期管理 |
| `tests/test_agents1516_ui.py` | 总览制作弹窗交互、全部共享导出方法、结构报告与课程弹窗回归 |
| `tests/test_reference_save_entrypoints.py` | 移除退场专栏步骤，保留其他归集入口断言 |
| `tests/test_editorial_courses.py` | 缺省 / 空串 / null / 空白链接、创建与更新防重、停用及恶意 URL 拒绝 |
| `tests/test_fusion_v2_director.py` | 真实浏览器按新的“资料链接（选填）”标签定位 |
| `docs/remove-topic-agent-acceptance.md` | 本验收报告 |

## 接口与数据库

`/api/production-courses` 的 POST / PUT 接受缺省、`null`、空字符串或仅空白的 `source_url`，保存并返回 `""`。更新时省略该字段仍保留已有值。非空输入仍先经过 `entities._url`，并继续拦截 URL 用户名 / 密码、TOKEN 模式及敏感查询参数；`javascript:void(0)`、`signature=`、`token=`、带凭证链接及非字符串输入均有回归覆盖。

无数据库迁移；保留 `source_url TEXT NOT NULL` 与 `UNIQUE(title, source_url)`，空链接同名课程仍防重。没有更改 `intelligence/original_topics.py` 的课程获客外链门禁，也没有改变 `/api/topic-agent/priority` 等既有接口。

`web/agents1516.js` 原文件未改动，`renderSkillMarkdown, show, clear, selectTab, editing, stateInputs, composition, fieldEditor, editedFields, generator, genArgs` 全部保留。UI 单测通过 `Production14.open('ev')` 验证选题生成、编辑、收藏、采纳和脚本交接，并覆盖 `#videoStructures` 的候选、报告和证据锚点。

## 实测命令与证据

证据目录：`/tmp/remove-topic-agent-20261211/`。

```bash
PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/kumi/.local/bin:/opt/homebrew/bin:$PATH" TMPDIR=/tmp /usr/bin/python3 -B -m unittest discover -s tests -v
node checks/dashboard14_browser.mjs --url http://127.0.0.1:52222 --reader-only /tmp/remove-topic-agent-20261211/overview.png
node checks/remove_topic_agent_browser.mjs http://127.0.0.1:52223 /tmp/remove-topic-agent-20261211
git diff --check
```

六个修改 / 新增的前端检查文件分别执行 `node --check` 并通过：`web/dashboard14.js`、`web/studio1820.js`、`web/ops_fusion.js`、`web/production14.js`、`checks/dashboard14_browser.mjs`、`checks/remove_topic_agent_browser.mjs`。实际 Node 为 v24.24.0。

| 证据文件 | 内容 |
| --- | --- |
| `unittest.log` | 最终 584 项全量通过输出 |
| `unittest-first-run.log` | 首轮发现的旧课程标签断言；修正后完整复跑通过 |
| `dashboard-browser.log` / `dashboard-browser.json` | 10 组只读检查、59 条路由、11 条退场回退 |
| `focused-browser.log` / `focused-browser.json` | 四组合真实新增、编辑、关联项目、停用结果及课程 / 项目 ID |
| `static-checks.json` | 语法、diff 检查与受保护源码无修改证明 |
| `servers.json` / `serve_isolated.py` | 两份数据库副本、临时端口及无后台工作器的隔离服务配置 |
| `production-db-before.sha256` / `cleanup-and-db.json` | 正式库指纹和临时端口关闭证明 |

四种布局各保存 `sidebar-{width}-{theme}.png`、`course-optional-{width}-{theme}.png`、`project-course-{width}-{theme}.png`、`project-saved-{width}-{theme}.png`，共 16 张专项截图；另有总览及手机巡检截图。已目视检查桌面课程表单、手机侧栏、手机浅色项目关联和手机深色课程表单。

## 隔离与保护

- 仅通过 SQLite `mode=ro` 读取正式库，备份到 `/tmp/remove-topic-agent-20261211/viewer.sqlite` 与 `admin.sqlite`；浏览器数据写入仅发生在管理员副本。
- 游客服务端口 `52222`、管理员服务端口 `52223` 均已关闭，并通过连接探测确认。未停止、重启或操作 `18746` 正式服务。
- 正式库 `data/module-14/workspace/intelligence.sqlite` 验收前后 SHA-256 均为：`04382e2f86482fa2fc4153c4b93d3740d9298beab572b89f8081871652674b94`。
- `git diff -- web/index.html web/agents1516.js intelligence/original_topics.py` 为空。`web/` 无 `href="#topicAgent"` / `href="#topics"` 死链，无新增内联样式或禁止等待文案。
- 未修改、暂存或删除用户未跟踪的 `benchmarks/` 和 `知讯 AI 数据看板研发进展（2026-12-09）.pptx`。

## 已知限制与交接

本次范围无未实现项或阻塞项。非 `--reader-only` 全流程脚本的入口已迁移，选题写入交互由隔离 UI 单测验证；本次未对真实源执行付费模型或 Seedance 生成，隔离库当前已验证 Seedance 档位为 0，按既有空态通过巡检。

正式服务尚未热重启。由总控验收本提交后统一处理；本次不部署、不推送、不改变正式数据库。

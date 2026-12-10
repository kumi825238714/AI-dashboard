# 爆款结构拆解：Gemini、模型与速度控件验收

日期：2026-12-11。执行人：Codex。本次在 main 的 `55d90ba` 基础上保留并合入原有 `yyl-step1-v5` 工作树，再叠加本需求；未部署或重启正式服务。

## 实现与接口

- `web/agents1516.js` / `.css`：主标题 `.intro .actions` 常驻模型、速度选择；三个页签共用状态；默认 Gemini + 深度；以 `yyl_model_provider` / `yyl_model_speed` 记忆，切换后保存当前作品。第 ①②④ 步请求均带 `provider`、`speed`。
- `intelligence/yyl_teardown.py`：统一路由、Gemini 本机订阅执行、文本/文件两种输入、1.5 秒进度心跳、审批/预算/幂等复用、内存称呼归一化。Gemini 超时由 `YYL_GEMINI_TIMEOUT_SECONDS` 配置，默认 600 秒，允许 30–1800 秒，并向 CLI 传递 `--print-timeout`。
- `reference_codex.py`：JSON 与 Markdown 两种 Codex 执行均传递所选推理强度；原 `codex` 别名继续有效。
- `yyl_studio.py`：作品 JSON 增加 `model_config: {provider, speed}`；`snapshot()` 按 Gemini、ChatGPT、Kimi、DeepSeek 返回含 `configured/default/model` 的 `providers`，并返回三个 `speeds`。读取已有作品时同步归一化历史脚本、报告和署名的显示副本，保留数据库原文及素材路径、URL。没有新增表或数据库迁移。
- `yyl_prompt.py` / `yyl_thumbnail.py`：共用模型配置与归一化 Skill 文本，默认署名 `@我`，品牌检查清单一致；原生封面模板只在内存副本中替换称呼，CSS 布局保持一致。
- 页面移除了工坊结果、侧栏、候选列表、结构库和报告弹窗中的四维池保存/同步入口。后端旧 `sync_to_pool` 与幂等测试保留，其他模块的参考保存入口仍有回归覆盖。
- `load_archive()` 只归一化内存报告及作品下载副本，benchmarks 原文件不改写。代码中旧称呼只作为归一化函数的匹配输入保留。

| 模型 | 快速 | 标准 | 深度 |
|---|---|---|---|
| Gemini 本机 agy | gemini-4-carbon-low | gemini-4-carbon-medium | gemini-4-carbon-high |
| ChatGPT / codex | gpt-6.2-astra + low | gpt-6.2-astra + medium | gpt-6.2-astra + high |
| Kimi | kimi-k3.1-pro-highspeed | kimi-k3.1-pro | kimi-k3.1-pro |
| DeepSeek | 配置模型，thinking disabled，较低输出上限 | thinking enabled + low | thinking enabled + high，完整输出上限 |

Gemini/ChatGPT 优先本机已登录订阅通道，账本预留为 0。无本机通道时分别检查 `GEMINI_API_KEY` / `GOOGLE_API_KEY`、`OPENAI_API_KEY`；REST 路径仍要求已有 `approved=true` 与足额预算，否则如实返回规则草稿。REST Gemini 使用 `gemini-4-carbon` 与推理强度，可用 `YYL_GEMINI_API_MODEL` 覆盖；OpenAI API 型号可用 `YYL_OPENAI_API_MODEL` 覆盖。没有向付费 API 发起真实请求。

REST 参数核对来源：[Gemini Carbon 模型与三档推理](https://aistudio.google.com/docs/models/gemini-4-carbon)、[Gemini OpenAI 兼容接口](https://aistudio.google.com/docs/openai)、[DeepSeek thinking 与 effort](https://api-docs.deepseek.com/guides/thinking_mode/)。

## 真实 Gemini 证据

全部使用 `/tmp/yyl-gemini-controls-20261211/` 下的独立 SQLite；调用 `/Users/kumi/.local/bin/agy`，未注入模型输出。

1. `live-final/live-gemini-report.json`：真实 `yyl_prompt`，Gemini Carbon High，299.40 秒，10,380 字节、1 段原生导演文档，结构校验通过；204 次进度记录；`subscription=true`，预留/实际扣费均为 0。完整文档为 `live-final/live-gemini-prompts.md`，没有旧称呼。
2. `live-teardown/live-gemini-report.json`：真实 `yyl_teardown`，Gemini Carbon High，227.19 秒，24,767 字节、3 段时间轴，结构校验通过；文档为 `live-teardown/live-gemini-document.md`，没有旧称呼，预留/实际扣费均为 0。
3. 首次完整 Skill 请求在原 300 秒时限安全回退，证据保留在 `live/live-gemini-report.json`。随后明确禁止重新执行 Skill 的安装/采集/存档步骤，完整输出成功。根据实际耗时将最终默认时限提高至 600 秒；不自动重试已提交请求。

复验入口：

```sh
TMPDIR=/tmp /usr/bin/python3 -B checks/yyl_gemini_controls_probe.py --kind prompt --folder /tmp/yyl-gemini-controls-20261211/new-prompt-run
TMPDIR=/tmp /usr/bin/python3 -B checks/yyl_gemini_controls_probe.py --kind teardown --folder /tmp/yyl-gemini-controls-20261211/new-teardown-run
```

## 测试与 Chrome

系统 Python 全量命令（补充已安装 Node 的 PATH，不改系统安装）：

```sh
PATH=/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH TMPDIR=/tmp /usr/bin/python3 -B -m unittest discover -s tests -v
```

最终全量结果：**579 项通过，0 failures、0 errors、0 skips，耗时 277.359 秒，退出码 0**，日志 `/tmp/yyl-gemini-controls-20261211/final-unittest.log`，包含新增的历史作品读取回归。定向 `test_yyl_verbatim_parity.py` 已 43/43 通过；覆盖四模型×三速度、Codex 别名、实际 CLI 参数、Gemini 两种输入、零预留与去重、心跳、REST 审批、称呼归一化及原文不变性。

真实无头 Chrome 的 HTTP/页面验收使用显式合成模型响应，与上述真实 Gemini 冒烟分开记录：

- `checks/yyl_gemini_controls_server.py`：最终隔离端口 `18845`、`browser-final/browser.sqlite`。
- `checks/yyl_gemini_controls_browser.mjs http://127.0.0.1:18845 /tmp/yyl-gemini-controls-20261211/browser-final`：通过 12 个模型/速度组合、作品保存、三页签同步、刷新记忆、第 ①②④ 步请求透传、载入旧报告与下载副本归一化、第 ④ 步 `@我`、历史署名刷新归一化、全部同步按钮缺席。
- `browser-final/browser-report.json` 与 20 张截图：1440/390 × 浅/深主题；0 CSP 违规、0 JS 异常、0 内联 style、0 横向溢出。已目视核对首轮桌面浅色与手机深色主标题控件。
- `checks/yyl_step1_v5_browser.mjs http://127.0.0.1:18844 /tmp/yyl-gemini-controls-20261211/v5`：v5 分享口令、四阶段、Whisper/Codex 心跳、原生报告、失败后字幕补充入口全部通过。该浏览器场景的外部服务是显式合成样本，原有 v5 真源证据见上一轮报告。
- `checks/dashboard14_browser.mjs http://127.0.0.1:18843 --reader-only /tmp/yyl-gemini-controls-20261211/reader-dashboard.png`：10 组检查通过，包括历史路由、独立榜单与排序、19 个核心页面。服务使用正式库以 SQLite `mode=ro` 备份出的临时副本，并添加明确标识的隔离样本；检查仅执行只读页面操作。日志 `reader-final.log`，结构化证据 `reader-report.json`。

## 文件边界与交付限制

- `web/index.html`、所有现有 benchmarks 文件前后 SHA-256 相同，没有新增 benchmarks 文件；原始 Skill 文件未修改，测试同时验证全套相关 Markdown 字节不变。
- **正式 SQLite 的最终 SHA-256 与起始值不同**，如实记录于 `protected-final.json`，没有报告为字节不变。只读对照 03:04 的隔离快照，正式库已有作品 `3825f07cb2144ef6a161413c5b6e58c4` 在 03:10:40 出现两次 `update_project` 审计：revision 56→58、current_step 2→1，并保存第 ② 步 Gemini/deep 表单选项；正式库没有新增验收作品或素材，隔离采集样本只在临时副本。请求来源未归因，没有回滚这一已有作品变更；完整比对为 `production-readonly-diff.json`、`production-existing-project-diff.json`。本轮验收脚本均显式隔离数据库/端口并拒绝 18746。
- 正式服务 `18746` 未访问、未停止、未重启。未创建业务 Agent 研发派单，未启用本机业务模型中继。
- 新增验收脚本为 `checks/yyl_gemini_controls_{server,probe}.py`、`checks/yyl_gemini_controls_browser.mjs`；关联测试更新了已删除同步入口及归一化下载契约。原有 v5 的 8 个工作树文件一并提交。
- 未实付验证 Gemini/OpenAI/Kimi/DeepSeek 的 API 兜底；其路由、审批与账本契约通过模拟传输验证。本机真实 Gemini 已通过两条完整链路。
- 发布与正式服务重载尚未执行；如需上线，沿用项目的人工部署审批。没有其他已知功能阻塞。

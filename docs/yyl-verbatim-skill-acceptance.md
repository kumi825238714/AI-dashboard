# 五步工坊原生 Skill 文档展示验收

日期：2026-12-11。执行人：Codex。分支：`yyl-verbatim-skill`。

## 交付范围

仅修改任务白名单中的五个 `intelligence/yyl_*.py`、`web/agents1516.js`、`web/agents1516.css`，新增专项单测、Chrome 检查脚本和本报告。没有修改 `service.py`、`web/index.html`、`web/app.js`、`web/style.css`、数据库 schema 或其他业务模块。

正式数据库以 SQLite `mode=ro` 连接执行 `backup()`，得到 `/tmp/yyl-verbatim-skill-20261211/acceptance.sqlite`；之后所有测试写入仅发生在临时数据库。没有访问或操作 18746 端口，没有提交 `benchmarks/`。

## 实现

### ① 原版拆解

- 优先读取 `~/.agents/skills/yyl-benchmark-breakdown`，其次 `~/.gemini/config/skills/yyl-benchmark-breakdown`。模型收到五份原文：`SKILL.md`、拆解框架、视觉框架、输出模板、取数手册。
- 原生 URL 路径调用安装的 `scripts/prepare-assets.sh`，`WHISPER_MODEL` 默认 medium；摄入 manifest、metadata、video_stats、audio 和所有 sheet 接触表。失败后继续本地 API、经费用授权的 TikHub、Jina、库内快照、`needs_paste`。
- TikHub 仅从环境读取密钥，密钥只进请求头。非小红书端点通过官方 OpenAPI GET 合约解析，也支持 `YYL_TIKHUB_<PLATFORM>_ENDPOINT`（可含 `{url}`、`{id}`）。沿用 `approved` / `budget_cap_usd` 和成本账本，预留上限、幂等，不猜测实际费用。
- 本地原片采用 `scene>0.3,showinfo`、前 3 秒 fps=1、全片 fps=1/3、6×6 接触表。无 medium 缓存时回退 base；注入 transcriber 的旧测试兼容旧证据接口。
- Codex 原生 Markdown 使用独立的无工具 CLI 文档输出通道，避免旧共享视觉 runner 强制 JSON。全文原样保存，末尾转写以原始 audio 文本为准。结构化字段只用于改编传递、参考池同步。
- `benchmark_archives` 扫描配置目录或本工作区 `benchmarks/**/*.md`，拒绝符号链接、路径穿越和超大文件，不搜索工作区父目录。载入报告、下载文件、复制及源码视图逐字一致。
- HTML 转义 Markdown 渲染支持 h1–h4、嵌套有序/无序列表、粗体、斜体、行内代码、代码围栏、引用、分隔线及六列表格。手机保留表格，表格自身横向滚动，文档没有横向溢出。

### ② 原版导演文档

- 模型读取七份真实文档，包含所选档位及其原版标杆示例。
- 完整保留导演判断、段落外壳、参数、参考素材、提示词和段尾状态。支持即梦、Dreamina、LibTV、TT AI 的引用语法。
- 删除强行注入椅背/桌面纸卡场景的逻辑。原生输出即使自检不通过，也保存原文并标记 `needs_review`，不偷偷换成规则稿。
- 真实调用 `prompt_builder.py --validate`，stdout/stderr 原文随结果返回。整份、完整段落、仅提示词分别复制。

### ③ 原生工程文件

- 返回 `execution_strength_line`，以及 article、script、outline、notes、Root、Composition、Chapter、narrations、timing 等全文。
- 真实 theme.json 与 tokens.css 进入工程；复制未改动的内置 TSX 模板及 Root 示例，增加 charity-doodle-poster，Chapter 对该布局引用原生 CharityDoodlePoster。
- 文件查看器可切换及复制原生文件，静帧、MP4、完整 ZIP 可下载；notes 列明 fps、分辨率、总帧数、估计时长、逐张静帧和输出路径。

### ④ 原版封面

- 使用安装 Skill 的 `src/render.py` 组装逻辑和三份原模板，没有额外覆盖模板 CSS。
- 恢复比例独立 FOCUS：16×9/4×3 为 `50% 30%`，3×4 为 `50% 50%`；支持统一或逐比例覆盖，以及 terminal/github 组件。
- 删除自动高亮标题前四字。新增品牌文档驱动 brief 草拟；离线草稿按主题关键词选强调词。表单与原生 JSON 可分别重渲。
- 三张 PNG 尺寸为 2560×1440、2880×2160、2160×2880。`brief.json` 展示内容与落盘文件一致，返回品牌第 9 节六项清单及设计取舍。

### ⑤ 收口和进度

- 原 Markdown、导演全文、工程和封面保留在五目录 ZIP，继承现有剪映草稿和 SRT 导出。
- 前端优先 `ProgressUI.run({title,target,task})`，保存准备与执行阶段使用进度 span；独立工作区回退为原生 `<progress>` 卡片，操作开始滚动到可见位置。
- 后端防御式导入 `operation_progress`，按 `declare(kind,title,stages)` / `advance(stage_key,pct,detail)` 接入，不依赖该模块存在。

## 接口与存储

新增现有 `POST /api/yyl-studio` action：

| action | 主要输入 | 输出 |
|---|---|---|
| `load_benchmark_archive` | project_id、revision、archive_relpath | project.step1 原文、markdown_url、改编字段 |
| `draft_step4_brief` | project_id、标题、provider、已有表单 | project.step4_brief 与 inputs[4] |

原有 Step 4 action 接受 `brief_json`、focus 和 component。snapshot 增加 `benchmark_archives`；其他新增输出字段包括 `contact_sheet_urls`、`director_notes`、`skill_validator_output`、`native_files`、`brief_json`、`brand_checklist`。沿用项目 JSON body 和现有任务/成本账本，没有迁移。

## 真实运行证据

所有产物在 `/tmp/yyl-verbatim-skill-20261211/`。

| 检查 | 证据与结果 |
|---|---|
| 真实报告 | 16,279 bytes；SHA-256 `121123fc3bd7ba04e24e0a682a739f9144c2b356bd6254a2bfedb20a553a3371` |
| 原文一致 | 载入值、媒体下载、剪贴板、源码视图与原文件逐字相等；1 个 h1、5 个 h2、8 行 × 6 列正文表格、嵌套列表、两段引用提示词和完整转写 |
| 五步 Chrome | `browser-report.json`；1440/390 × light/dark，五步实走，生成真实静帧、MP4、三张 PNG、应用编辑 JSON、下载 ZIP |
| 页面安全与布局 | 0 CSP 违规、0 工作区内联 style、0 JS 异常、0 文档横向溢出；观察到真实请求中的可见进度条，截图 `progress-inflight.png` |
| 真实 Codex | `native-model-result.json`、`native-model-prompts.md`、`native-model-run.log`；provider=codex，model=gpt-6.2-astra，1 段，原生 validator pass=true，issues=[] |
| 原版导演网页核验 | 将上述真实调用产物保存到隔离项目，另做四视口渲染与源码逐字核验；报告标志 `real_codex_document=true` |
| 既有全站读验收 | `dashboard-reader-report.json` / `.log`；10 组、70 条历史路由全部通过 |
| 专项与既有工坊测试 | `yyl-final-tests.log`：57 项通过，0 failures/errors/skips |
| 最终全量测试 | `full-tests-final.log`：561 项全部通过，0 failures/errors/skips；末次专项 `verbatim-final.log` 17 项通过 |

重现命令（本机 Node 不在默认 PATH，须补齐 PATH；Python 固定系统版本）：

```sh
export PATH=/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/usr/bin:/bin:/Users/kumi/.local/bin:/opt/homebrew/bin
TMPDIR=/tmp /usr/bin/python3 -B -m unittest discover -s tests -v
node --check web/agents1516.js
node --check checks/yyl_verbatim_skill_browser.mjs
git diff --check
node checks/yyl_verbatim_skill_browser.mjs http://127.0.0.1:52115 /tmp/yyl-verbatim-skill-20261211 17d23eca41064c55b15b0589a2c672ae
node checks/dashboard14_browser.mjs http://127.0.0.1:52115 --reader-only
```

52115 为此次临时服务端口，结束后关闭；复跑应从 `origin.txt` 读取新端口。`serve.py` 与真实调用脚本 `verify_native.py` 保留在临时证据目录，需从本工作区以 `PYTHONPATH=.` 启动。最后一个浏览器参数可省；提供时表示额外验证已保存的真实 Codex 项目。

## 证据边界与已知问题

1. 没有实际消耗 TikHub 付费调用；端点解析、审批、预留和幂等用注入 HTTP 返回验证。未对抖音/小红书实时 URL 的全部登录、反爬场景做成功率承诺。
2. 真实本地视频抽帧用无声测试 MP4 验证；没有在此次验收下载 Whisper medium。已有 transcriber 注入测试验证完整音轨传递，真实 sample 则来自用户已完成的 medium 转写报告。
3. 网页 MP4 预演仍为现有 Chrome 静帧 + FFmpeg 动效路径，`renderer=chrome-ffmpeg`；它不等同于 Remotion TSX 原生逐帧渲染。原生工程、主题和模板已交付，当前环境没有 npm，未执行工程 npm install / lint / Remotion CLI 渲染。特别是 charity 模板的 SVG line-boil，应在原生工程内验收。
4. 品牌六项清单明确为“待人工目视核验”，没有假称自动通过。浏览器覆盖无真人照片的三比例排版，旧测试覆盖本机抠图/原图降级。原模板的可选组件在 4×3/3×4 位置可能靠上并遮字；保留其原始 CSS，建议省略组件或在 brief 设计时复核，不通过追加覆盖样式掩盖。
5. 真实 Codex 首次返回使用加粗字段和无冒号标题，原生校验未通过；现已增加明确外壳格式要求，并保留此类原文为 needs_review，第二次真实调用通过。两次真实请求可在隔离任务账本追溯，没有虚构模型运行。
6. 没有发布、部署、操作正式库或合入 main。最终由协调器审阅提交并与进度条分支合并；正式部署按项目人工审批规范执行。

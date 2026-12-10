# YYL 原生 Skill × 全站统一进度联合验收

日期：2026-12-11（Asia/Shanghai）；执行人：Codex。

在当前工作区 `main` 合并 `yyl-verbatim-skill`，父提交分别为 `353d589a32ff463c858e740beb9814d2a8f63e95` 和 `48ac7bd0b216c6b48f94036a9aa2d4e7cd331ae0`。本报告随合并提交交付；没有发布或重启正式服务。

## 合并与联调

- `intelligence/operation_progress.py` 兼容 `advance("stage_key", pct, detail)`；字符串首参在未显式指定 `stage_key` 时转换为阶段键。回归覆盖区间偏移、未知键、计数及单调进度。
- 五个 `intelligence/yyl_*.py` 统一使用同一进度模块，移除重复声明和吞掉遥测异常的旧兼容包装。保留原生 Skill 文档、模型输出、校验、模板及工程文件；静帧、动态片段与三比例封面继续逐项报告实际完成计数。
- 为 `load_benchmark_archive`、`draft_step4_brief` 增加四个真实业务阶段；`web/app.js` 增加对应操作标题。新增 HTTP 回归以真实 `X-Progress-Id` / `X-Progress-Span` 请求核验这两个 action。
- `web/agents1516.js` 保留 GFM 渲染、原版源码切换、存档载入/下载、导演判断、完整段落及原生 validator 输出、Execution Strength、原生文件标签页、brief 编辑及六项品牌清单。使用统一 `ProgressUI`，保留初次加载、结构分析和优先池的接入；长文阅读后启动操作会滚动到进度槽。
- `web/agents1516.css` 保留原生文档样式，移除重复进度卡样式；将 `web/reference_search.js` 遗留的指纹内联样式移到 `web/reference_search.css`，并扩大全站静态门禁。
- `checks/yyl_verbatim_skill_browser.mjs` 增加隔离样本路径参数和实际网络请求/DOM 进度观察，核验 7 次动作的进度头、区间、阶段、单调值和最终成功状态。两个测试文件与历史原生 Skill 验收报告一并合入。

接口继续使用 `POST /api/yyl-studio`、`GET /api/progress/<op_id>` 及既有进度请求头。新增 action 与输出字段沿用被合分支契约；项目仍保存到现有 JSON body，没有新建表或数据库迁移。

## 最终结果

证据目录：`/tmp/yyl-progress-joint-20261211/`。

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 全量 Python 单元/集成测试 | **571 项 OK，0 failures / errors / skipped；275.985 秒** | `all-tests-final.log` |
| 合并专项最终复核 | **27 项 OK；4.913 秒** | `targeted-tests-final.log` |
| 真实 Chrome 全站只读验收 | **10 组、70 路由全部通过** | `dashboard-reader-report.json`、`dashboard-reader.log` |
| 真实 Chrome 统一进度专项 | **12 条链路通过，48 张截图**；重绘恢复、计时、失败回执通过 | `unified-clean/unified-browser.json`、`unified-clean.log` |
| 真实 Chrome 原生 Skill 五步 | **5 步通过，7 次动作进度通过，29 张截图** | `verbatim/browser-report.json`、`verbatim.log` |
| 全仓库 JS / MJS 语法 | **36 个文件全部通过** | `syntax.json` |
| 空白与全站静态门禁 | `git diff --check`、暂存区检查通过；禁用等待文案、`toast("正在`、HTML 内联 style 均为 0 | `syntax.json`、统一进度测试 |

原生 Skill 浏览器验收覆盖 1440px / 390px × 浅色 / 深色：0 页面横向溢出、0 CSP 违规、0 工作区内联样式、0 JS 异常。真实报告 `2026-12-10-手把手带你做宠物AI搞笑视频-看完交作业.md` 为 16,279 bytes；载入值、下载、复制、源码视图均逐字一致，表格为 8 行 × 6 列，保留完整转写。原生导演校验输出、`.md/.tsx` 文件全文、三比例 PNG、brief JSON 编辑应用及最终 ZIP 均实走。

实际进度：静帧 `1/2 → 2/2`，动态片段 `1/2 → 2/2`，封面 `1/3 → 2/3 → 3/3`。报告载入观测 `6 → 22 → 28 → 49 → 75 → 96 → 100`；brief 草拟 `6 → 22 → 28 → 62 → 87 → 96 → 100`。对应后端均为四阶段且最终 `success`。

初次原生浏览器验收发现长文滚动后进度不在视野内，已修复并完成整条重跑。统一进度复跑曾复用已被上一轮采集改变的测试库，导致声音核验样本不匹配；最终使用全新副本独立重跑全部 12 条链路通过。中间日志保留为 `verbatim-before-scroll-fix.log`、`unified-final.log`，未覆盖最终通过证据。

## 隔离与保护

正式库只通过文件读取复制到 `/tmp`，没有对正式库建立可写验收连接。临时库分别为根目录 `test.sqlite`（18784）与 `unified-service/test.sqlite`（18785）；真实 `benchmarks/` 样本复制到临时目录后使用。两个临时服务均已关闭，端口无监听。

正式数据库、原有 `benchmarks/` 全部文件、原有 PPTX、`web/index.html` 的前后哈希全部相同。正式数据库 SHA-256 为 `d213e1216a9055effc87391a1ba850154ad0f4a392824b2f4cd957d28fc9b46d`，最终 WAL 为 0 bytes；正式 18746 服务仍为原 PID **32401**。证据见 `source-hash-before.json`、`source-hash-after.json`、`isolation-final.json`。未暂存或修改两个原有未跟踪项。

## 复现命令与边界

```sh
export PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/kumi/.local/bin:/opt/homebrew/bin:$PATH"
TMPDIR=/tmp /usr/bin/python3 -B -m unittest discover -s tests -v
TMPDIR=/tmp /usr/bin/python3 -B -m unittest tests.test_unified_progress tests.test_yyl_verbatim_parity -v
# 每次从正式库只读文件复制建立新的 /tmp 隔离库，勿复用已写过的验收库。
TMPDIR=/tmp /usr/bin/python3 -B checks/unified_progress_server.py --folder /tmp/yyl-progress-joint-20261211 --port 18784
node checks/dashboard14_browser.mjs http://127.0.0.1:18784 --reader-only
YYL_BENCHMARK_SAMPLE="/tmp/yyl-progress-joint-20261211/benchmarks/douyin-谷导鼓捣AI/2026-12-10-手把手带你做宠物AI搞笑视频-看完交作业.md" node checks/yyl_verbatim_skill_browser.mjs http://127.0.0.1:18784 /tmp/yyl-progress-joint-20261211/verbatim
# 在另一终端启动第二份全新的隔离库，随后运行统一进度专项。
TMPDIR=/tmp /usr/bin/python3 -B checks/unified_progress_server.py --folder /tmp/yyl-progress-joint-20261211/unified-service --port 18785
node checks/unified_progress_browser.mjs http://127.0.0.1:18785 /tmp/yyl-progress-joint-20261211/unified-clean /tmp/yyl-progress-joint-20261211/reference-video.mp4
git diff --check
git diff --cached --check
```

本次不调用付费模型、TikHub/DataX 或发布服务，不启用业务模型中继。浏览器与媒体使用真实本机 Chrome、FFmpeg 和中文 TTS；网络响应、声音分类及部分模型传输采用明确标注的隔离夹具，阶段间 0.55 秒验收延迟用于捕获快速节点。没有新增真实在线模型推理验收；原生文档保持、原生 validator 和模板/文件展示已验证。

合并范围无未解决阻塞。既有边界继续保留：网页 MP4 为 Chrome/FFmpeg 预演，原生 Remotion 工程未在此执行 npm 安装或 CLI 渲染；品牌六项仍待人工目视核验；剪映客户端兼容性及外部平台实时采集不属于此次联合验收。下一步由总控按既有授权安排正式服务热重启。

# 资讯源与手动队列修复交付证据 · 2026-12-10

执行人：Codex。本次修复四个官方资讯源、通用任务队列启动模式和视频标题显示回退。

## 修改与契约

- 云南人社厅改用 `https://hrss.yn.gov.cn/xwzx/rsdt/`，解析 `/xwzx/[a-z]+/YYYYMM/tYYYYMMDD_ID.html`；相对链接转完整链接，读取真实 DOM 的标题属性和日期，避免将时间拼进标题。
- 昆明市政府改用 `https://www.km.gov.cn/`，只接受 `/c/YYYY-MM-DD/ID.shtml` 动态文章；同 URL 选取信息更完整的标题，没有独立日期时使用路径日期。
- HTTP 仅对白名单精确主机 `www.moe.gov.cn` 放行，并仅接受标准端口；支持教育部 HTTPS 转 HTTP、动态文章、摘要、链接导入、手动库和热点参考框。其他 HTTP 主机、伪装子域、凭据 URL 和非标准端口仍被拒绝，保留逐跳公网地址校验及挑战立即停止规则。
- 官方订阅源通过 `fetch_feed` 使用 `webintel.MAX_BYTES` 的 8 MiB 上限；单篇摘要及用户链接导入通过 `fetch_public` 保持 2 MiB，上限同时检查声明长度与实际流式读取长度。
- `serve --no-schedule` 跳过 `jobs.tick`，仍调用 `jobs.run_one` 消费已就绪或已审批任务；默认启动与 `--no-worker` 语义保持不变，参考视频调度继续沿用独立规则。
- 视频缺少独立标题时，在展示层使用 `description` 或 `text` 的去空白首行，最多 80 字符；手动库复用同一展示结果，底层 `raw_content.body`、原始证据和 SHA-256 不改写。

没有新增 API 路由或数据库表结构迁移。现有资讯采集、摘要、导入及手动参考接口兼容；原有九源和 `public_ai` 集合保持既有契约。

## 真实网络核验

逐一调用 `webintel.collect(..., news_safety.fetch_feed)`，仅获取公开响应并写入 `/tmp` 证据文件，不连接正式数据库。17 个源均取得真实记录，共 315 条；16 个为 `success`，Kimi 为 `partial`，不将部分成功伪报为全部成功。

| 来源 key | 状态 | 有效条数 |
| --- | --- | ---: |
| deepseek_news | success | 18 |
| minimax_research | success | 22 |
| kimi_research | partial | 7 |
| yunnan_gov | success | 1 |
| kunming_gov | success | 7 |
| yunnan_gov_news | success | 20 |
| yunnan_hrss | success | 20 |
| yunnan_drc | success | 30 |
| kunming_city | success | 30 |
| gov_cn_policy | success | 30 |
| moe_cn_news | success | 20 |
| openai | success | 30 |
| google_ai | success | 20 |
| github_codex | success | 10 |
| github_qwen_code | success | 10 |
| qbitai_rss | success | 10 |
| ithome_rss | success | 30 |

四个故障源均为 `success`，没有再出现 404、教育部协议拒绝或 Codex 2 MiB 超限。Codex 本次原始 JSON 按 UTF-8 计为 3,328,328 字节；教育部真实 HTTP 文章另外通过 `fetch_public` 成功读取，并提取 600 字正文。

Kimi 的 10 条链接未通过既有严格文章校验，另有 3 条在既有采集范围外，保留 7 条有效结果并如实标为 `partial`。云南科技厅和昆明教体局继续保留原有范围过滤，未为提高条数放宽原有公开导出契约。

网络及响应证据：`/tmp/collection-queue-fix-20261210/all-17-source-probes.json`、`network.log`、各来源的 `*-response.json`、`moe-excerpt-probe.json`。人社厅最终解析器还重放同一次抓取的真实 HTML，确认标题不混入日期，没有重复请求或挑战重试。

## 测试与实际进程验收

- 专项测试 48 项通过，日志：`/tmp/collection-queue-fix-20261210/targeted-tests.log`。
- 全量测试 439 项通过，耗时 91.453 秒，0 失败，日志：`/tmp/collection-queue-fix-20261210/full-tests.log`。
- 唯一修改的 JS 文件 `web/news_workspace.js` 通过 `node --check`；`git diff --check` 通过。
- 新增测试覆盖三站真实路径和 DOM、教育部精确 HTTP 白名单及重定向、403/429/CAPTCHA 不重试、超过 2 MiB 的 GitHub 响应、正文与导入独立上限、资讯到两处参考库、队列启动模式及审批边界、标题回退和原始证据不变。

全量命令：

```sh
PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH" INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg TMPDIR=/tmp python3 -B -m unittest discover -s tests -q
```

额外在端口 18762 启动真实服务，数据库为 `/tmp/collection-queue-fix-20261210/queue.sqlite`：

```sh
python3 -B app.py --db /tmp/collection-queue-fix-20261210/queue.sqlite serve --port 18762 --no-schedule --reference-worker
```

通过实际 HTTP 接口创建 `classify`、`score`，二者自动从 `queued` 完成到 `success`；预置未审批抖音付费任务仍为 `approval`，`datax_calls=0`，`schedules=0`，总任务数仍为 3。证据为 `/tmp/collection-queue-fix-20261210/queue-process-acceptance.json`；验收进程和专用终端已关闭。

## 修改文件

- 后端：`app.py`、`intelligence/articles.py`、`government_feeds.py`、`hotspot_video.py`、`jobs.py`、`news_safety.py`、`reference_boxes.py`、`webintel.py`。
- 前端：`web/news_workspace.js`，链接导入表单兼容教育部 HTTP 例外。
- 测试：`tests/test_local_workbench.py`、`tests/test_news_workspace.py`、`tests/test_video_title_fallback.py`。
- 文档：`README.md`、本报告、原资讯升级报告的后续修复索引。

## 正式环境与剩余事项

所有测试写入和实际队列验收均使用 `/tmp` 隔离 SQLite，本次未向正式数据库写入测试数据。18746 服务保持原进程 PID 32513、原启动参数 `--no-worker --reference-worker`，未停止或重启。

提交后由总控统一将正式服务改为 `--no-schedule --reference-worker` 并执行正式实采；本次没有代为执行生产重启。Kimi 的部分链接校验限制如上，其余无已知阻塞。

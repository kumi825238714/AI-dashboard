# 行业与官方资讯工作台交付证据 · 2026-12-10

执行人：Codex。范围：`#news` / `#industries` 资讯采集、分类、阅读与归集。

后续修复见 [资讯源与手动队列修复交付证据](collection-queue-fix-20261210.md)：人社厅和昆明市政府入口、教育部 HTTP 白名单、官方订阅 8 MiB 上限已修复并真实核验；下文保留初次交付时的历史观察。

## 已实现

- 五大来源分类、六类教培业务场景、确定性口播切入建议；历史资讯读取时同步增强，保留原来的 `categories` 及来源证据。
- `#news` 桌面双栏阅读面板，390px 移动端自动改为单列；标题页内展开，独立官网外链，按需正文前 600 字缓存。
- 单源 / 当前分类免费同步采集，复用 `jobs.run_free`，原地加载、更新列表、提示获取与新增数量，不导航至任务页。
- Google News / Bing News RSS 实时检索、六个预设词、百度资讯浏览器直达、公开 HTTPS 链接入库。
- 资讯列表和详情通过 `ReferenceShelves.button` 一键保存至手动库及 `hotspot` 参考框，保存后显示绿色徽章。
- `#industries` 联动五类来源和六类业务场景统计、清单、阅读与保存。

## 接口与存储

`GET /api/web-intelligence` 保留 `sources`、`items`，新增 `source_details`、`groups`、`categories_summary`、`search_presets`、`source_aliases`。

新增编辑者及管理员可用的 POST 接口：

| 路由 | 输入 | 行为 |
| --- | --- | --- |
| `/api/web-intelligence/collect` | `{source}` 或 `{group}` | 同步免费采集，逐源返回状态、获取及新增条数 |
| `/api/web-intelligence/search` | `{query, engines?}` | Google / Bing News，默认两者 |
| `/api/web-intelligence/import-url` | `{url}` | 限公开 HTTPS 页面，提取标题与摘要并留存证据 |
| `/api/web-intelligence/excerpt` | `{content_id}` | 仅接受已入库资讯 ID，不接受调用者提供 URL，读取该条自身原始 URL |

无数据库表结构迁移。使用既有 `tasks`、`source_evidence`、`raw_content`、`metric_snapshot`；摘要位于快照 `analysis.excerpt`，新快照保留同 URL 的缓存。手动库和参考框复用既有 `manual_library.py` / `reference_boxes.py` 的文章支持，HTTP 专项测试验证原文链接、手动库与热点参考均保存成功。

原有九个来源的 key、URL、publisher_id、source_type 和 `public_ai=True` 集合未改动。实际项目已有键为 `minimax_research`、`kimi_research`；请求中的 `minimax_news`、`kimi_tech` 作为同步接口别名映射至它们，避免重复源或改变公开导出集合。新增八个静态来源不带 `public_ai=True`。

## 安全与真实性

- CAPTCHA、人机验证、安全验证码、百度验证域名或 HTTP 401/403/429 立即停止该源请求并返回 `blocked`，不自动重试，不制造补齐数据。
- HTTPS、12 秒读取期限、2 MiB 响应上限、最多四跳；每跳重新校验目标，拒绝本机、内网和保留地址。未知新闻域名通过已校验公网 IP 固定 TLS 连接，防止 DNS 重绑定。
- 本机系统代理使用 `198.18.0.0/15` 合成 DNS，读取器在该环境通过 HTTPS DNS 核验真实公网地址；固定登记的一手源沿用配置的域名代理路由，用户粘贴的未知域名仍使用公网 IP 固定连接。
- 原始 XML / HTML 与 SHA-256 使用项目既有证据格式保存。中国政府网实际以 `ZUIXINZHENGCE.json` 提供列表，证据同时保存栏目 HTML 与该公开 JSON；过滤页脚网站目录链接。
- 不调用业务模型、付费 API 或业务 Agent，不启用业务中继。

## 实际运行证据与外部限制

所有写入验收使用 `/tmp/news-gov-upgrade-20261210/acceptance.sqlite`，从正式库只读备份。正式库未写测试记录，正式服务 `18746` 未重启；本次验收服务为 `18761 --no-worker`。

| 来源 / 功能 | 本次观察 |
| --- | --- |
| 云南省政府云南要闻 | 20 条成功，浏览器单源同步刷新成功、留在 `#news` |
| 云南省发改委 | 30 条成功；优先发改新闻及 AI / 教育 / 数字化相关内容 |
| 中国政府网最新政策 | 公开 JSON 解析后 30 条成功 |
| 量子位 / IT之家 | RSS 分别取得 10 / 30 条 |
| Google News / Bing News | 浏览器真实检索分别取得 30 / 11 条 |
| 昆明教体局历史资讯正文 | 真实读取并缓存成功，独立官网链接有效保留 |
| 省人社厅 `https://hrss.yn.gov.cn/ywdt.html` | HTTP 404，未取得可验证栏目结构；解析器有隔离 HTML 契约测试，现场可用性未验证 |
| 昆明市政府 `https://www.km.gov.cn/xwzx/kmyw/` | HTTP 404，现场可用性未验证 |
| 教育部指定 HTTPS 栏目 | 重定向至 HTTP，被 HTTPS 规则拒绝；现场可用性未验证 |

对后三个来源保留用户指定入口与真实失败反馈，未尝试绕过访问限制或伪造新闻。下一步由总控统一重启 `18746` 后按需实采；可核对上述官网是否迁移到新的 HTTPS 栏目地址，再单独更新配置。

## 验证

```sh
PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH" INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg TMPDIR=/tmp python3 -B -m unittest discover -s tests -q
```

最终结果：426 项，0 失败，85.259 秒。专项 `tests/test_news_workspace.py` 含 15 项测试，覆盖六个新官网结构、实际省政府与国务院 JSON 结构、日期与相对链接、源集合契约、搜索与溯源、403/429/验证码不重试、HTTPS / 私网防护、正文与缓存、历史增强、同步采集和真实手动库 HTTP 路由。

```sh
node checks/dashboard14_browser.mjs http://127.0.0.1:18761 --reader-only
node checks/news_workspace_browser.mjs http://127.0.0.1:18761 /tmp/news-gov-upgrade-20261210
node checks/news_workspace_browser.mjs http://127.0.0.1:18761 /tmp/news-gov-upgrade-20261210 --screens-only
git diff --check
```

所有修改或新增 JS / MJS 通过 `node --check`：`web/app.js`、`web/dashboard14.js`、`web/reference_shelves.js`、`web/news_workspace.js`、`checks/news_workspace_browser.mjs`。

Chrome 专项验证五类切换、页内标题阅读、原地同步采集、归集到两个目标、正文读取、分类联动、真实搜索、百度链接和未处理 JS 异常；1440px / 390px 浅深双色页面与阅读详情共 16 张截图，宽度均与 viewport 相等，无横向溢出。

全站 `dashboard14_browser.mjs --reader-only` 退出码 0，覆盖历史路由入口、action、直达刷新、顶部子标签、原有 20 个页面及各平台排序；源码基线对比确认原有 9 个源契约完整保留，新增 8 个静态来源。验收结束已关闭隔离 `18761` 服务，正式 `18746` PID 27418 保持原运行状态；只读复核正式库仍为 121 条 webintel 资讯。

证据目录：`/tmp/news-gov-upgrade-20261210/`。

- `full-tests.log`：最终全量测试输出。
- `reader-browser.log`：全站只读浏览器检查输出。
- `news-browser-report.json`、`news-browser.log`：资讯专项 Chrome 结果。
- `reader-screenshots.json`：实际主题按钮切换后的布局宽度与截图记录。
- `news-{1440,390}-{light,dark}.png`、`industries-{1440,390}-{light,dark}.png`：页面截图。
- `news-reader-{1440,390}-{light,dark}.png`、`industries-reader-{1440,390}-{light,dark}.png`：阅读面板截图。
- `gov-proxy-probes.json`、`real-source-probes.json`、官网 HTML / JSON：初次探测记录和真实原始响应；初次中国政府网页脚误解析已修复，以最终隔离库和专项测试为准。

## 修改文件

- 后端：`intelligence/articles.py`、`government_feeds.py`、`jobs.py`、`service.py`、`webintel.py`、新增 `news_safety.py`、`news_workspace.py`。
- 前端：`web/app.js`、`dashboard14.js`、`index.html`、`reference_shelves.js`、新增 `news_workspace.js`、`news_workspace.css`。
- 验证：`checks/dashboard14_navigation.json`、新增 `checks/news_workspace_browser.mjs`、`tests/test_news_workspace.py`、本交付记录。

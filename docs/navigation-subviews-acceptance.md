# 侧栏精简与页内子视图验收

2026-12-10，执行人：Codex。本次仅调整工作台导航与验收测试，没有 API、数据库结构或业务执行器变更。

## 交付内容

- `web/dashboard14.js`：将旧菜单重构为置顶总览、01–06 业务分组及折叠后台，共 20 个侧栏入口；页面路由与侧栏归属分别解析，保留全部 69 个历史 hash 的渲染目标。
- `web/index.html`、`web/dashboard14.css`：在内容区域顶部设置独立子视图导航；异步业务渲染不覆盖导航，390px 下自动换行，沿用深浅色变量。
- `checks/dashboard14_navigation.json`：独立列出分组顺序及 69 个路由的预期侧栏归属、页面标题和当前子标签。
- `tests/test_dashboard14_ui.py`、`tests/test_operations.py`：核对唯一选中项、分组自动展开、后台默认收起、页面标题、历史 hash/action 导航、主题和移动布局。
- `checks/dashboard14_browser.mjs`：保留原有业务检查，增加全部历史入口、action 跳转、直达刷新、390px 子标签和抽屉验证。

`#home`、`#all`、`#education`、`#ai_all` 等旧地址均保留原 hash；`#frameAnalysis` 与 `#scriptAnalysis` 仍使用原报告维度过滤，进入时显示对应的当前子标签。`#review`、`#videoMetrics`、`#videoGeneration` 保持原功能页面并选中新的归属菜单。未改写业务数据。

## 测试与本机证据

```sh
PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH" INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg TMPDIR=/tmp python3 -B -m unittest discover -s tests -q
PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH" node --check web/dashboard14.js
PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH" node --check checks/dashboard14_browser.mjs
PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH" node checks/dashboard14_browser.mjs http://127.0.0.1:18746 --reader-only /tmp/sidebar-nav-20261210/overview.png
git diff --check
```

最终全量单元测试：392 项，77.084 秒，0 失败、0 跳过，退出 0；原始输出见本机 `/tmp/sidebar-nav-20261210/unittest.log`。修改的 JS/MJS 语法检查及 `git diff --check` 均退出 0。

只读浏览器验收退出 0：10 组检查通过，69 个历史路由逐个通过入口、action、直达刷新验证；保留参考货架、报告维度、原视频来源、指标、游客权限、三个热点分类、各平台前 20 和五种排序等业务断言。独立比对改动前代码，69 个历史路由均保留相同渲染目标。

原始输出与实际截图仅保存在本机临时证据目录，不写入正式数据库：

| 证据 | 路径 |
| --- | --- |
| 全量测试输出 | `/tmp/sidebar-nav-20261210/unittest.log` |
| 浏览器完整输出 | `/tmp/sidebar-nav-20261210/browser.log` |
| 浏览器结构化结果 | `/tmp/sidebar-nav-20261210/browser-report.json` |
| 1536px 总览 | `/tmp/sidebar-nav-20261210/overview.png` |
| 390px 趋势子标签 | `/tmp/sidebar-nav-20261210/overview.png.mobile.png` |
| 热点分类 | `/tmp/sidebar-nav-20261210/overview.png.hotspots.png` |
| Orca 实时总览 | `/tmp/sidebar-nav-20261210/orca-overview.png` |
| Orca 390px 深色模式 | `/tmp/sidebar-nav-20261210/orca-mobile-dark.png` |
| Orca 390px 展开抽屉 | `/tmp/sidebar-nav-20261210/orca-mobile-drawer.png` |
| Orca 四维参考池归属与子标签 | `/tmp/sidebar-nav-20261210/orca-reference-shelves-dark.png` |
| 18746 静态文件哈希 | `/tmp/sidebar-nav-20261210/live-assets.json` |
| 后台定时任务核对 | `/tmp/sidebar-nav-20261210/database-background-check.json` |

18746 服务逐请求读取静态文件；HTTP 返回的 `index.html`、`dashboard14.js`、`dashboard14.css` SHA-256 与工作区完全一致，已在该服务实际操作验收，无需重启进程。交由 Coordinator 依据上述证据确认已加载最新文件。

单元测试在临时数据库中执行，正式库仅用于游客只读页面验收，没有写入或还原正式业务数据。正式数据库 `data/module-14/workspace/intelligence.sqlite` 从任务开始到 06:10 的 SHA-256 为 `6729a53979be085996334c65fabbdd3f9e6a75503a1a1c3c1b75d40210227099`；06:11 后为 `12d928ce33f25a794e6cfc446f4fea69e9602ad397af9a2e2ec5091e3b2a8f08`，检查时 WAL 为 0 字节。

只读核查确认服务启动参数已有 `--reference-worker`，调度本就启用。06:11:10 的 `reference_run.id=12`、`trigger_kind=hourly` 新增 3 条 `reference_page` 任务，均因 AI教培专用浏览器未连接而 `blocked`，内容新增数为 0；最新审计仍为早于本任务的浏览器回传记录。该变化来自既有后台定时任务，未清除或回滚；不能把在线库报告为全程字节不变，详见后台核对 JSON。

## 边界与后续

没有已知导航阻塞。既有后台参考采集的“专用浏览器未连接”属于外部运行状态，不在此次导航改造范围。此次没有主动发起采集、模型调用、付费操作或生产部署；既有页面内容与业务权限沿用原实现。下一步由 Coordinator 复核提交及本机截图即可。

# 本机工作台免角色切换

`app.py serve` 默认以本机工作台模式启动，同源回环请求使用 admin 权限；保存、编辑、新建原创项目和创建 DataX 费用预估不再需要输入密钥。顶部显示「本机工作台」，不显示切换角色按钮。DataX 实付仍需先创建待审批批次，再由用户在费用面板点击「批准并依次执行」，继续使用原预算、账本与审计。

需要只读访客模式时使用 `app.py serve --require-role-login`。此时点击写入入口仅显示权限 toast，用户仍可主动从顶部切换角色登录。独立 `LocalServer(address, store, keys)` 构造器保留 `local_role="viewer"` 默认值，已有 RBAC 调用契约不变；可传 `local_role="admin"` 启用本机工作台。

## 安全边界与接口

- 自动本机角色要求服务绑定地址与客户端地址均为 `127.0.0.1`，没有 Authorization 请求头、代理转发头或跨站来源；有效显式密钥和登录会话保留其原角色，不自动提升。
- Origin 只能缺省或精确等于 `http://127.0.0.1:<端口>` / `http://localhost:<端口>`；API 的 Sec-Fetch-Site 只能缺省或为 `same-origin`。非 GET 自动授权还要求 `X-Local-Dashboard: view` 或合法同源 Origin。
- 所有请求提前拒绝外部 Origin、跨站 / 同站异源 Fetch Metadata、任何 `X-Forwarded-*`、Forwarded、X-Real-IP 头，以及重复的鉴权 / 来源头。地址栏直接访问静态页面时允许浏览器发送的 `Sec-Fetch-Site: none`，该值不授予 API 权限。
- 前端 `api()` 的所有请求方法均发送本机标记；401/403 不再自动打开密钥页面或角色拦截弹窗。
- `GET /api/overview` 新增布尔字段 `local_workbench`，由服务端判定是否使用匿名本机 admin 权限；前端无需读取 HttpOnly cookie。
- 本次没有新增表、字段或数据迁移；已有写入接口继续记录 admin / editor 审计。

## 验收环境

所有单元测试在 `/tmp` 临时目录中运行。浏览器使用两个 `/tmp` 数据库副本，来源是上一轮隔离验收库，本次未打开正式库进行读写：

- 默认工作台：`/tmp/hotspot-local-workbench-20261210/qa/intelligence.sqlite`，端口 18748。
- 显式只读模式：`/tmp/hotspot-local-workbench-20261210/readonly-qa/intelligence.sqlite`，端口 18749，使用 `--require-role-login`。
- 两个服务都使用 `--no-worker`，不会启动业务调度；浏览器验收不点击管理员付费批准按钮。

```sh
PATH="/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH" INTEL_FFMPEG=/private/tmp/hotspot-qa-crai9yxt/ffmpeg TMPDIR=/tmp python3 -B -m unittest discover -s tests -q
node checks/dashboard14_browser.mjs http://127.0.0.1:18748 --reader-only /tmp/hotspot-local-workbench-20261210/screenshots/overview.png
node checks/dashboard14_browser.mjs http://127.0.0.1:18749 --reader-only /tmp/hotspot-local-workbench-20261210/screenshots/readonly-overview.png
node checks/manual_library_browser.mjs http://127.0.0.1:18748 /tmp/hotspot-local-workbench-20261210/qa/access.json /tmp/hotspot-local-workbench-20261210/screenshots
git diff --check
```

全量单元测试 **411 tests / 83.183s / OK，0 失败**。新增 8 项专项测试覆盖 CLI 默认与只读开关、免密保存及 audit、写入标记 / Origin、跨站和代理头拒绝、显式会话权限、服务绑定 / 客户端地址、重复 Origin 和创建批次不付费；原有 HTTP 与浏览器入口专项合计 11 项通过。

真实 Chrome 保存验收验证全程没有登录 cookie、密钥输入或角色弹窗；直接保存成功后刷新榜单徽章，并完成标签备注编辑、四框分配、同步指标、原创项目创建与绑定和移除。截图保留 1440px 浅深双态及 390px 浅深双态无水平溢出状态。

18748 默认工作台与 18749 显式只读模式的 `dashboard14_browser.mjs --reader-only` 各 **10 组检查全部通过**；默认工作台手动库浏览器验收 **9 组通过，JavaScript 异常 0**。全部 5 个修改的 JS/MJS 文件通过 `node --check`，`git diff --check` 通过。

证据根目录：`/tmp/hotspot-local-workbench-20261210/`，包含 `unittest.log`、`dashboard-browser.log`、`readonly-dashboard-browser.log`、`manual-browser.log`、`syntax-checks.txt`；截图及结构化报告在 `screenshots/`：`save-dialog.png`、`add-by-link-dialog.png`、`new-project-dialog.png`、`datax-batch-approval.png`、`manual-1440-light.png`、`manual-1440-dark.png`、`manual-390-light.png`、`manual-390-dark.png`、`browser-manual-report.json`。

18746 正式服务未重启，需由总控在提交后统一重启加载本次代码。付费 DataX 实际执行不属于本次验收；该路径保留上轮的 provider 与审批回归测试。

# 第 ① 步原链接直拆修复验收

2026-12-11，本机 Codex 执行。范围仅为 `#videoStructures` 第 ① 步取数、进度和提示。

## 行为变化

- 分享口令先提取首个 HTTP(S) URL，再沿用公开域名校验；输入框接受中文分享文本。
- `DOUYIN_API_BASE` 优先；未设置时依次探测回环 8080、80 的 `/docs`，均不可用时回退 8080。
- 原生模式依次尝试本地下载 API、Douyin/TikTok v5、已有 Skill 与其他回退、历史快照；注入模型测试执行器不会触发 v5。
- v5 默认 `https://api.douyin.wtf`，支持 `DOUYIN_V5_API_BASE` 和 `DOUYIN_V5_API_KEY`。公开 demo 未启用、403 或任务未完成时继续回退，不绕过验证码。
- 临时 Cookie 与登录请求只存在权限受限的临时目录，结束时删除；仅将白名单指标摘要传给模型。API 密钥通过 curl 标准输入传递，不出现在命令参数中。
- 远程原片上限 120 MiB；用户上传仍保留既有 40 MiB 限制。视频统一经过时长/音轨探测、`scene>0.3`、带时间码的 6×6 接触表和中文转写。图文最多 16 张，标注“图文笔记，无口播”。
- 四个阶段为链接取数、FFmpeg、Whisper、Codex/存档；下载、Whisper、Codex 的心跳随真实子进程运行时间更新，阶段尚未完成时不会填满该阶段区间。
- `needs_paste` 显示真实失败提示并展开/滚动到字幕框；`completed` 显示“原版拆解报告已生成并存档。”。

## 网络安全与兼容

curl 禁用用户 curlrc 和环境代理，解析公网地址后使用 `--resolve` 固定地址，逐跳检查媒体重定向；登录 Cookie 不传给媒体 CDN。配置的 HTTP v5 仅允许回环地址。

本机 TUN DNS 实测返回 `198.18.0.230`。该地址仍被视为非公网；仅对全为 `198.18.0.0/15` 的 Fake-IP 回答，通过固定 Cloudflare HTTPS DNS 地址查询真实 A 记录，再验证公网性并固定连接。普通内网 DNS 回答直接拒绝。测试覆盖 Fake-IP → 公网、Fake-IP → 内网、重定向到回环和 403，不把响应正文/密码/Cookie 放入异常。

## 真实外部证据

命令：

```sh
/usr/bin/python3 -B checks/yyl_step1_v5_probe.py --folder /tmp/yyl-step1-v5-20261211
```

对 `https://www.douyin.com/video/7702421397875789082` 实际执行公开 demo 登录、parse、完整视频下载与 ffprobe，全部 HTTP 200：

- 标题：教你用一条指令，让豆包生成超真人感人物三视图！
- 作者：小棉AI；粉丝 6204，全号获赞 64118。
- 单条赞 8603、藏 12589、评 264、转 4331；播放量缺失保留 null。
- 原片 3,668,017 字节，32.37 秒，有音轨。
- SHA-256：`8e6e0b6eeeba77effb43d01d53ecb3fe0c800cba0abd8cf6c427bb6729c72d2d`。
- 证据：`/tmp/yyl-step1-v5-20261211/live-v5-report.json`。

以上是采样时的公开数据，不保证 demo 服务以后持续可用。真实外部检查没有调用 Whisper/Codex，没有写正式数据库。

## 自动化和浏览器证据

`tests/test_yyl_verbatim_parity.py` 新增分享口令、端口探测、v5 异步队列、原片/图文管线、指标比率与空值、凭证清理、禁用 demo、轮询上限、子进程心跳与超时、安全 DNS/重定向/403、前端结果文案等覆盖；使用合成视频、临时 SQLite 和注入的外部响应。

```sh
export PATH=/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH
TMPDIR=/tmp /usr/bin/python3 -B -m unittest tests.test_yyl_verbatim_parity tests.test_yyl_teardown_prompt -v
/usr/bin/python3 -B checks/yyl_step1_v5_server.py --folder /tmp/yyl-step1-v5-20261211/ui --port 18787
node checks/yyl_step1_v5_browser.mjs http://127.0.0.1:18787 /tmp/yyl-step1-v5-20261211/browser
node --check web/agents1516.js
git diff --check
```

模块相关测试：58 项通过，0 failures、0 errors、0 skips。Chrome 使用真实服务和真实 FFmpeg，v5/Whisper/Codex 明确为零费用测试替身；验证分享口令提交、排队后完成、四阶段、双子进程心跳、原版报告/指标、失败时展开滚动、无内联 style、无 CSP 错误、1440/390 像素明暗主题。运行中进度单调推进，Whisper 和 Codex 阶段各观察到多个百分比。浏览器报告及 6 张截图在 `/tmp/yyl-step1-v5-20261211/browser/`。隔离 UI 数据库已检查不含 demo 用户名、密码、Cookie。

本次未改正式数据库结构，未改正式 `18746` 进程，未暂存 `benchmarks/` 或演示文稿。共享工作区有其他任务并发移除脚本库；其改动不属于本任务。

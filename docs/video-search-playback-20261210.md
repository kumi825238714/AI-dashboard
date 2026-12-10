# 在线静音观片片尾、后台调度及 ABR 修复

## 修改内容

- `chrome-reference/page.mjs`：最后 1.8 秒加密至 0.35 秒采样；进入有效片尾覆盖区时补一次真实截图，重播后的片头绝不作为片尾截图。按连续 `played` 区间、最后真实截图、播放位置和墙钟耗时共同接受提前循环、自然结束、片尾暂停及抖音片尾连播导航。
- 连续播放证据允许合并小于 0.15 秒的微缝；正常采样期间发现未播放缺口仍阻断。单次播放位置前进最多 `max(2.6, step * 2.2)` 秒，且必须保持 1 倍速、无 seeking；已确认的片尾循环例外允许 seeking。
- 同一作品、同一播放器内的源或 video 元素更换须通过媒体类型、连接状态、DRM、片长和进度核验；保留换流前的已播放区间，使新 MediaSource 的区间重置不会丢失首遍证据。普通片长修正上限 0.5 秒，换流时上限 0.45 秒。
- 仅唯一且明确标注“连播”、处于开启状态的抖音播放器开关会被关闭。无登录／验证门禁时最多恢复 3 次自动暂停，每次确认恢复前进的等待不超过 1500 毫秒；门禁出现即阻断，不操作挑战。
- `intelligence/reference_browser.mjs`：专用 Chrome 增加 3 项禁止后台定时器、渲染器与遮挡窗口节流的启动参数。
- `intelligence/reference_vision.py`：片尾容差与浏览器公式一致，帧间间隔上限调整为 `max(2.6, spacing * 2.2) + 0.05`；片头、毫秒时间戳、严格递增、JPEG 格式、至少两种有效画面及调用前预算检查保留。

片尾容差：片长至少 10 秒时为 `min(1.8, max(1.5, step + 0.6))`，否则为 `max(0.45, min(1.2, duration * 0.15))`。接口返回结构和数据库 schema 无变化；`reference_watch` 原有零调用 blocked 记录即时重试逻辑已通过新增集成测试确认，无需修改该模块。

## 修改文件

- `chrome-reference/page.mjs`
- `intelligence/reference_browser.mjs`
- `intelligence/reference_vision.py`
- `checks/reference_browser_test.mjs`
- `checks/reference_observe_test.mjs`（新增可控时钟回归）
- `tests/test_reference_progress.py`
- `tests/test_reference_vision.py`（调整旧的过严间隔断言）
- 本报告

## 实际验证

全部命令使用以下 PATH：

```sh
export PATH=/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/kumi/.local/bin:$PATH
python3 -B -m unittest discover -s tests -v
node checks/reference_browser_test.mjs
node checks/reference_primary_test.mjs
node --check chrome-reference/page.mjs
node --check intelligence/reference_browser.mjs
node --check checks/reference_browser_test.mjs
node --check checks/reference_observe_test.mjs
git diff --check
```

实际输出摘要：

```text
Ran 464 tests in 104.500s
OK
PASS: 35 deterministic observe regressions (tail replay, jitter, gaps, ABR, gates, pause recovery)
{"platforms":3,"loginGate":true,"duration":2.318976,"times":[0,0.528,0.918,1.302,1.692,1.888,2.181]}
PASS: three-site search, streamed progress with unchanged final reply, separate muted task tabs, origin and URL checks, login gate
```

4 个修改／新增 MJS 文件 `node --check` 和 `git diff --check` 均以 0 退出。完整 Python 输出在 `/tmp/reference-full-tests.log`。首次专项运行的两个失败来自新增测试把 9 到 11.8 秒误写成“1.8 秒”间隔；修正测试数据为 10 到 11.8 秒后，最终全量验证全部通过。

新增验证覆盖 101.734 秒／101.038 秒 seeking 回跳、101.749 秒／101.484 秒尾帧、1.8 秒调度抖动、10 到 25 秒与 10 到 11.8 秒缺口跳播、236 秒视频在 35.9 秒 blob／MediaSourceHandle／video 元素刷新、URL 切换、非法 MediaStream、DRM、片长偏移、短片尾帧、墙钟不足、明确连播开关、验证门禁、暂停恢复次数和超时边界。Python 直接验证这些尾帧经 `plan()` 和使用测试传输的 `analyze()` 可完整生成结果，且同一 snapshot 下 blocked/calls=0 后立即创建新任务成功。

## 边界及交接

测试使用独立临时数据库、离线原创几何图形视频和明确标识的模拟播放器时钟／模型传输；未访问真实平台媒体、未下载流媒体、未读取 Cookie、未调用真实付费模型。模拟时钟帧仅用于测试，不能冒充真实观片证据。真实 Chrome 检查包含实际视频解码、canvas 截图、静音保持、字幕／署名和进度输出。

未写入正式数据库 `data/module-14/workspace/intelligence.sqlite`，未停止或重启 18746 服务，未触碰未跟踪 PPTX 或 `intelligence/ops_fusion.py`。当前未验证两条正式平台作品的上线复验及 macOS 实际遮挡窗口的节流表现；启动参数已通过离线 Chrome 进程参数断言验证。

总控验收后统一加载新代码并重建专用 Chrome 进程，后台参数才会用于新进程；使用已配对扩展的通道需重新加载本地扩展后再观片。后端对超过允许间隔的真实缺帧仍会拒绝，不伪造或补齐丢失帧；未知播放器布局或无法唯一识别的连播开关静默跳过。无已知阻塞项。

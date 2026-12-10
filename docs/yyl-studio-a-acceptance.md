# 鱼亦乐工坊 A：第 1、2 步后端验收

执行人：Codex。开发分支：`yyl-studio-a`。日期：2026-12-10。

## 交付范围

仅新增四个白名单文件：

- `intelligence/yyl_teardown.py`：依赖检测、链接识别、四种证据输入、模型/规则拆解、Markdown 双存档、同步参考框/脚本库。
- `intelligence/yyl_prompt.py`：短视频一镜到底 A、多分镜 B、电影精品三种写法；工具引用适配；硬约束校验与失败回退。
- `tests/test_yyl_teardown_prompt.py`：临时数据库、真实 FFmpeg 与注入模型/转写响应的验收。
- 本验收记录。

未修改生产库、服务、路由、前端或任何既有文件；未重启 18746；未发真实付费请求。接口接入与项目版本保存由子任务 B 负责。

## 接口与数据库

`check_deps()`、`identify_url(url)`、`run_breakdown(store, project, data, role, *, transport=None, runner=None, transcriber=None, benchmarks_dir=None)`、`sync_to_pool(c, breakdown, role)` 和 `validate_prompts(markdown_text, *, tone="auto")`、`generate_prompts(store, project, data, role, *, transport=None, runner=None)` 均按规格提供。

没有数据库迁移或新增表。复用 `raw_content`、`metric_snapshot`、`reference_watch`、`reference_quant_profile`；模型请求复用 `tasks`、`usage`、`cost_ledger`；同步复用 `reference_box_item` 和 `library_asset/library_version`，同时写 `audit`。

调用约定：

- 生成入口自行开启短事务，调用方不得把整个入口包在 SQLite 写事务内。读证据之后关闭读连接，再执行 FFmpeg、Whisper 和模型。
- `runner(body)` 是 Codex 模型执行注入点，返回 JSON 对象、JSON 字符串或 OpenAI Chat Completions 包装响应；`transport(url, body, key)` 是模型 HTTP 注入点；`transcriber(wav_path)` 返回全文字符串或 `{"text": "全文"}`。
- `source_mode` 为 `content/upload/url/paste`；上传支持 base64 字符串/base64 字节，或位于系统临时目录的已落盘路径；媒体上限复用 `materials.VIDEO_LIMIT`，时长上限 1800 秒。
- `archive_path`、`contact_sheet_path` 返回绝对路径。默认存档根目录为项目 `benchmarks/`；测试必须传入临时 `benchmarks_dir`。媒体文件和音轨只在临时目录处理，完成后保留九宫格和报告，清理原片/WAV。
- 受保护或内容不足的链接返回 `status="needs_paste"` 与 `captured`、中文引导。上传解码/转写不可用也返回引导；鉴权和明显非法输入仍按约定抛出 `PermissionError/ValueError`。
- `run_breakdown` 返回三件套、完整转写、实测/缺失指标、`generation` 和 `limitations`。模型不能覆盖来源、原文或实测指标。
- `sync_to_pool` 默认将有关联内容的结果存入 `structure/hotspot`；也可在 breakdown 附加 `boxes` 选择其他已支持参考框。外部粘贴结果以确定性 ID 存脚本库，重复同步不创建重复资产；源全文和完整三件套保存在来源对象中。
- `generate_prompts` 返回规格字段，另返回 `source_script`、`timing_basis`、`generation`。空参考图自动使用纯文生并列出准备建议。Seedance 2.0 的有效单段上限自动截到 15 秒。

## 预算、幂等与失败处理

默认 Codex 模型为 `gpt-6.2-astra`，使用 `reference_codex.run`；九宫格通过 `image_url` 随用户证据一起传入，账本为 `subscription`、实际与预留费用均为零。

Kimi/DeepSeek 使用现有模型配置及服务端密钥、现有日次数和费用预算。沿用已有编导模块的业务审批字段：`approved=true` 且 `budget_cap_usd` 足够覆盖估计预留。缺少审批或预算不足时不请求模型，先返回规则结果，`generation.needs_approval` 与 `required_budget_usd` 提示前端所需审批。预留根据配置输入/输出单价和最大输出预算保守估算，最低 $0.12；没有供应方结算回执时保留为 `unconfirmed`，不伪造实际费用。

请求以项目 ID、版本、操作、模型、完整输入与参数哈希去重。已成功请求复用缓存；进行中、失败或结算不确定的相同输入不自动重试、不二次扣费。模型 JSON 或提示词不合规时回退到确定性结果，仍可复制、保存和同步。规则回退会标注未获取的视觉与音频事实，不把模板当成原片观测。

## 安全与证据边界

- HTTP 仅接受合法公开域名及标准端口，拒绝凭证、控制字符、内网/IP 形式。真正抓取时校验所有 DNS 地址，固定连接到已验证 IP，TLS 保留原主机名，不使用代理、不自动跟随重定向。仅本地下载 API 可以访问显式回环端点；不绕过验证码或登录墙。
- 账号主页不自动批量抓取；缺少代表样本时返回粘贴引导，用户提供文本后明确标注不能推断账号频率/整体规律。
- B 站公开页面标题/正文仅作元数据，不能当口播稿；视频下载失败仍需要字幕或原片。库内只有简介时保留 `description_only` 限制说明。
- FFmpeg 提取 16kHz 单声道 PCM WAV；均匀选择九个时刻生成带 1–9 序号的 1936×1096 JPEG，报告逐格列出实际时间。量化复用 `reference_quant` 的采样帧算法，切点/ASD 为采样估计而非剪辑工程精确计数。
- 没有音轨、确认静音或转写器返回无语音才标记“无口播”；缺少转写能力不假装无口播，而是引导粘贴。
- 归档文件名严格清洗，使用固定后缀和哈希避免同名覆盖不同报告；拒绝目录符号链接，写 Markdown 使用 `O_NOFOLLOW`。完整原文置于 `## 完整文字转写稿`，不由模型重写或缩略。
- 参考图校验逐段执行，禁止跨段引用未定义素材、缺锁定/排除项、重复定义或一图多任务；手机基调禁止影院宣传词；必须明确声明档位、结构块、每镜景别/构图/运镜、结束状态。也保留参考脚本的情绪标签、时间码、AU 建议与 `pass` 字段兼容性。

## 真实运行证据

本机只读 `check_deps()` 实测：

```json
{"ffmpeg":true,"whisper":true,"docker_cli":true,"docker_running":false,"douyin_local_api":false,"xhs_local_api":false,"codex":true}
```

新增测试使用真实 FFmpeg 合成 4 秒 320×180 MP4（测试图与 16kHz 合成音轨），验证 WAV 通道/采样率、九宫格 JPEG 尺寸/九个帧序、五色量化、完整注入转写和临时 WAV 清理。转写器与模型回调内部另开 SQLite 写事务成功，证明调用期间没有持有写锁。新增测试交叉加载本机参考 `prompt_builder.py`，三种合规写法在内置与原技能校验器中均通过。

测试命令（前置环境）：

```sh
export PATH=/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/kumi/.local/bin:/usr/bin:$PATH
TMPDIR=/tmp python3 -B -m unittest tests.test_yyl_teardown_prompt -v
TMPDIR=/tmp python3 -B -m unittest discover -s tests -v
git diff --check
```

最终实际输出：

```text
TMPDIR=/tmp python3 -B -m unittest tests.test_yyl_teardown_prompt -v
Ran 27 tests in 1.639s
OK

TMPDIR=/tmp python3 -B -m unittest discover -s tests -v
Ran 531 tests in 215.058s
OK

git diff --check
[exit 0, no output]
git diff --cached --check
[exit 0, no output]
```

531 项由原有 504 项加新增 27 项组成。既有浏览器验收同时输出 `fusion_browser_evidence.passed=true`、`FUSION_JOINT_BROWSER.passed=true`、`QUANT_POOL_BROWSER.errors=[]`；1440/390 两种宽度没有溢出或 CSP 错误。测试数据库与媒体均为临时隔离数据。

## 已知限制与下一步

真实 Codex 推理与 Whisper 识别未在此次验收中提交长任务；可用性已只读检测，调用与多模态结构用注入响应验证。付费模型、受保护平台真实下载与本地下载 API 未联网验收，本机 Docker/API 当前未运行；对应降级路径已测。

规则编译器按 3.5 字/秒估计口播、末拍预留 0.5 秒，以中性人物/工作台镜头提供可编辑基础结构；复杂剧情、角色关系与实际表演仍需导演复核或在线模型细化。未实测 TTS 时长、实际生成视频或发布表现。生成结果不会自动生成/发布视频，也不代表真实爆款效果。

下一步由子任务 B 接入项目版本存储、动作路由和前端复制/同步交互；上线、生产库更新及付费模型使用仍按已有人工审批执行。

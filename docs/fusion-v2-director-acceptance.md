# Fusion v2 编导与交付验收

日期：2026-12-10。执行人：Codex。分支：`fusion-director-b`，基线 `470f3a68595fa64a3cd25918cd27d7bf59a30b14`。本报告随本次 Git 提交交付；最终提交 SHA 见 worker_done。

## 实现范围

只修改规格书白名单中的 12 个文件；未修改子任务 A 的参考框、采集、归集、导航文件。正式数据库 `/Users/kumi/Desktop/AI数据看板/data/module-14/workspace/intelligence.sqlite` 未写入，18746 服务未停止、重启或用于验收。所有数据库、媒体和浏览器测试均使用 `/tmp` 与系统分配的独立空闲端口，测试服务和 Chrome 在结束后关闭。

| 文件 | 交付内容 |
|---|---|
| `intelligence/fusion_director.py` | Codex 默认 `gpt-6.2-astra`，Kimi / DeepSeek / OpenAI 可选；冻结输入、买方三问、3 钩子、逐镜生成、单镜重写、PDERR 五维评分和严格结构校验 |
| `intelligence/fusion_media.py` | 中文 `say` / FFmpeg 实测、整轨拼接、Swift 中文卡片 / BMP 兜底、H.264 + AAC 动态 MP4、剪映 ZIP、Hypit ZIP、Seedance 分段与同源文件校验 |
| `intelligence/ops_fusion.py` | 增量请求记录、预算预留、锁外执行、revision 乐观锁、不可变版本、失败回退、媒体资产索引 |
| `intelligence/operations.py` | 耗时融合操作交给 `handle_store`；原模块事务行为保持 |
| `intelligence/service.py` | 同源鉴权媒体 GET、Range 流式播放、防路径穿越；禁止通用任务重试编导账单；空 favicon 响应 |
| `web/ops_fusion.js` / `web/operations.css` | v2 / v1 持久切换、模型与费用确认、课程新增编辑、钩子选择、局部重写、TTS 超时提示、播放器与下载、全屏提词器、跨入口打开与智能配齐接口 |
| `scripts/rollback_fusion_v2.py` | 状态检查、代码快照 + stash 无损回退、SQLite 热备与完整性校验恢复 |
| `.agents/skills/pderr-script-director/SKILL.md` | 冻结四维参考与课程的六步编导闭环 |
| `.agents/skills/jianying-seedance-pack/SKILL.md` | 测时、预演、剪映、Seedance、Hypit 交付规范与验证边界 |
| `tests/test_fusion_v2_director.py` | 模型注入、预算/权限/幂等/并发、v1 数据库兼容、真实媒体与 Chrome、回退脚本验证 |
| 本文件 | 接口、数据库、实机证据、限制与下一步 |

## 接口与数据库

原 `PROJECT_ACTIONS` 和默认 v1 行为保留。新增 `POST /api/ops/fusion` action：

- `ai_compose_project`：结构化融合方案，含 buyer_modeling、3 个 hook_variants、outline、anti_copy_guardrails。
- `ai_generate_script`：`hook_index: 0|1|2`；从 0 连续对齐到项目总毫秒数，经过 `_shots()` 口播预算校验。
- `ai_rewrite_shot`：`shot_id`，`mode: tighten|punchier|visual` 或 `instruction`；保存新脚本，旧版本可 diff。
- `switch_hook_variant`：替换首镜，完整保留其余镜头时间轴和历史。
- `measure_project_tts`：真声测时保存为新的脚本版本，包含 measured_ms、over_budget_ms、audio_url；随后需要重新建立/审核分镜。
- `render_project_animatic`：当前分镜的动态卡片预演；可在审批前预演。
- `export_jianying_bundle` / `export_hypit_bundle`：须当前分镜已由管理员批准，返回本地下载 URL。

携带 `project_id`、`revision`、`request_id`；生成脚本携带 `base_version`。模型动作支持 `engine: llm|local_rules` 与 `provider: codex|kimi|deepseek|openai|local_rules`。前端每次操作产生 request_id；网络重试必须复用同一 ID。没有 request_id 时按业务输入版本及参数哈希派生。付费 provider 需管理员及 `approved: true`、足够的 `budget_cap_usd`；默认单次预留 USD 0.1，可通过服务端配置 `fusion_reserve_usd` 调整，沿用 daily_model_calls / daily_model_usd 总预算。

`GET /api/ops/fusion` 新增 providers 和 fusion_budget 元数据。密钥仅从环境变量或现有服务端 `reference-models.json` 读取，不进入浏览器或模型上下文。坏密钥文件不阻断 v1、人工编辑和已有资产读取。

`GET /api/fusion/media/<project_id>/<artifact_name>`：复用本机同源鉴权，合法 project_id 为 32 位十六进制，文件名严格白名单并拒绝符号链接；支持 m4a、mp4、zip、txt、srt 及单区间 Range。授权浏览器可直接用 `<audio>` / `<video>` 播放。

数据库仅增加 `CREATE TABLE IF NOT EXISTS fusion_v2_request` 与一个针对 running 项目的唯一索引；没有 ALTER、删除或改写既有项目表。原 JSON body 只增加可选键（生成器、评分、实测、产物与降级说明）。配方、脚本、分镜、交付仍使用既有版本表和 audit。

短读获取冻结输入 → 短写预留账本和幂等请求 → 锁外执行 Codex/API/TTS/FFmpeg → 短写复核 revision 并保存资产。Codex 记录 subscription / 0 额外 API 费；v1 不记模型账单。付费调用没有可靠实际美元回执时记 unconfirmed 并继续占用预留，网络错误不释放预算、不自动重试。此处是预算预留，不把估价冒充真实结算。

## 真实运行证据

自动化测试未调用真实付费 Kimi、DeepSeek、OpenAI 或 DataX。模型用 transport / runner 注入；音视频测试实际调用本机 FFmpeg，TTS 测时测试用可控合成函数产生真实音轨，另做以下本机人工触发冒烟：

- 隔离目录：`/tmp/fusion-b-real-smoke-f4gvkfs4`；项目 `2cbe1e4a2b064016bf5537c854d687ac`，15 秒。
- `reference_codex.ready()` 实测为 true；实际 `gpt-6.2-astra` 调用生成完整脚本，通过 schema 与口播预算校验。实际方案重跑也生成有效三钩子及买方建模，原始回复在该目录 `raw-brief-response.json`。首次方案返回未通过验证，正确回退本地规则；这是显式人工发起的另一请求，没有自动重试。
- 中文发音人 `Meijia` 实测四镜 1184 / 2299 / 2670 / 1602 ms；预算 2820 / 4320 / 3820 / 3320 ms，均未超时。
- `animatic-v2.mp4` 为 Swift 中文卡片、540×960、H.264 / AAC，已抽帧查看中文和布局；`frame.png` 可复查。配音与整轨均可解码。
- 同目录 `fusion_artifacts/<id>/` 有真实 `voiceover-v2.m4a`、逐镜 m4a、`animatic-v2.mp4`、剪映 ZIP 和 Hypit ZIP。`evidence.json` 保存版本、时间、媒体元信息及零额外 API 账单；日志 `/tmp/fusion-b-real-smoke.log` 与 `/tmp/fusion-b-model-inspect.log`。
- 正式回退备份只读检查：`intelligence-pre-fusion-v2-470f3a6.sqlite`，46,075,904 字节，87 张表，`PRAGMA integrity_check = ok`。锚点标签解引用确认为 `470f3a6`。

## 测试命令及结果

环境：命令 PATH 添加 `/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin` 和 `/Users/kumi/.local/bin`。

```text
python3 -B -m unittest discover -s tests -v
node --check web/ops_fusion.js
git diff --check
python3 -B scripts/rollback_fusion_v2.py --status
python3 -B scripts/rollback_fusion_v2.py --restore-code --dry-run
```

最终代码全量 **483 项通过（原 464 + 新增 19），0 失败、0 跳过，129.127 秒**，日志 `/tmp/fusion-b-release-tests.log`；前一轮完整验收记录在 `/tmp/fusion-b-acceptance-tests.log`。`node --check`、`git diff --check`、回退 status 与 dry-run 均退出 0。新增测试覆盖以下真实行为：

- 三版钩子、买方建模、脏字段/错误类型/非法评分拒绝，模型不可用和校验失败降级。
- 时间轴闭合，首镜替换与单镜重写不会覆盖其他镜头；历史完整。
- 付费管理员审批、预留、无明细费用保守保留、重复请求不重复调用；Codex subscription 零额外 API 费，v1 零模型账单。
- 模型和 TTS runner 期间另一 SQLite 写事务可成功；并发项目修订保护；运行中一键 v1 可立即完成，旧模型结果不能覆盖。
- 使用 `git show 470f3a6:intelligence/ops_fusion.py` 原版模块，实际读取并续写已含 v2 记录的临时数据库。
- 实际 FFmpeg 解码 H.264 + AAC、时长大于 0、540×960 帧；没有 Swift / TTS 的 BMP + 静音 + 软字幕兜底也真实出片。
- ZIP 内草稿 JSON、1080×1920、微秒时间轴、多轨、SRT、音频素材和 Hypit 文档/语义锚点正确。
- 同源鉴权、Range 206、恶意 Origin、路径穿越、URL 编码路径、符号链接拒绝。
- 临时库恢复前实际热备并保留原内容；临时 Git 库回退保留 HEAD、staged、unstaged 和 untracked 文件。
- 真实 Chrome、真实临时 LocalServer：v2/v1 持久切换、课程新增与编辑、钩子切换、音频与动态样片播放、提词器字号/镜像/3 秒倒计时。1440 和 390 宽度均 `overflow=false, csp=0, inline=0, audio.readyState=4, video.readyState=4, errors=[]`。

两份 Skill 经 `quick_validate.py` 校验为 valid。系统 Python 缺少 PyYAML，因此仅在 `/tmp/fusion-b-skill-validation` 安装校验依赖，通过临时 PYTHONPATH 运行，没有修改项目依赖。

## 回退操作

页面 v1 开关只改变 localStorage / 请求 engine。即使模型请求在执行，v1 操作仍可推进新 revision，已发出的迟到结果被拒绝覆盖；人工修改和既有导出保持可用。

命令行默认 dry-run：

```text
python3 -B scripts/rollback_fusion_v2.py --restore-code --dry-run
python3 -B scripts/rollback_fusion_v2.py --restore-code --apply
python3 -B scripts/rollback_fusion_v2.py --restore-db --backup-file <备份.sqlite> --db <目标.sqlite> --dry-run
python3 -B scripts/rollback_fusion_v2.py --restore-db --backup-file <备份.sqlite> --db <目标.sqlite> --apply
```

脚本在 worktree 中通过 Git common-dir 定位主工作区备份。代码 apply 先建立 HEAD 安全标签，dirty 时 stash 包含未跟踪文件，再 detached checkout；从不 hard reset 或 clean。数据库 apply 先 Connection.backup 当前库为 `backups/pre-rollback-<timestamp>.sqlite`，校验再恢复。生产 apply 仍须人工审批；本次只对临时库/临时 Git 仓执行 apply。

## 已知限制、阻塞与下一步

1. **剪映客户端导入未验证。** 草稿结构、微秒多轨、素材包与 SRT 已验证。ZIP 需解压为草稿目录，具体版本可能要求重连相对素材路径；`import_verified=false` 和使用说明明确展示。下一步在用户指定剪映专业版中打开隔离草稿并验收字体、字幕位置与音轨；不能将 ZIP 合法宣称为任意版本必然可导入。
2. **Hypit Runtime 渲染未执行。** 本次实现规格书要求的四份导演文档、语义锚点和项目标记，供 `/hypit` 继续编写 Source / Recipe / Run；未假装已生成 MG 成片。
3. **Seedance 付费生成未执行。** 每段 ≤15 秒并包含四层提示词；`@图片1/@图片2` 是待上传核验的自有角色/场景锚点。超过 15 秒按连续分段处理。跨段原镜头台词保留参考，最终生成时应按局部时段重分配，不重复整句。
4. **子任务 A 智能配齐尚待合并联调。** 前端按 `POST /api/references/auto-fill {project_id}` / `{box_ids}` 对接，404 明确提示公共框手选；未把尚不存在的服务标记为可用。
5. **付费 provider 未做真实扣费验收。** 已注入验证完整请求、schema、权限、账本、异常和幂等；真实服务型号、账户额度以服务端配置为准。
6. 模型输出仍可能失败或超长；系统不保存未过校验的模型产物，转为 v1 并展示原因。事实核验与最终分镜审批仍由人完成。
7. 强杀进程留下的 running 请求保守保留，防止不明状态重复计费；v1 仍可使用，后续可增加管理员核对并结束遗留请求的界面。当前不自动重新调用付费模型。

格式依据：[Seedance 2.0 官方发布说明](https://seed.bytedance.com/zh/blog/official-launch-of-seedance-2-0)、[字节跳动提示词 Skill](https://github.com/bytedance/agentkit-samples/blob/main/skills/byted-sol-seedance-prompt/SKILL.md)、[pyJianYingDraft 草稿字段模板](https://github.com/GuanYixuan/pyJianYingDraft/blob/main/pyJianYingDraft/assets/draft_content_template.json)。这些依据仅用于格式与能力边界，不构成客户端兼容验证。

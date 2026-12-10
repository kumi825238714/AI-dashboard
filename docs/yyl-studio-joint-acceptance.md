# 五步爆款成片工坊：A/B 联合验收

执行人：Codex。执行环境：本机 macOS，系统 `/usr/bin/python3` 3.9.6，Chrome、Node、FFmpeg 与系统中文语音。验收日期：2026-12-11（北京时间；工作从 2026-12-10 开始）。

## 合并与工作区边界

- 起点为 `d970e24340f0b23b750762446b5d4aba41c77f1c`，保留原回退锚点 `checkpoint/pre-yyl-studio-20261210` 与既有正式库备份。
- `git merge yyl-studio-a` 快进至 `c07aab4e63f965a3ee685ed70a68793113a5278a`；随后 `git merge yyl-studio-b` 合入 `a9d2f28e14b3363824dbb05af41170fd1084fa1f`，产生无冲突合并提交 `ec063e3`。
- 开始时发现另一个窗口遗留 30 个已跟踪文件误改。首次向协调者询问后，其停止且未答复；先备份差异并保留未提交内容完成两分支合并。随后收到协调者转达的用户明确授权，已用 `git restore --staged --worktree .` 丢弃这批误改，并删除误开发的 `tests/test_ops_accounts.py`，完整恢复短视频脚本库等既有模块。
- 真实 `benchmarks/douyin-谷导鼓捣AI/2026-12-10-手把手带你做宠物AI搞笑视频-看完交作业.md` 与未跟踪 PPTX 均保留，内容哈希未变化，不加入 Git。
- 本次功能开发未修改 `web/index.html`，其内容与 `d970e24:web/index.html` 完全相同。未重启、停止或替换监听 18746 的原 Python 进程（PID 98523），没有部署或对外发布。

## 联调修改文件

| 文件 | 变化 |
| --- | --- |
| `intelligence/yyl_studio.py` | A/B 输入映射、角色与事务连接、临时归档隔离、九宫格媒体副本、脚本与状态衔接、完成态缓存、完整 Markdown 汇总 |
| `web/agents1516.js` | 三件套完整展示、六列音画协同、人设与全文、段落参数与段尾、一段/全部复制、明确同步成功提示、上传扩展名 |
| `web/agents1516.css` | 手机端音画协同逐项呈现，长资产 ID 提示自动换行，保留桌面六列表格 |
| `tests/test_yyl_studio_joint.py` | 9 项联合契约与真实 Chrome/FFmpeg/TTS 全链路测试 |
| `docs/yyl-studio-joint-acceptance.md` | 本报告 |

两分支原有新增文件与实现分别见 `docs/yyl-studio-a-acceptance.md`、`docs/yyl-studio-b-acceptance.md`。本次联调没有另增接口、数据库表或迁移；沿用合并后的 `/api/yyl-studio`、受鉴权保护的媒体接口及 `yyl_workflow_project`。所有测试数据库与媒体均在 `/tmp`。

## 已对齐的参数与结果契约

1. **拆解输入**：优先使用上传内容（`video_base64 → file`，`video_ext → extension`，默认 MP4），其次库内 `content_id`、URL、粘贴文本；保留显式 `source_mode`，清理文本字段首尾空白。调用 A 模块时明确传递当前 `role`。
2. **归档隔离**：Store 路径不在本仓库 `data/` 下时，报告与拆解素材归档到数据库旁的 `benchmarks/`；正式库使用 A 模块默认的仓库根归档目录。上传 Base64 与 `file` 内容不写入项目输入记录。
3. **九宫格**：只接受存在、非符号链接、大小受限且有 JPEG 头的图像；外部归档图复制为项目目录内随机文件名，通过现有 `media_url()` 暴露。实际浏览器成功加载且 HTTP 200。
4. **完成状态与脚本**：`ready`、`completed` 均可命中幂等缓存；读取 `formula.adaptation_example.spoken_script`（兼容旧 `adapted_script`），写入步骤结果、项目脚本与第 2 步已保存表单，替换旧稿；`message → note` 保留中文粘贴引导。补测了仅传标准字段 `script_text` 的重复请求缓存。
5. **参考池同步**：在 `with store.tx() as con` 中调用 `sync_to_pool(con, breakdown, role)`，保存 `pool_sync`。库内来源沿用四维参考框分支，上传/粘贴来源沿用脚本库资产分支；页面反馈准确的目标与资产 ID，重复同步不产生第二份脚本库资产。
6. **拆解结果展示**：五类公式、原创标题/口播/画面方案，段落/时间/画面/口播/协同方式/为什么有效六列，三个借鉴点，人设标签/声音与视觉记忆点/定位、下一步行动、完整转写稿均展示。手机端将同一六字段记录纵向展示，避免文字被挤成单字长列。
7. **提示词参数**：`script_text` 优先于 `script` 与项目脚本；`short/cinema → short_video/cinematic`，`A/B → one_take/multi_shot`，`seedance-2.5/seedance-2.0 → seedance_2_5/seedance_2_0`，LibTV/Dreamina 保持原值，`cinematic → cinema`，`phone` 保持原值。过滤全空参考图行，补齐/保留 `slot`。
8. **提示词自检与复制**：使用生成器已有 `validation`，缺失时按 `markdown_text` 和 `tone` 关键字复检；不通过则拒绝保存。展示每段标题、模型参数、正文与段尾状态；单段复制包含完整段落 Markdown 与参考绑定，全部复制使用 `full_markdown`。
9. **收口 ZIP**：`benchmark_report.md` 原样写入第 1 步 `markdown_report`，`video_prompts.md` 原样写入第 2 步 `full_markdown`；另收录原转写稿和项目九宫格副本，汇合动态视频、源码、封面、配音、字幕及剪映双格式草稿。

## 真实端到端证据

新增联合测试用 FFmpeg 生成带可听正弦音轨的 640×360、2 秒 MP4，通过真实 Chrome 文件输入上传。音轨实际解码为 WAV，注入可控转写器，业务拆解与提示词执行 `local_rules`；没有调用付费模型或伪造模型运行记录。

Chrome 从 `#videoStructures` 默认“五步爆款成片工坊”进入，依次完成：

- 受控防爬拒绝 → `needs_paste` 中文引导与自动展开的粘贴面板 → 上传视频成功。
- 核对三件套各字段、六列全文、三个借鉴点及转写内容；九宫格成功解码、HTTP 200；同步后显示脚本库资产 ID；进入第 2 步立即看到同一份改编稿。
- 分别选择一镜到底 A 和多分镜 B，绑定 `图片1`，两次均显示“✓ 已过自检”。真实剪贴板回读与单段完整 Markdown / 全部 Markdown 完全一致。
- 选择 `research-desk`，生成 1920×1080 静帧与真实 H.264 MP4；浏览器视频元数据正确加载，FFmpeg 检查无音轨。实际静帧已视觉检查。
- 使用 `[AI]` 高亮标题和修改后的 `@联合验收` 署名，真实输出 2560×1440、2880×2160、2160×2880 三张封面，浏览器全部加载，图片已视觉检查。
- 勾选参考配音，真实调用本机中文语音与 FFmpeg，自动下载 ZIP。下载字节与服务端产物一致，ZIP CRC 完整。
- ZIP 共 45 个非空文件，五个中文编号目录均非空，包含 `benchmark_report.md`、`subtitles.srt`、`reference_voice.m4a`、`video_prompts.md`、`explainer-16x9.mp4`、三张封面 PNG、`draft_content.json`、`draft_info.json`、`install_draft.py`。草稿具备 video/audio/text 三种轨道。

在防爬引导、拆解结果、提示词 A、提示词 B、静帧、视频、封面、ZIP 八个节点分别检查 1440 与 390 宽度，共 16 次页面检查：0 页面横向溢出、0 CSP 报错、0 内联 style 属性、0 `[object Object]`、0 JavaScript 异常；长资产 ID toast 亦未越出视口。

测试日志、截图、JSON 清单和实际 ZIP 位于 `/tmp/yyl-studio-joint-fee332/`（临时证据，操作系统清理 `/tmp` 后可能失效）：

- `joint-final.log`：新增联合测试输出。
- `joint-browser.json`：16 次布局检查、复制/下载验证、ZIP 文件清单。
- `step-1-390.png` 等 16 张截图：真实 Chrome 各步骤桌面/手机画面。
- `yyl-master-pack-<测试项目 ID>.zip`：真实测试素材包。
- `targeted.log`：A/B 原有 31 项专项测试，22.540 秒，全部通过。
- `full-suite-final.log`：最终完整回归输出。
- `routes.log`：正式库只读副本上的全站 70 路由与 10 组验收输出。
- `routes-summary.json`、`final-safety-proof.json`：路由结果、临时服务清理记录、正式库/受保护文件哈希与原服务 PID。

## 回归命令与结果

```sh
export PATH=/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/kumi/.local/bin:/usr/bin:$PATH
TMPDIR=/tmp /usr/bin/python3 -B -m unittest discover -s tests -v
TMPDIR=/tmp /usr/bin/python3 -B -m unittest tests.test_yyl_studio_joint -v
node checks/dashboard14_browser.mjs http://127.0.0.1:<临时端口> --reader-only
node --check web/agents1516.js
git diff --check
```

| 验收 | 最终结果 |
| --- | --- |
| 系统 Python 3.9 全量 unittest | **544 tests，264.881s，OK；0 失败、0 错误、0 跳过** |
| 新增联合专项独立运行 | **9 tests，13.217s，OK**；最终完整版本亦纳入上述全量 |
| A/B 原有专项 | **31 tests，22.540s，OK** |
| 全站只读 Chrome 验收 | **10 / 10 组通过、70 / 70 个历史路由通过** |
| `node --check web/agents1516.js` | 通过 |
| `git diff --check`（含暂存区） | 通过 |
| 正式库、benchmarks、PPTX 与原服务保护 | 哈希一致，基线 index.html 一致，PID 98523 继续监听 18746 |

每个历史路由均覆盖菜单入口、action 导航、直达刷新。临时端口为 62132，完成后已确认端口关闭、临时 SQLite 副本不存在。首轮完整回归也通过了 543 项（264.015s）；随后补充 canonical `script_text` 幂等用例并加强全页面样式与封面尺寸断言，重新运行得到上表最终 544 项结果。

全站验收通过 SQLite backup API 复制真实正式库到独立 `/tmp/yyl-reader-copy-*/intelligence.sqlite`，仅对副本初始化服务，使用 viewer 角色、随机空闲端口，无调度器或业务采集 worker。正式库处于已 checkpoint 的 WAL 模式，但没有 WAL/SHM，常规 `mode=ro` 打开返回 `unable to open database file`；因此使用 `mode=ro&immutable=1`，复制前后均验证没有 WAL/journal 且主库 SHA-256 完全一致，任何变化都中止，未用写连接修复正式库。

正式库验收时 SHA-256：`ea273a18d00af63d7ae4aee1e40d87e5cbf8ea99940a107e269994263a2944df`。临时服务在回归结束后关闭，数据库副本随临时目录清理。18746 原服务独立保留。

## 已知限制与后续

本次合并、联调和联合验收无未解决阻塞。

- 本次联合流程使用可控转写与规则引擎验证集成，不代表对真实平台防爬限制或在线模型质量的验收；上游缺失画面语义时明确显示“未核验/待核验”。既有模型预算、权限与失败降级测试继续由全量回归覆盖。
- 第 3 步即时管线为 Chrome 静帧加 FFmpeg 帧级动画，包内另有可编辑 Remotion 工程；不是 Seedance 云端生成。
- 配音是参考 TTS，SRT 按文本和总时长估算，正式录音后仍须逐句校准。第 5 步交付的是后期素材与草稿包，尚未在剪映 11.8 客户端实际打开验证，`import_verified` 保持 `false`，不宣称完成终混成片。
- 下一步可在明确授权下，用真实创作素材做口播质量和剪映客户端导入验收；生产服务启用新后端需单独审批与重启窗口。

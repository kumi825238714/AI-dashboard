# 鱼亦乐五步工坊 · 子任务 B 验收

## 范围与文件

本分支只修改任务白名单中的 8 个文件：

- `intelligence/yyl_remotion.py`：三主题、三布局、Quick / Standard / Strict 篇幅校验、可编辑 Remotion TS 工程、静帧、无声 H.264 视频、源码 ZIP。
- `intelligence/yyl_thumbnail.py`：三套完整离线模板、整幅 Vision / 已安装 rembg 抠图、Chrome CDP 三比例 2x 渲染、可编辑账号署名。
- `intelligence/yyl_studio.py`：项目 CRUD、版本冲突检测、步骤调度、输入去重、上游修改提醒、不可变媒体运行目录、SRT / 中文参考口播 / 剪映双格式草稿与收口包。
- `intelligence/service.py`：增量建表、同源鉴权 API、上传请求大小校验、媒体 Range 流式读取。
- `web/agents1516.js`、`web/agents1516.css`：默认五步工坊、项目栏、跳步、编辑保存、真实图片和视频预览、ZIP 下载；原候选 / 结构库 / 参考框入口保留。
- `tests/test_yyl_media_studio.py`：真实媒体、隔离 HTTP 服务、安全与浏览器测试。
- 本验收文档。

没有修改 `web/index.html`、旧浏览器验收脚本、A 独占模块或正式数据库；没有停止或重启 18746 服务。没有启动业务模型中继、没有付费模型调用、没有发布。

## 数据与接口

仅新增 `yyl_workflow_project` 表，字段为 `id / title / status / current_step / revision / body / created_at / updated_at`。由 `LocalServer` 初始化，旧表不变。所有 Chrome、Swift、FFmpeg、TTS 和模型步骤均在 SQLite 写事务以外执行。

接口：

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| GET | `/api/yyl-studio?project_id=...` | 项目列表、当前项目、依赖状态、模型状态、最多 30 条高表现候选 |
| POST | `/api/yyl-studio` | `create_project`、`update_project`、`archive_project`、`run_step1_breakdown`、`sync_step1_to_pool`、`run_step2_prompts`、`run_step3_remotion`、`run_step4_thumbnail`、`run_step5_bundle` |
| GET | `/api/yyl-studio/media/<project_id>/<subpath>` | 同源鉴权、Range、限定媒体后缀、拒绝 `..` / 编码穿越 / 符号链接 |

常规 JSON 上限 8 MiB；上传视频和人物照片的动作可用 54 MiB 请求体，文件本身最大 40 MiB。编辑操作要求 editor / admin。修改带 `revision` 时进行乐观版本校验；相同有效输入不重复执行已完成步骤。

产物写入当前 Store 旁的 `yyl_artifacts/<project_id>/`。动态片段及封面分别保存在 `remotion/<run_id>/`、`thumbnails/<run_id>/`，URL 精确指向该次结果。重新生成失败不会删除上一版成功文件。收口 ZIP 根目录严格使用任务规定的五个中文编号目录。

## 本机实测证据

- 第 3 步真实生成 1920×1080 PNG；FFmpeg 解码验证视频为 H.264、1920×1080、30 fps、时长大于零且无音轨。
- 短样例（两句，202 帧，6.73 秒视频）Chrome + FFmpeg 首次运行 1.33 秒。无照片三比例封面实测 2.97 秒。耗时取决于文本长度、素材、Swift 缓存和机器负载，产品展示实际耗时，不保证任意长视频都在 3 秒完成。
- `popout / ui / paper` 均真实用本机 Chrome 生成 `2560×1440`、`2880×2160`、`2160×2880` PNG，并校验 PNG 头部尺寸。保留横图 `src-wide` 竖版独立重排。
- 测试原图为程序生成的房间色块及人物形前景。实际执行 macOS Vision，返回 `no_person`，完整输出 480×320 PNG，页面明确提示没有人物跳出层。真实人像边缘质量仍需要用户真人照片视觉确认；未虚称合成前景获得了成功人像蒙版。
- 实际调用本机中文 `say` 与 FFmpeg 得到 `reference_voice.m4a`；测试口播长 1.95 秒，剪映草稿包含 text / audio 轨，ZIP CRC 正常。
- Remotion 源码在独立临时目录安装 182 个依赖，运行 `npm run lint`（`tsc --noEmit`）成功；真实 Remotion CLI 使用本机 Chrome 渲染 `Explainer` 静帧成功，包括暗色透视三卡片布局。安装只用于离线源码验收，不发生在网页首次按钮点击时。
- 隔离真实 HTTP 服务 + Chrome 验证 ①→②→④→③→⑤→①、结构库旧标签及四个历史别名；1440 / 390 两种宽度，0 横向溢出、0 CSP 错误、0 内联 style、0 JS 异常。
- 输入修改会标记下游旧结果；失败渲染保留旧下载文件；模拟渲染函数内使用第二数据库连接写入成功，证明没有持有 SQLite 写锁。
- 测试鉴权、只读角色拒绝写入、Origin 拒绝跨站、Range 206 / 416、编码穿越和文件 / 目录符号链接越界。

临时运行证据（非仓库文件，机器清理 `/tmp` 后可能失效）：

- `/tmp/yyl-studio-b-tests-final.log`：全量回归输出。
- `/tmp/yyl-studio-b-targeted.log`：新增模块及两组旧入口的 7 项回归，24.603 秒全部通过。
- `/tmp/yyl-studio-b-routes.log`：未经修改的旧浏览器脚本，70 个历史路由的入口、action、直达刷新均通过。后续榜单测试因隔离空库没有 B 站数据停止，该停止不是路由失败。
- `/tmp/yyl-remotion-ts-still.png`、`/tmp/yyl-remotion-gallery-still.png`：真正 Remotion CLI 产出的静帧。
- `/tmp/yyl-studio-ui-1440.png`、`/tmp/yyl-studio-ui-390.png`：真实工坊页面截图，手机截图已视觉检查。
- `/tmp/yyl-voice-5ww0tfmf/`：真实参考口播与双格式草稿收口 ZIP。

## 复现命令

```sh
export PATH=/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/kumi/.local/bin:/usr/bin:$PATH
TMPDIR=/tmp python3 -B -m unittest discover -s tests -v
TMPDIR=/tmp python3 -B -m unittest tests.test_yyl_media_studio tests.test_reference_save_entrypoints tests.test_agents1516_ui -v
node --check web/agents1516.js
git diff --check
```

首轮全量 508 项出现 2 个既有参考框入口回归，现已补回工坊候选快捷保存按钮，相关旧入口及最终全量复测均通过。

## 限制与集成注意

1. A 的 `yyl_teardown` / `yyl_prompt` 不在本隔离分支内。调度层按参数名适配 `run_breakdown`、`generate_prompts`、`validate_prompts` 及参考池同步函数；缺少模块时返回明确的 `needs_paste / unavailable`，不伪造拆解、模型运行或自检通过。合入 A 后需要核对最终签名、字段及模型费用门禁，并做第 1–2 步联合验收。
2. 网页即时视频使用 Chrome 静帧 + FFmpeg 帧级推近和淡入淡出；可编辑工程使用真正的 Remotion 帧函数。主题、脚本和时长一致，两条管线的具体动画不完全相同，`notes.md` 明确说明。
3. 系统安装的 `command-film` 主题实际为炭黑与琥珀色，读取原主题值并保持一致，没有擅自改为绿色。三主题均有离线兜底。
4. 剪映 11.8 双格式草稿、素材轨和安装器已结构校验与打包；尚未在剪映客户端实际打开验收，返回 `import_verified: false`。安装器默认 dry-run，只接受原生空白草稿，备份后再写入，不修改全局索引。
5. SRT 为按字数 / 总时长估算，正式录音后仍需逐句校准。第 5 步是后期素材包，不是已完成终混的最终成片。
6. 为兼容 70 路由历史契约，保留 `#videoStructures` 原路由标题；默认激活的一级标签与工作区是“五步爆款成片工坊”。

## 最终结果

- 全量 `unittest discover`：**508 tests，249.220s，OK，0 失败**。
- 新增媒体及旧入口定向测试：**7 tests，24.603s，OK**。
- 最后一次媒体专项复测（含封面文字重排修正）：**4 tests，20.218s，OK**；输出 `/tmp/yyl-studio-b-media-final.log`。
- `node --check web/agents1516.js`、`git diff --check`：通过。
- Remotion `npm run lint` / 真实 CLI 静帧：通过。
- 额外隔离验证：A 接口参数名适配、硬约束失败拒绝保存、缺少 Swift 时完整 PNG 降级、缺少技能路径时使用完整 HTML 备份，均通过。
- 70 路由检查全部通过；完整旧浏览器脚本的后续榜单阶段因隔离空库无 B 站样本而未完成，详见上述限制。

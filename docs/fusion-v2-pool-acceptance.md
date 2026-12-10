# Fusion V2 素材池子任务 A 验收

执行人：Codex。分支：`fusion-pool-a`。日期：2026-12-10。

## 交付范围

仅修改本任务白名单的 10 个文件；没有修改 `ops_fusion.py`、`operations.py`、`service.py`、`ops_fusion.js`、`operations.css` 或 `web/index.html`。没有写入正式数据库，没有停止或改动 18746 正式服务，没有部署或调用付费模型/采集接口。

| 文件 | 实现 |
| --- | --- |
| `intelligence/reference_quant.py`（新增） | RGB 量化、灰阶历史回填、四槽推荐、原子自动补齐 |
| `intelligence/reference_boxes.py` | 增量 `quant_motion`、`quant_style`、`beat_sheet`、`buyer_modeling`；保留旧字段与来源校验 |
| `intelligence/reference_watch.py` | 已验证观片帧自动量化；解码异常不阻断原观片分析 |
| `intelligence/reference_schedule.py` | 增量建表与 recommend / auto-fill / quantify 路由 |
| `web/reference_shelves.js` | 统一归集弹窗新建项目、自动配框、请求幂等重试、量化徽章与 SVG 色板 |
| `web/manual_library.js` | 每条素材增加“以此启动原创项目”入口，沿用统一归集弹窗 |
| `web/reference_search.css` | 量化徽章、色板和快捷建项样式，桌面/手机布局 |
| `.agents/skills/four-dim-teardown/SKILL.md`（新增） | 中文拆片入池技能，含买方建模、12 节拍检查、确定性画面测量与真实 API |
| `tests/test_reference_quant_pool.py`（新增） | 12 项真实 FFmpeg、SQLite、HTTP、Chrome 验收 |
| `docs/fusion-v2-pool-acceptance.md`（新增） | 本交付报告 |

## 数据库与接口

只增加 `reference_quant_profile`，主键为 `(content_id,snapshot_id)`，外键关联现有内容/快照。经 `reference_schedule.SCHEMA += reference_quant.SCHEMA` 初始化；无 ALTER、DROP、历史数据强制回写或破坏性迁移。移除本功能代码后旧版本可继续忽略此附加表。

- `GET /api/references/recommend?content_id=…&duration_seconds=30`：四槽各最多 5 个不同内容候选；返回来源类型、原框 ID、内容/快照、报告 ID、载体、标题、平台、时长、分数、理由和量化预览。优先已观察参考框，其次同快照成功观片、结构报告、量化样本，普通可追溯内容按真实互动与时长匹配排序并保留待核验提示。重新验证来源；图文不进 motion/structure，style 需授权封面实测。
- `POST /api/references/auto-fill`：仅 editor/admin，接受 `slots/content_id/snapshot_id/duration_seconds`。返回 `filled/items/box_ids`，无候选槽为 null。外层保存点覆盖多框保存，任何落库失败整体回滚；已保存条目的备注和重点区间保持。
- `POST /api/references/quantify`：仅 editor/admin，接受 `content_id/snapshot_id` 回填，或加 `authorized:true/same_edition:true/extension/file` 分析同版授权原件。拒绝任意路径、额外字段、错快照、未授权和非视频原件；返回 profile 与两种量化摘要。已有 RGB 结果不会被灰阶回填覆盖。

`record_from_frames()` 正常路径单次 image2pipe 解码 JPEG 批次至 48×48 RGB24；异常批次逐帧隔离，保留时间码对应关系。区域直方图辅助筛选切点，切点间隔至少 0.8 秒；固定种子、最多 5 类、8 次迭代提取色板。亮度为 Rec.601，帧内对比度取标准差均值。原帧不落库；文件上传仅在临时目录解码并清理。

切点规则可由服务端 settings 的 `reference_quant` 字典覆盖 `cut_floor/cut_multiplier/min_cut_interval/histogram_floor`；未设置时沿用 26、2.1、0.8、18 的默认值。

## 与子任务 B 的契约

四类 `extracted` 块在普通保存、同步、自动配框时统一生成。`auto-fill.box_ids` 可直接传入 `create_project.references` 或 `bind_references.references`，不向项目接口提交外部拼造的参考详情。

统一弹窗完整传递 `title/target_platform/duration_seconds/target_audience/content_genre/business_goal/delivery_mode/idea/references`，并使用现有 `request_id` 幂等机制。点击提交后先保存当前素材与选框，再补结构/动效/风格缺槽，再创建项目。网络响应不确定时固定已提交参数，重试同一请求，避免重复建项。

创建成功后写入 `sessionStorage.open_original_project_id`，跳转 `#fusion`，并派发 `original-project-created` 事件（detail 含 `project_id/project`）。任务 B 可消费该 ID 打开项目详情；本分支已验证真实项目创建与参考冻结，但没有修改 B 所属工作台的项目自动展开逻辑。

## 真实验证

正式验收全量命令：

```sh
TMPDIR=/tmp PATH=/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/kumi/.local/bin:$PATH python3 -B -m unittest discover -s tests -v
```

全量输出为 `Ran 476 tests in 130.048s`、`OK`：476 项（原 464 + 新增 12）通过，0 失败、0 错误。完整终端输出保存在 `/tmp/fusion-pool-a-full-tests-final.log`。原参考框/观片 25 项独立回归也通过；没有改动原有测试文件。

新增测试独立运行输出：

```text
Ran 12 tests in 10.223s
OK
QUANT_POOL_BROWSER {"errors":[],"csp":[],"widths":[1440,390],"projects":2,"svg":true,"auto_fill":true}
```

真实运行覆盖：

- 本机 FFmpeg 动态生成蓝/橙/白/黑/绿 JPEG 与蓝底转橙底 MP4。硬切稳定测得 `2.00s`，`cut_count=1`、`ASD=2.00s`，主色与实际蓝/橙像素相符；色板占比总和约 1，重复量化相同。
- 高调/暗调、冷/暖/中性色温、不同节奏标签、五色聚类、损坏帧隔离、单帧不伪造切点、旧快照不串量化数据。
- 观片成功后量化自动落表；模拟 FFmpeg 解码失败时原观片仍成功。观片模型使用明确的测试 transport，不调用真实模型。
- 灰阶 optics 回填亮度与动态峰值，授权封面回填亮度；色板、色温、切点保留未知。报告与脚本节拍保留实际时间码、占比和计划范围。
- HTTP 读写角色、错误参数、图文载体限制、报告候选、Top 5 去重、失效来源过滤、原子回滚、重复配框，以及真实 `create_project` 冻结四框。
- 真实无头 Google Chrome 对临时随机端口 HTTP 服务操作：四个货架与手动库、1440px/390px、SVG 真实 fill、通用弹窗切换目标、热点框与手动库快捷建项、自动补齐。页面及弹窗 0 横向溢出，0 CSP 事件/安全日志，0 JS 异常。
- Chrome 注入一次“服务器已创建但客户端响应丢失”，点击重试后总项目仍为 2，未重复创建。每个项目确实含四框冻结参考与风格量化数据。浏览器进程、用户目录及临时 HTTP 服务均在测试结束关闭/清理。

其他验证：`node --check web/reference_shelves.js`、`node --check web/manual_library.js`、`git diff --check` 全部通过。技能 `quick_validate.py` 返回 `Skill is valid!`；系统 Python 缺 PyYAML，验证依赖仅安装在 `/tmp/fusion-pool-a-skill-validator`，未增加项目运行依赖。

## 已知范围、阻塞与下一步

没有阻塞本任务验收的问题。未执行生产部署、正式库回填、真实平台采集或付费模型调用。

采样切点为像素突变估计，受抽帧粒度、闪光及画面运动影响，不等于逐帧剪辑真值。低纹理字幕区为候选区域，仍需确认人物、字幕与平台控件遮挡。单色素材允许少于五色；没有 RGB 原帧的旧灰阶样本不能恢复色板/色温。结构报告区间可能重叠，缺失时间码维持 null；买方痛点中的规则分类与反差建议需人工确认。

`quantify` 沿用服务端通用 8 MiB JSON 上限，适合小原件；没有越过白名单修改 `service.py`。较大原件可走既有 `watch-file` 授权流程，该流程也会自动量化。为保持快照一致，不将局部切片冒充已保存的全片时长。

后续由协调者合并 A/B 分支，核对 B 对 `open_original_project_id` 的消费及新四维字段展示，再按项目规定取得生产部署与正式数据回填的人工批准。

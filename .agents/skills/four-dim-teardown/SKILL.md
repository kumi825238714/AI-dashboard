---
name: four-dim-teardown
description: 在 AI 数据看板中将可追溯素材拆成热点买方问题、结构节拍、动效节奏与视觉色板四维参考，用确定性 FFmpeg 量化和已核验观片证据入池、推荐配框及启动原创项目。适用于拆片入池和从热点搭建原创配方，不负责生成或发布成片。
---

# 四维拆片入池

使用当前项目已有 API，保留内容 ID、快照 ID、来源 URL、观测日期与授权范围。项目内实现入口为 `intelligence/reference_quant.py`、`reference_boxes.py`、`reference_schedule.py`；先查看其当前字段契约，不直接改库或伪造观片成功记录。按用户选定服务操作；研发验收使用 `/tmp` 临时数据库与随机端口，避免触及正式服务。

## 取得可核验素材

1. 从 `GET /api/references/search`、`manual` 或 `resolve?content_id=…` 取得已入库内容与快照。行业资讯（含 webintel）适合热点框；图文只有授权封面实测时能进风格框，不能进动效或结构框。
2. 视频优先复用 `GET /api/references/analysis/<content_id>` 中匹配同一快照的成功观片结果。需要新观片时，沿用项目 `video-reference-search` 技能的授权与观片流程，模型调用按已批准次数和预算执行；本技能的量化、推荐与配框本身不调用模型。
3. 静音画面只证明可见事实。配音、口头禅、BGM、节拍同步需独立听音证据；缺失字段保留 null / pending。来源变更后重新核对快照，不把旧结论挂到新版。

## 热点框：买方建模

读取来源标题、摘要、教培分类结果和带快照证据的真实提问，整理到 `buyer_modeling`：

- `verified_fact`：带出处的公开事实摘要；保留“来源可追溯”和“独立核实”的区别。
- `buyer_pain`：优先用真实问题描述学习者想完成的任务、当前障碍和验证标准。没有问题记录时，分类方向仅作为待确认建议，不虚构学员原话或焦虑。
- `contrast_angle`：可检验的常见认知与实际条件之间的差异，用自己的例子验证。
- `compliance_redlines`：政策、补贴、资格等核对官方原文、地区与生效日期；不许诺包过、收益或虚构补贴金额。咨询目标与知识分享目标分清，不把新闻事实改成招生承诺。

采用“问题 → 需求 → 证据 → 可验证回应 → 适用限制”的组织方式。资讯不可直接冒充视频画面证据。

## 结构框：12 节拍检查与反套模板风险

将 12 个检查点作为检索线索：开场情境、钩子、目标人群、痛点、好奇缺口、任务目标、首次演示、递进障碍、关键解法、结果验证、适用限制、结尾互动。只保留实际有证据的检查点；短片不必具备 12 个片段。

将证据归并成 API 的五种阶段：黄金3秒钩子、痛点/好奇缺口、核心演示推进、结果验证/反转、结尾互动召唤。`beat_sheet.beats` 每项保留 `stage/start_sec/end_sec/ratio/purpose`。没有时间码时 start/end/ratio 为 null；报告区间可能重叠，不能强行归一为完整时长。脚本计划保留“未经成片测量”范围。

检查并记录 `anti_slop_risks`：只复用时间占比与递进关系；重写自己的案例、台词与论证；开场承诺须有真实结果兑现；不为反转捏造失败或成功；避免空洞金句堆叠。不得将原作者文案逐段换同义词当原创。

## 动效框：FFmpeg 节奏量化

成功观片的采样 JPEG 会自动在内存中合并，以 `materials.ffmpeg()` 单次 image2pipe 解码至 48×48 RGB24，按相邻帧差和区域直方图变化估计采样切点。量化结果以 `(content_id,snapshot_id)` 保存，不保存原始帧。

`quant_motion` 提供切点数、平均镜头时长 ASD、节奏标签、切点时间与 Top 3 动态峰值。采样粒度可能漏掉快切；闪光或强运动也可能触发突变，不能把估计值宣称为逐帧剪辑真值。灰阶旧样本只桥接动态峰值，不能反推真实切镜数。节奏阈值可由服务端 settings 的 `reference_quant` 覆盖 `cut_floor/cut_multiplier/min_cut_interval/histogram_floor`。

已有实测回填：

```json
POST /api/references/quantify
{"content_id":"已保存内容 ID","snapshot_id":123}
```

需要 RGB 原帧时，提交同版完整授权原件：

```json
{"content_id":"已保存内容 ID","snapshot_id":123,"authorized":true,"same_edition":true,"extension":"mp4","file":"原件 Base64"}
```

接受 MP4/MOV/M4V；不接受任意本机路径或远程 URL。HTTP 默认请求体上限 8 MiB（含 Base64），适合短小切片/原件；必须与已保存快照时长匹配。长片走既有 `watch-file` 授权流程，随后自动量化。只截取局部素材时应先有与该切片一致的来源与时长记录，不冒充全片。解码后临时文件清理，未取得画面保留 pending。

## 风格框：五色色板与三层光影

`quant_style` 提供固定种子 K-Means 的最多五个主副色及面积占比、Rec.601 亮度、帧内对比度、影调、冷暖色温和字幕候选安全区。单色画面允许少于五色，不复制虚构颜色凑数。灰黑边框保留其真实比例；必要时人工指出它并非主体设计色。

分别核对主体、环境背景、字幕/图形三层的明暗分离；像素平均值不能确定灯具、灯位或人物身份，三层布局建议应引用观片证据。字幕低纹理区还需检查是否遮挡人物、原有字幕或平台控件。灰阶封面回填只给亮度，不凭空生成色板、色温或全片布光结论。

## 保存、配框与原创建项

编辑或管理员可提交原子多框保存：

```json
POST /api/references/boxes
{"action":"save","content_id":"已保存内容 ID","snapshot_id":123,"boxes":["hotspot","structure","motion","style"],"reason":"人工借鉴备注，不作为客观实测"}
```

重点区间可加 `clip_start_sec/clip_end_sec`；结构报告用 `report_id`，脚本母版用 `script_id/script_version`，两者仅允许结构框。量化后已有框可通过 `{"action":"sync","content_id":"…"}` 刷新提取；已冻结进原创项目的旧配方继续保留版本。

先读 `GET /api/references/recommend?content_id=…&duration_seconds=30` 检查 Top 5 推荐的来源类型、载体、得分理由与量化预览。需要自动补齐时：

```json
POST /api/references/auto-fill
{"slots":["hotspot","structure","motion","style"],"content_id":"选定热点 ID","snapshot_id":123,"duration_seconds":30}
```

返回 `items` 和 `box_ids`；没有候选的槽位为 null，不补示例数据。只传缺少的槽位以保留用户已选配方。拿 `box_ids` 作为 `POST /api/ops/fusion` 的 `references`，使用 `action:"create_project"` 以及现有字段 `title/target_platform/duration_seconds/target_audience/content_genre/business_goal/delivery_mode/idea`，自有场景写入 idea。创建不等于成片、审核或发布完成。

UI 可从统一归集弹窗选择“保存并立即新建原创项目”，或在热点参考框/手动库点击“以此启动原创项目”。交付说明列出真实已保存的框 ID、快照、实测字段、待核验字段、项目 ID；没有调用或返回成功的动作不能报已完成。

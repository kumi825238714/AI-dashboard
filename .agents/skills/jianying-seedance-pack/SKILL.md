---
name: jianying-seedance-pack
description: 将 AI 数据看板已审定分镜编译为剪映草稿 ZIP、中文 TTS 测时、FFmpeg 动态预演、Seedance 2.0 连续性提示词和 Hypit 导演交接包；不提交视频生成或发布。
---

# 原创分镜交付

读取项目当前 `recipe_version`、`script_version` 与 `storyboard.version`，检查分镜审核和版本关联。优先使用 [fusion_media.py](../../../intelligence/fusion_media.py) 与现成 API，媒体放在当前 Store 的 `fusion_artifacts/<project_id>/`；不要另选正式库或直接操作剪映已有草稿。

## 本机测时与预演

先运行 `measure_project_tts`。本机 `say` 使用已安装中文发音人，FFmpeg 解码为采样计数得到 `measured_ms`；没有中文声音时说明依赖缺失，不能把估算冒充实测。TTS 保存新的脚本版本，旧版本保留；超时镜头先缩字再测时，之后重新建立分镜并审核。

`render_project_animatic` 输出真实 540×960 H.264 / AAC MP4。优先用 Swift / AppKit 栅格化中文卡，缺少系统能力时采用几何卡加软字幕并明确降级。视听检查真实输出：中文可读、镜头顺序和时长正确、声音可听、播放器能 seek。预演卡片不是完成的实拍或 AI 生成成片。

## 剪映草稿与 Hypit

- `export_jianying_bundle` 要求当前分镜已由管理员批准。ZIP 含 `draft_content.json`、macOS 11.8 所需的同内容 `draft_info.json`、`draft_meta_info.json`、独立主视频/口播字幕/花字/配音轨、素材、UTF-8 `subtitles.srt` 与替换素材清单；JSON 时间单位是微秒，即毫秒 ×1000，画布 1080×1920。
- 先完整解压，在剪映中新建空白草稿并返回首页。运行包内 `python3 install_draft.py --draft-folder "空白草稿目录"` 检查，再加 `--apply`：保留原生 ID 和登记、备份原 JSON、复制素材并将路径改为安装位置的绝对路径。脚本拒绝覆盖非空草稿，不编辑全局草稿索引。剪映原生接口识别工程尺寸/时长不等于视觉和音轨验收；必须打开编辑器检查后才能宣称成功导入。
- 解压成独立草稿目录，按目标剪映版本导入或放入草稿目录；先备份已有项目。相对素材路径可能需要在客户端重连。未在目标客户端实际打开前，标记“草稿候选 / 导入未验证”；结构校验不能代替导入验收。
- `export_hypit_bundle` 交接 `Brief.md`、`Treatment.md`、`Timeline.md`、`script.md` 与语义事件锚点。Brief 记录目标和事实，Treatment 记录导演方案，Timeline 记录有限时轴，script 记录词义触发。此包不是已运行的 SVML / Recipe / Run；继续 `/hypit` 时遵循本机 Hypit Skill，配置 Runtime 后再编译与渲染。

## Seedance 2.0 连续性

全片超过 15 秒时按约 10–15 秒连续组块拆分；每段不超过 15 秒，使用前段真实尾帧续接。不得假称已上传锚点。每镜、每段均输出：

1. 基础设定逐字锁定：人物、服装、固定教具、场景、运动方向；`@图片1` 角色、`@图片2` 场景为待核验自有锚点。
2. 光影三层：光源层（位置与软硬）、光行为层（阴影与反射连续）、色调层（主辅 HEX、肤色与白平衡）。
3. 时间戳动作和运镜：局部秒数、景别、主体动作、切镜/花字节奏；跨段动作与台词需对齐，不重复完整句。
4. 声音策略：同一讲师声线、环境声避让口播、音乐来源，说明配音后置还是生成同步声。

格式参考：[Seedance 官方 2.0 发布说明](https://seed.bytedance.com/zh/blog/official-launch-of-seedance-2-0)、[字节跳动提示词 Skill](https://github.com/bytedance/agentkit-samples/blob/main/skills/byted-sol-seedance-prompt/SKILL.md)。只交付提示词不代表已生成、上传或获准使用参考素材。

## 安全回退与交付证据

页面切 `engine: local_rules` 即回到 v1。代码/数据库回退先运行 `python3 -B scripts/rollback_fusion_v2.py --status`，再 dry-run；`--apply` 仅在用户已经授权相应实际恢复时执行。代码更改自动 stash 并保留 HEAD 标签；数据库先热备当前库，校验后恢复。交付报告区分：可播放样片、结构合法 ZIP、客户端导入验证、Hypit/Seedance 未执行状态。

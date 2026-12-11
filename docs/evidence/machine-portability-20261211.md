# 新机器迁移与免费链路验收

2026-12-11 在 macOS arm64 上由 Codex 执行。正式库保留 1,003 条原始记录，联网采集使用独立临时库。

## 运行环境

- 安装 imageio-ffmpeg 0.6.0 随包提供的 arm64 FFmpeg 7.1 到 `~/.local/bin/ffmpeg`，权限 0755。`codesign --verify` 成功。使用 lavfi 的 color 和 sine 输入、libx264 视频编码和 AAC 音频编码生成 0.2 秒 MP4。
- 工作库只读工坊快照报告 Chrome、Node、Swift、FFmpeg 全部可用。四个项目内 Skill 及所需模板、样式、渲染器和提示词脚本通过回归测试。
- 20 个 `web/*.js` 和 `public_web/*.js` 文件及两个修改的浏览器检查脚本均通过 `node --check`。

## 正式库与接口

- 使用 SQLite backup API 创建 `data/module-14/workspace/backups/intelligence-pre-migration-20261211.sqlite`，权限 0600。先校验备份，再在单个事务内更新 3 条 `yyl_workflow_project.body` 和 1 条 `yyl_external_reference.body`。所有 JSON 有效，6 处素材路径可读，两张表的旧路径匹配数均为 0。备份及迁移后的数据库均通过 `PRAGMA integrity_check`。数据库表结构无变更。
- 从 `serve` 和 `view-link` 参数入口核对，默认均选择该正式库，显式 `--db` 均选择指定路径。
- 工坊从当前数据库目录的安全凭证文件获取模型配置，正式库只读快照中 Kimi 和 DeepSeek 均为已配置。通用文本路由的 `route` 和 `generate` 接受可选 `credentials`。自动模式在缺少 OpenAI 密钥时，按 Kimi、DeepSeek、本机 Kimi 的顺序选路。
- 脚本及 Seedance 提示词沿用已有审批。自动模式启用备用云模型时，新建的趋势、市场、选题、日报任务也会先等候费用审批，摘要存入结果的 `model_summary`。显式 `model_summary: false` 可选择仅运行统计报告。隔离测试验证了用量结算，真实付费推理未执行。

## 免费联网验证

- 解析 GitHub API 时，系统同时返回 `198.18.0.33` 和 `::ffff:0:c612:21`。通过固定 DoH 地址核验目标，HTTP 代理向核验后的 IP 建立 CONNECT。关闭应用层代理后的独立实测同样成功，Codex 发布源直连返回 3,311,160 字节。
- 用 `jobs.run_free` 在临时 SQLite 库遍历全部 17 个登记资讯源，共保存 315 条记录。其中 16 个来源成功，月之暗面 Kimi 研究页为部分成功，7 条入库、10 条未通过记录校验、3 条范围外。各来源均取得资讯，无非公开网络误拦截。
- 使用工坊普通下载和 curl 媒体下载入口分别读取 GitHub 仓库公开元数据，均返回 5,974 字节。
- DataXAPI 仅实调免费 `account()`，账户响应通过金额格式和 USD 币种校验。测试及迁移未提交收费 DataXAPI 请求。密钥、数据库和备份均由 Git 忽略。

## 回归测试

在 macOS 上发现并修复了拒绝大文件上传时连接提前重置的问题。原有安全测试保持拒绝条件，连续三次单独执行通过。

最终命令为 `TMPDIR=/tmp python3 -B -m unittest discover -s tests -v`。共 588 项，耗时 226.370 秒，0 failures、0 errors、0 skipped。

## 修改文件

- `app.py`
- `checks/unified_progress_browser.mjs`
- `checks/yyl_verbatim_skill_browser.mjs`
- `docs/evidence/machine-portability-20261211.md`
- `intelligence/jobs.py`
- `intelligence/materials.py`
- `intelligence/model.py`
- `intelligence/news_safety.py`
- `intelligence/public_dns.py`
- `intelligence/reference_local.py`
- `intelligence/runtime_paths.py`
- `intelligence/seedance_registry.py`
- `intelligence/service.py`
- `intelligence/yyl_studio.py`
- `intelligence/yyl_teardown.py`
- `intelligence/yyl_thumbnail.py`
- `tests/test_fusion_v2_director.py`
- `tests/test_fusion_v2_joint.py`
- `tests/test_machine_portability.py`
- `tests/test_materials.py`
- `tests/test_operations.py`
- `tests/test_reference_calls_ux.py`
- `tests/test_reference_quant_pool.py`
- `tests/test_seedance_prompts.py`
- `tests/test_shot_timeline.py`
- `tests/test_structure_media.py`
- `tests/test_yyl_step2_director.py`
- `tests/test_yyl_teardown_prompt.py`
- `tests/test_yyl_verbatim_parity.py`

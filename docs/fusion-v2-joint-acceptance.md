# Fusion v2 合并与联合验收

日期：2026-12-10。执行人：Codex。目标分支：`main`。本次只在本机主工作区完成合并、联调与验收，没有生产部署。

## 合并记录与回退

- 合并前 `main`：`a8658e797c8a1a48b40ac85ba9d88a6397f69d27`。
- `fusion-pool-a`：`319df39e146493bf63f91a041a0e85dc9bdff941`，合并提交 `c31b021`。
- `fusion-director-b`：`7cdeb6363ce78b17caa5e414238811aabd48d384`，合并提交 `b23026d`。
- 后续追加 `fusion-director-b` 的 `4fcc6ee`（剪映 11.8.0 双 JSON 与安装器），合并提交 `4993c7456a6682bf81d22fd6128917ce575d28ed`。
- 三次合并均零冲突；原分支提交与 `#videoSearch` 请求次数预填修复均保留。
- 默认回退标签 `checkpoint/pre-fusion-v2-20261210` 校验修正为完整 SHA `a8658e797c8a1a48b40ac85ba9d88a6397f69d27`；旧标签 `checkpoint/pre-calls-ux-470f3a6` 仍指向 `470f3a68595fa64a3cd25918cd27d7bf59a30b14`。
- 正式备份路径保持 `data/module-14/workspace/backups/intelligence-pre-fusion-v2-470f3a6.sqlite`。文件名不是当前代码锚点；只读完整性检查为 `ok`，87 张表，46,112,768 字节。

## 最终联调改动

| 文件 | 变更 |
| --- | --- |
| `intelligence/reference_quant.py` | `auto_fill` 接受 `project_id`；无论是否显式指定槽位均校验项目；缺省槽位、时长及热点来源从冻结项目推导；满框返回无操作结果 |
| `web/ops_fusion.js` | 只请求空缺槽位，携带项目、时长和热点快照；展示五色 SVG、影调、色温、切镜数、平均镜头时长、节拍与学员痛点；处理同页建项事件并清除暂存 ID |
| `web/ops_fusion.js` | 联合验收发现 Chrome 不允许对 `dialog` 调用全屏 API，改为页面全屏配合模态提词器；关闭时只退出本次进入的全屏 |
| `scripts/rollback_fusion_v2.py` | 更新默认代码锚点校验与错误提示，保留原备份路径及无损回退流程 |
| `intelligence/fusion_media.py` | 在新增剪映安装器基础上拒绝目标字幕占用、源 / 目标字幕符号链接及目标 assets 悬空链接，避免安装时跟随链接覆盖目录外文件 |
| `checks/dashboard14_browser.mjs` | 支持 `DASHBOARD_URL=... node ... --reader-only`，兼容原位置参数；参考卡原链接与接口逐条核对，兼容项目已允许且保留的历史 HTTP 视频来源 |
| `tests/test_reference_quant_pool.py` | 增加项目推导、显式参数、满框无操作、项目存在性、快照不匹配测试；浏览器按实际已打开项目断言，避免依赖已消费的 sessionStorage |
| `tests/test_fusion_v2_director.py` | 增加当前真实标签的 `--restore-code --dry-run` 断言；目标字幕符号链接拒绝且不写入外部文件、备份或素材 |
| `tests/test_fusion_v2_joint.py` | 同库、真实 Chrome 的 A → B 完整链路，真实中文 TTS / FFmpeg / ZIP 下载与全屏验证；校验双份 draft JSON 相同及安装器存在 |

联调没有新增表或迁移。合并 A 已包含 `reference_quant_profile`，合并 B 已包含 `fusion_v2_request` 及幂等索引；延续各分支的增量初始化方式。本轮未向正式库运行这些初始化。

## 接口契约

`POST /api/references/auto-fill` 仍要求 editor / admin 权限，兼容：

```json
{"project_id":"<已有项目 ID>"}
```

```json
{"project_id":"<已有项目 ID>","slots":["motion","structure","style"],"duration_seconds":15,"content_id":"<热点内容 ID>","snapshot_id":2}
```

```json
{"slots":["motion","structure","style"],"duration_seconds":15}
```

显式字段优先；覆盖 `content_id` 时不沿用另一内容的快照。项目不存在返回 404，字段或快照不匹配返回 400。项目四框已满且未显式传 `slots` 时返回 `{"filled":false,"items":{},"box_ids":{}}`；显式空数组仍属无效输入。接口负责保存参考池条目，前端随后调用 `bind_references` 冻结到项目，并沿用 revision 校验；已有热点冻结记录完整保留。

量化徽章只展示 `status="observed"` 的字段，空值不伪造为零。SVG 填充只接受 `#RRGGBB`，最多五色，无内联 style；来源 URL、快照、哈希和拆解依据仍可展开查看。

## 联合运行证据

`test_collection_to_director_media_and_downloads_in_real_chrome` 在同一 `/tmp` 临时数据库及随机端口服务执行：

1. 使用 FFmpeg 生成五色 JPEG 夹具并实际 RGB 解码量化；结果五色、3 个切点、平均镜头 2.5 秒。资讯通过正常 `webintel` 导入流程入库，明确标注为隔离测试夹具。
2. 统一归集弹窗选择 `new_project` 并自动补齐，跳转到 `#fusion` 的新项目详情；逐张对比冻结来源链接、哈希、量化字段及 SVG 色值。
3. 保持当前 `#fusion`，同页弹窗创建第二个仅绑定资讯热点的项目；立即切换到新详情并清除暂存 ID。点击智能补齐，校验真实 HTTP 请求参数及 `bind_references`，确认旧热点冻结内容未变。
4. 通过页面依次执行 v2 方案、逐镜脚本、本机中文 TTS、建立与管理员审核分镜、FFmpeg 动态样片、剪映 ZIP；模型边界采用注入回复，真实执行请求、结构校验、冻结输入、版本与账本逻辑。本轮未调用外部模型或付费 API。
5. 真声逐镜测时、`audio` / `video` 实际播放；下载两份 ZIP 并校验 CRC、15,000,000 微秒总长及视频 / 字幕 / 花字 / 音频轨。追加兼容提交后，进一步断言 `draft_content.json` / `draft_info.json` 内容一致且包含 `install_draft.py`。
6. 1440px / 390px 检查建项弹窗、配方、方案、脚本、TTS、分镜和交付；提词器实际进入和退出 Fullscreen API，执行字号、镜像及三秒倒计时。

联合用例在本次最终全量回归中通过，20 个阶段 / 宽度检查均无横向溢出、CSP 违规或内联样式，JS / console error 数为 0。输出：`/tmp/fusion-v2-final-full-tests.log` 中的 `FUSION_JOINT_BROWSER`，项目 ID 为 `a1dc7bff1b714af9bd9380e58431c55e`，两个宽度均实际下载剪映 ZIP。所有测试媒体与临时库在用例结束后清理，断言输出保留在日志。

## 全量验收记录

环境：PATH 前置 `/Users/kumi/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/kumi/.local/bin`，`TMPDIR=/tmp`。

| 命令 / 检查 | 结果 |
| --- | --- |
| `TMPDIR=/tmp python3 -B -m unittest discover -s tests -v` | 最终 504 项全部通过，0 失败、0 错误、0 跳过；160.215 秒，退出 0；包含剪映兼容修复及联合用例 |
| `node --check web/manual_library.js` | 退出 0 |
| `node --check web/reference_shelves.js` | 退出 0 |
| `node --check web/ops_fusion.js` | 退出 0 |
| `node --check checks/dashboard14_browser.mjs` | 退出 0 |
| `DASHBOARD_URL=http://127.0.0.1:18779 node checks/dashboard14_browser.mjs --reader-only` | 10 个验收组全部通过，70 个兼容路由与 20 个原有页面通过，0 未处理 JS 异常，退出 0 |
| `python3 -B scripts/rollback_fusion_v2.py --status` | `anchor_matches=true`，备份完整性 `ok` |
| `python3 -B scripts/rollback_fusion_v2.py --restore-code --dry-run` | 退出 0，`anchor_matches=true`，`applied=false` |
| `git diff --check` | 退出 0 |

全量日志：`/tmp/fusion-v2-final-full-tests.log`，其中同时保留原 A / B 浏览器证据及新的 `FUSION_JOINT_BROWSER` 输出。

全站命令：`DASHBOARD_URL=http://127.0.0.1:18779 node checks/dashboard14_browser.mjs --reader-only`。服务从正式库以 SQLite `mode=ro` 热备到 `/tmp/fusion-v2-navigation-88d8vihe/intelligence.sqlite`，仅对副本初始化，使用 viewer 角色；本轮未启动采集调度。最终 10 个验收组全部通过：70 个兼容路由逐项检查入口、action 跳转、直达刷新、唯一导航归属和顶部标签；20 个原有页面全部打开；同时通过 390px 导航、热点中心三分类、20 条参考原链接与七维拆解、平台排序检查。结果为 `/tmp/fusion-v2-final-navigation.json`，逐路由输出为 `/tmp/fusion-v2-final-navigation.log`，启动记录为 `/tmp/fusion-v2-final-navigation-server.log`。验收结束后立即关闭临时 PID `67989`，确认 18779 无监听且临时目录已删除。

初次全站检查已通过 70 路由，但附加参考列表检查的旧 HTTPS-only 断言拒绝了一条实际保存的 HTTP B 站原链接。项目 `videoUrl` 原本允许 HTTP / HTTPS 原链接；修正验收脚本为同接口的内容 ID、原始 URL、数量与推荐理由逐条匹配，保留协议、凭据及 `noopener` 检查，没有改写来源或放宽生产接口。

## 正式环境保护与并发操作记录

- 本轮只以 `mode=ro` 读取正式库用于热备和核查；全部写入、模型注入、媒体生成及浏览器操作均发生在临时库。未部署、未重启或停止 18746，验收前后其监听进程均为 PID `50178`。
- 正式库处于其他操作继续使用的状态，不能宣称文件哈希不变。验收前 SHA-256 为 `168f8680fa20d262f4cce88eba3bf42c51cf827a970f821aefe64e024cb057e3`，结束核查为 `f78d7fefb8dbe64defef9bc3eaf9d8e8e0cf818df110b3a9375ba3ea7a29883f`。只读审计发现 `audit` 124–127：北京时间 21:26:00 的 `/api/dashboard/collect-videos`、21:26:09 的任务审核、21:27:50 与 21:28:03 的 `/api/web-intelligence/collect`，均为 admin POST；对应日志记载新增 7 条视频快照和两次资讯采集失败。这些并发请求不属于本轮 18779 viewer 验收，未对其回滚或干预。
- 未跟踪的 `知识 AI 数据看板研发进展（2026-12-09）.pptx` 保持原状，不纳入提交；最终只提交本报告列出的联调文件、测试和验收文档。

## 已知边界与下一步

- 本轮模型回复使用测试注入；原分支的真实 Codex 模型冒烟记录见 [编导验收](fusion-v2-director-acceptance.md)，本轮不将其宣称为重新执行。
- 剪映 ZIP 下载、双 JSON、安装器、时间轴与素材包通过验证；11.8.0 原生接口识别记录见编导分支追加报告，本轮未重做客户端操作，编辑器实际播放仍待验收，`import_verified=false` 保持。
- Hypit Runtime、Seedance 付费生成及付费 provider 实际扣费未执行，沿用原分支标记；不属于本轮合并联调阻塞。
- 下一步如需部署或操作正式数据库，按项目规定另行人工审批；本轮交付为已合并并测试的代码。
